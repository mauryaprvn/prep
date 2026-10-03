package chess

import (
	"fmt"
	"strconv"
	"strings"
)

var pieceLetters = map[byte]Piece{
	'P': NewPiece(White, Pawn), 'N': NewPiece(White, Knight), 'B': NewPiece(White, Bishop),
	'R': NewPiece(White, Rook), 'Q': NewPiece(White, Queen), 'K': NewPiece(White, King),
	'p': NewPiece(Black, Pawn), 'n': NewPiece(Black, Knight), 'b': NewPiece(Black, Bishop),
	'r': NewPiece(Black, Rook), 'q': NewPiece(Black, Queen), 'k': NewPiece(Black, King),
}

var promoLetters = map[byte]Kind{'q': Queen, 'r': Rook, 'b': Bishop, 'n': Knight}

// ParseFEN reads the six FEN fields into a Position. It drops a castling right
// whose king or rook is not on its start square, and it keeps the en passant
// square only when a legal en passant capture exists.
func ParseFEN(fen string) (Position, error) {
	f := strings.Fields(fen)
	if len(f) != 6 {
		return Position{}, fmt.Errorf("%w: want 6 fields, got %d", ErrBadFEN, len(f))
	}
	var p Position
	ranks := strings.Split(f[0], "/")
	if len(ranks) != 8 {
		return Position{}, fmt.Errorf("%w: want 8 ranks", ErrBadFEN)
	}
	for i, row := range ranks {
		r, file := 7-i, 0
		for j := 0; j < len(row); j++ {
			c := row[j]
			switch {
			case c >= '1' && c <= '8':
				file += int(c - '0')
			case pieceLetters[c] != NoPiece && file < 8:
				p.Board[r*8+file] = pieceLetters[c]
				file++
			default:
				return Position{}, fmt.Errorf("%w: rank %d", ErrBadFEN, r+1)
			}
		}
		if file != 8 {
			return Position{}, fmt.Errorf("%w: rank %d has %d files", ErrBadFEN, r+1, file)
		}
	}
	for _, c := range []Color{White, Black} {
		n := 0
		for _, pc := range p.Board {
			if pc == NewPiece(c, King) {
				n++
			}
		}
		if n != 1 {
			return Position{}, fmt.Errorf("%w: want one king per side", ErrBadFEN)
		}
	}
	switch f[1] {
	case "w":
		p.Side = White
	case "b":
		p.Side = Black
	default:
		return Position{}, fmt.Errorf("%w: side %q", ErrBadFEN, f[1])
	}
	if f[2] != "-" {
		for _, c := range f[2] {
			switch c {
			case 'K':
				p.Castle |= WhiteKingside
			case 'Q':
				p.Castle |= WhiteQueenside
			case 'k':
				p.Castle |= BlackKingside
			case 'q':
				p.Castle |= BlackQueenside
			default:
				return Position{}, fmt.Errorf("%w: castling %q", ErrBadFEN, f[2])
			}
		}
	}
	for _, rules := range castleRules {
		for _, r := range rules {
			side := Color(0)
			if r.king == E8 {
				side = Black
			}
			if p.Board[r.king] != NewPiece(side, King) || p.Board[r.rook] != NewPiece(side, Rook) {
				p.Castle &^= r.right
			}
		}
	}
	p.EP = NoSquare
	if f[3] != "-" {
		s, err := parseSquare(f[3])
		if err != nil {
			return Position{}, err
		}
		p.EP = s
		if !epLegal(p) {
			p.EP = NoSquare
		}
	}
	var err1, err2 error
	p.HalfMove, err1 = strconv.Atoi(f[4])
	p.FullMove, err2 = strconv.Atoi(f[5])
	if err1 != nil || err2 != nil || p.HalfMove < 0 || p.FullMove < 1 {
		return Position{}, fmt.Errorf("%w: move counters", ErrBadFEN)
	}
	return p, nil
}

// FEN writes p as a FEN string.
func (p Position) FEN() string {
	letters := map[Piece]byte{}
	for c, pc := range pieceLetters {
		letters[pc] = c
	}
	var b strings.Builder
	for r := 7; r >= 0; r-- {
		empty := 0
		for f := 0; f < 8; f++ {
			pc := p.Board[r*8+f]
			if pc == NoPiece {
				empty++
				continue
			}
			if empty > 0 {
				b.WriteByte('0' + byte(empty))
				empty = 0
			}
			b.WriteByte(letters[pc])
		}
		if empty > 0 {
			b.WriteByte('0' + byte(empty))
		}
		if r > 0 {
			b.WriteByte('/')
		}
	}
	side := "w"
	if p.Side == Black {
		side = "b"
	}
	castle := ""
	for i, c := range "KQkq" {
		if p.Castle&(1<<i) != 0 {
			castle += string(c)
		}
	}
	if castle == "" {
		castle = "-"
	}
	return fmt.Sprintf("%s %s %s %s %d %d", b.String(), side, castle, p.EP, p.HalfMove, p.FullMove)
}

func parseSquare(s string) (Square, error) {
	if len(s) != 2 || s[0] < 'a' || s[0] > 'h' || s[1] < '1' || s[1] > '8' {
		return NoSquare, fmt.Errorf("%w: square %q", ErrBadMoveText, s)
	}
	return Square(int(s[1]-'1')*8 + int(s[0]-'a')), nil
}

// ParseUCI reads move text such as "e2e4" or "e7e8q". It returns squares and a
// promotion kind only. Game finds the legal move with the same three values.
func ParseUCI(s string) (from, to Square, promo Kind, err error) {
	if len(s) != 4 && len(s) != 5 {
		return NoSquare, NoSquare, NoKind, ErrBadMoveText
	}
	if from, err = parseSquare(s[0:2]); err != nil {
		return NoSquare, NoSquare, NoKind, err
	}
	if to, err = parseSquare(s[2:4]); err != nil {
		return NoSquare, NoSquare, NoKind, err
	}
	if len(s) == 5 {
		if promo = promoLetters[s[4]]; promo == NoKind {
			return NoSquare, NoSquare, NoKind, ErrBadMoveText
		}
	}
	return from, to, promo, nil
}

// UCI writes m as move text.
func (m Move) UCI() string {
	s := m.From.String() + m.To.String()
	for c, k := range promoLetters {
		if k == m.Promo {
			s += string(c)
		}
	}
	return s
}
