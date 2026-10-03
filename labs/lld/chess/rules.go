package chess

// Rules is called by Game; implemented by Standard.
// It answers questions about one position. Game answers questions about the
// sequence of positions and about the players.
type Rules interface {
	Start() Position
	LegalMoves(p Position) []Move
	Apply(p Position, m Move) Position // m must come from LegalMoves(p)
	InCheck(p Position) bool
	Dead(p Position) bool // no sequence of legal moves can end in checkmate
}

// Standard implements Rules for FIDE chess. It has no state: movement is data in
// offset tables that one step function and one slide function read.
type Standard struct{}

const StartFEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"

func (Standard) Start() Position {
	p, err := ParseFEN(StartFEN)
	if err != nil {
		panic(err)
	}
	return p
}

var (
	knightSteps = [][2]int{{1, 2}, {2, 1}, {2, -1}, {1, -2}, {-1, -2}, {-2, -1}, {-2, 1}, {-1, 2}}
	kingSteps   = [][2]int{{1, 0}, {1, 1}, {0, 1}, {-1, 1}, {-1, 0}, {-1, -1}, {0, -1}, {1, -1}}
	rookDirs    = [][2]int{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}
	bishopDirs  = [][2]int{{1, 1}, {1, -1}, {-1, 1}, {-1, -1}}
	queenDirs   = append(append([][2]int{}, rookDirs...), bishopDirs...)
	promoKinds  = []Kind{Queen, Rook, Bishop, Knight}
)

// castleRule describes one castling move. The legality filter checks the king's
// destination, so safe holds only the start square and the square the king crosses.
type castleRule struct {
	right        CastleRights
	king, kingTo Square
	rook, rookTo Square
	empty        []Square // every square between the king and the rook
	safe         []Square // squares no enemy piece may attack
}

var castleRules = [2][2]castleRule{
	White: {
		{WhiteKingside, E1, G1, H1, F1, []Square{F1, G1}, []Square{E1, F1}},
		{WhiteQueenside, E1, C1, A1, D1, []Square{D1, C1, B1}, []Square{E1, D1}},
	},
	Black: {
		{BlackKingside, E8, G8, H8, F8, []Square{F8, G8}, []Square{E8, F8}},
		{BlackQueenside, E8, C8, A8, D8, []Square{D8, C8, B8}, []Square{E8, D8}},
	},
}

// castleMask[s] keeps the rights that survive a move from or to s. A move from e1
// clears both white rights. A move from h1, or a capture on h1, clears white kingside.
var castleMask = func() (m [64]CastleRights) {
	for s := range m {
		m[s] = WhiteKingside | WhiteQueenside | BlackKingside | BlackQueenside
	}
	m[E1] &^= WhiteKingside | WhiteQueenside
	m[H1] &^= WhiteKingside
	m[A1] &^= WhiteQueenside
	m[E8] &^= BlackKingside | BlackQueenside
	m[H8] &^= BlackKingside
	m[A8] &^= BlackQueenside
	return m
}()

// Case 5: keep the pseudo-legal moves after which the mover's king is not attacked.
// One test covers pins, discovered checks, moves into check, and the en passant
// capture that opens a rank.
func (Standard) LegalMoves(p Position) []Move {
	pseudo := pseudoMoves(&p)
	legal := pseudo[:0]
	for _, m := range pseudo {
		next := apply(p, m)
		if !attacked(&next, kingSquare(&next, p.Side), next.Side) {
			legal = append(legal, m)
		}
	}
	return legal
}

func (Standard) Apply(p Position, m Move) Position { return apply(p, m) }

func (Standard) InCheck(p Position) bool {
	return attacked(&p, kingSquare(&p, p.Side), p.Side.Other())
}

// Dead reports the material cases where no sequence of legal moves can mate:
// king against king, a single minor piece, or only bishops that all stand on one colour.
func (Standard) Dead(p Position) bool {
	knights, light, dark := 0, 0, 0
	for s, pc := range p.Board {
		switch pc.Kind() {
		case Pawn, Rook, Queen:
			return false
		case Knight:
			knights++
		case Bishop:
			if (Square(s).File()+Square(s).Rank())%2 == 1 {
				light++
			} else {
				dark++
			}
		}
	}
	if knights == 0 {
		return light == 0 || dark == 0
	}
	return knights == 1 && light+dark == 0
}

// pseudoMoves follows each piece's movement pattern. It ignores the safety of the
// mover's own king.
func pseudoMoves(p *Position) []Move {
	moves := make([]Move, 0, 48)
	for from := Square(0); from < 64; from++ {
		pc := p.Board[from]
		if pc == NoPiece || pc.Color() != p.Side {
			continue
		}
		switch pc.Kind() {
		case Knight:
			moves = stepMoves(p, from, knightSteps, moves) // Case 1
		case King:
			moves = stepMoves(p, from, kingSteps, moves) // Case 1
			moves = castleMoves(p, moves)                // Case 4
		case Bishop:
			moves = slideMoves(p, from, bishopDirs, moves) // Case 2
		case Rook:
			moves = slideMoves(p, from, rookDirs, moves) // Case 2
		case Queen:
			moves = slideMoves(p, from, queenDirs, moves) // Case 2
		case Pawn:
			moves = pawnMoves(p, from, moves) // Case 3
		}
	}
	return moves
}

// Case 1: a knight or a king moves one fixed offset. It may land on an empty
// square or capture an enemy piece.
func stepMoves(p *Position, from Square, steps [][2]int, moves []Move) []Move {
	for _, d := range steps {
		to, ok := from.Step(d[0], d[1])
		if !ok {
			continue
		}
		switch t := p.Board[to]; {
		case t == NoPiece:
			moves = append(moves, Move{From: from, To: to})
		case t.Color() != p.Side:
			moves = append(moves, Move{From: from, To: to, Flags: Capture})
		}
	}
	return moves
}

// Case 2: a bishop, rook or queen walks each ray until the edge or the first piece.
// It may capture that piece if it is an enemy.
func slideMoves(p *Position, from Square, dirs [][2]int, moves []Move) []Move {
	for _, d := range dirs {
		for to, ok := from.Step(d[0], d[1]); ok; to, ok = to.Step(d[0], d[1]) {
			t := p.Board[to]
			if t == NoPiece {
				moves = append(moves, Move{From: from, To: to})
				continue
			}
			if t.Color() != p.Side {
				moves = append(moves, Move{From: from, To: to, Flags: Capture})
			}
			break
		}
	}
	return moves
}

// Case 3: a pawn pushes one square, two from its start rank, captures diagonally,
// captures en passant onto p.EP, and promotes on the last rank to one of four kinds.
func pawnMoves(p *Position, from Square, moves []Move) []Move {
	dir, startRank, lastRank := 1, 1, 7
	if p.Side == Black {
		dir, startRank, lastRank = -1, 6, 0
	}
	add := func(to Square, flags MoveFlag) {
		if to.Rank() != lastRank {
			moves = append(moves, Move{From: from, To: to, Flags: flags})
			return
		}
		for _, k := range promoKinds {
			moves = append(moves, Move{From: from, To: to, Promo: k, Flags: flags | Promotion})
		}
	}
	if one, ok := from.Step(0, dir); ok && p.Board[one] == NoPiece {
		add(one, 0)
		if two, _ := one.Step(0, dir); from.Rank() == startRank && p.Board[two] == NoPiece {
			moves = append(moves, Move{From: from, To: two, Flags: DoublePush})
		}
	}
	for _, df := range []int{-1, 1} {
		to, ok := from.Step(df, dir)
		if !ok {
			continue
		}
		if t := p.Board[to]; t != NoPiece && t.Color() != p.Side {
			add(to, Capture)
		}
		if to == p.EP {
			moves = append(moves, Move{From: from, To: to, Flags: Capture | EnPassant})
		}
	}
	return moves
}

// Case 4: castling needs the right, empty squares between king and rook, and no
// attack on the king's start square or on the square it crosses.
func castleMoves(p *Position, moves []Move) []Move {
	them := p.Side.Other()
next:
	for _, r := range castleRules[p.Side] {
		if p.Castle&r.right == 0 {
			continue
		}
		for _, s := range r.empty {
			if p.Board[s] != NoPiece {
				continue next
			}
		}
		for _, s := range r.safe {
			if attacked(p, s, them) {
				continue next
			}
		}
		moves = append(moves, Move{From: r.king, To: r.kingTo, Flags: Castle})
	}
	return moves
}

// apply returns the position after m. p is a copy, so the caller's value does not change.
func apply(p Position, m Move) Position {
	pc := p.Board[m.From]
	p.HalfMove++
	if pc.Kind() == Pawn || m.Flags&Capture != 0 {
		p.HalfMove = 0
	}
	p.Board[m.To], p.Board[m.From] = pc, NoPiece
	switch {
	case m.Flags&EnPassant != 0:
		p.Board[Square(m.From.Rank()*8+m.To.File())] = NoPiece // the captured pawn stands beside the mover
	case m.Flags&Castle != 0:
		for _, r := range castleRules[p.Side] {
			if r.kingTo == m.To {
				p.Board[r.rookTo], p.Board[r.rook] = p.Board[r.rook], NoPiece
			}
		}
	case m.Flags&Promotion != 0:
		p.Board[m.To] = NewPiece(p.Side, m.Promo)
	}
	p.Castle &= castleMask[m.From] & castleMask[m.To]
	p.EP = NoSquare
	if m.Flags&DoublePush != 0 {
		p.EP = Square((int(m.From) + int(m.To)) / 2) // the square the pawn passed over
	}
	if p.Side == Black {
		p.FullMove++
	}
	p.Side = p.Side.Other()
	if p.EP != NoSquare && !epLegal(p) {
		p.EP = NoSquare // keep EP only when it changes the legal moves, so repetition keys compare correctly
	}
	return p
}

// epLegal reports whether the side to move has a legal en passant capture onto p.EP.
func epLegal(p Position) bool {
	back := -1 // a white pawn that captures onto EP stands one rank below it
	if p.Side == Black {
		back = 1
	}
	for _, df := range []int{-1, 1} {
		from, ok := p.EP.Step(df, back)
		if !ok || p.Board[from] != NewPiece(p.Side, Pawn) {
			continue
		}
		next := apply(p, Move{From: from, To: p.EP, Flags: Capture | EnPassant})
		if !attacked(&next, kingSquare(&next, p.Side), next.Side) {
			return true
		}
	}
	return false
}

// attacked reports whether a piece of colour by attacks sq. It looks outward from
// sq: a knight one knight step away, a pawn on the diagonal behind sq, and a slider
// at the end of a clear ray.
func attacked(p *Position, sq Square, by Color) bool {
	if hits(p, sq, knightSteps, NewPiece(by, Knight)) || hits(p, sq, kingSteps, NewPiece(by, King)) {
		return true
	}
	pawnRank := -1 // a white pawn attacks upward, so it stands one rank below sq
	if by == Black {
		pawnRank = 1
	}
	for _, df := range []int{-1, 1} {
		if s, ok := sq.Step(df, pawnRank); ok && p.Board[s] == NewPiece(by, Pawn) {
			return true
		}
	}
	return rayHits(p, sq, rookDirs, NewPiece(by, Rook), NewPiece(by, Queen)) ||
		rayHits(p, sq, bishopDirs, NewPiece(by, Bishop), NewPiece(by, Queen))
}

func hits(p *Position, sq Square, steps [][2]int, want Piece) bool {
	for _, d := range steps {
		if s, ok := sq.Step(d[0], d[1]); ok && p.Board[s] == want {
			return true
		}
	}
	return false
}

// rayHits reports whether the first piece on any ray from sq is a or b.
func rayHits(p *Position, sq Square, dirs [][2]int, a, b Piece) bool {
	for _, d := range dirs {
		for s, ok := sq.Step(d[0], d[1]); ok; s, ok = s.Step(d[0], d[1]) {
			if pc := p.Board[s]; pc != NoPiece {
				if pc == a || pc == b {
					return true
				}
				break
			}
		}
	}
	return false
}

func kingSquare(p *Position, c Color) Square {
	k := NewPiece(c, King)
	for s, pc := range p.Board {
		if pc == k {
			return Square(s)
		}
	}
	return NoSquare
}
