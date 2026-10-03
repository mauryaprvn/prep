package chess

import (
	"errors"
	"time"
)

// Color is a side. NoColor means "no side", for example no open draw offer.
type Color uint8

const (
	White Color = iota
	Black
	NoColor
)

func (c Color) Other() Color { return c ^ 1 }

// Kind is the type of a piece.
type Kind uint8

const (
	NoKind Kind = iota
	Pawn
	Knight
	Bishop
	Rook
	Queen
	King
)

// Piece packs a colour and a kind into one byte. The zero value is an empty square.
type Piece uint8

const NoPiece Piece = 0

func NewPiece(c Color, k Kind) Piece { return Piece(c)<<3 | Piece(k) }
func (p Piece) Kind() Kind           { return Kind(p & 7) }
func (p Piece) Color() Color         { return Color(p >> 3) }

// Square is an index from 0 (a1) to 63 (h8): rank*8 + file.
type Square int8

const NoSquare Square = -1

const (
	A1 Square = iota
	B1
	C1
	D1
	E1
	F1
	G1
	H1
)

const (
	A8 Square = 56 + iota
	B8
	C8
	D8
	E8
	F8
	G8
	H8
)

func (s Square) File() int { return int(s) % 8 }
func (s Square) Rank() int { return int(s) / 8 }

// Step returns the square df files and dr ranks away. It returns false off the board.
func (s Square) Step(df, dr int) (Square, bool) {
	f, r := s.File()+df, s.Rank()+dr
	if f < 0 || f > 7 || r < 0 || r > 7 {
		return NoSquare, false
	}
	return Square(r*8 + f), true
}

func (s Square) String() string {
	if s == NoSquare {
		return "-"
	}
	return string([]byte{'a' + byte(s.File()), '1' + byte(s.Rank())})
}

// CastleRights is a bit set. A right is lost for good when the king or that rook
// moves, or when the rook is captured on its start square.
type CastleRights uint8

const (
	WhiteKingside CastleRights = 1 << iota
	WhiteQueenside
	BlackKingside
	BlackQueenside
)

// MoveFlag marks what a move does besides moving one piece. Rules sets the flags;
// a client never does.
type MoveFlag uint8

const (
	Capture MoveFlag = 1 << iota
	DoublePush
	EnPassant
	Castle
	Promotion
)

// Status is the lifecycle state of a game.
type Status uint8

const (
	Waiting Status = iota // created; no clock runs
	Active                // moves are accepted
	Over                  // final; nothing changes
)

// Result is the outcome of a game that is Over.
type Result uint8

const (
	NoResult Result = iota
	WhiteWins
	BlackWins
	Draw
)

func winner(c Color) Result {
	if c == White {
		return WhiteWins
	}
	return BlackWins
}

// Reason says why a game is Over.
type Reason uint8

const (
	NoReason Reason = iota
	Checkmate
	Resignation
	Timeout
	Stalemate
	InsufficientMaterial
	TimeoutVsInsufficientMaterial
	Agreement
	ThreefoldRepetition
	FivefoldRepetition
	FiftyMoveRule
	SeventyFiveMoveRule
	Aborted
)

type PlayerID string

// Move is one move by one side. Immutable.
type Move struct {
	From, To Square
	Promo    Kind     // the kind a pawn becomes; NoKind for other moves
	Flags    MoveFlag // set by Rules, never by a client
}

// Position is one chess position: the six fields of a FEN string. Immutable:
// Rules.Apply returns a new Position and never changes its input.
type Position struct {
	Board    [64]Piece    // FEN field 1; indexed by Square
	Side     Color        // FEN field 2; the side to move
	Castle   CastleRights // FEN field 3
	EP       Square       // FEN field 4; set only when a legal en passant capture exists
	HalfMove int          // FEN field 5; moves since the last pawn move or capture
	FullMove int          // FEN field 6; starts at 1 and goes up after each Black move
}

// Repeats reports whether p and q count as the same position for the repetition
// rules. The two move counters do not count.
func (p Position) Repeats(q Position) bool {
	return p.Board == q.Board && p.Side == q.Side && p.Castle == q.Castle && p.EP == q.EP
}

// TimeControl is the clock setting of a game, for example 3 minutes + 2 seconds
// a move. The zero value means an untimed game. Immutable.
type TimeControl struct {
	Base      time.Duration
	Increment time.Duration
}

// Snapshot is an immutable copy of a game for clients. Game makes a new one after
// each change.
type Snapshot struct {
	GameID    string
	Version   int // goes up by one with each change; a listener drops older versions
	Ply       int // moves played so far; the next Submit sends this value
	FEN       string
	LastMove  string // UCI text; empty before the first move
	Check     bool   // the side to move is in check
	Status    Status
	Result    Result
	Reason    Reason
	Left      [2]time.Duration // time left for White and Black when the snapshot was made
	Deadline  time.Time        // when the side to move runs out of time; zero when no clock runs
	DrawOffer Color            // the side with an open draw offer; NoColor when none
}

var (
	ErrBadMoveText = errors.New("chess: move text is not UCI")
	ErrBadFEN      = errors.New("chess: bad FEN")
	ErrIllegalMove = errors.New("chess: illegal move")
	ErrNotYourTurn = errors.New("chess: not your turn")
	ErrNotPlayer   = errors.New("chess: not a player in this game")
	ErrStalePly    = errors.New("chess: ply does not match the game")
	ErrNotWaiting  = errors.New("chess: game already started")
	ErrNotActive   = errors.New("chess: game is not active")
	ErrNoOffer     = errors.New("chess: no draw offer from the other side")
	ErrNoClaim     = errors.New("chess: no draw claim is valid now")
)
