# Chess Game LLD

> Design a chess game for two players who play online. The players take turns. Each turn is one move of a piece between squares of the board. The game enforces the rules of chess, such as castling, en passant and promotion, and it detects check, checkmate, stalemate and a draw. A chess clock limits the time of each player. A player can resign or make a draw offer. Spectators watch the game live.

## 1. Interview Positioning

What the interviewer grades:

- A piece is a value: a colour and a kind. Movement rules are tables in one move generator, because a piece cannot see pins, castling rights or the en passant square.
- A legal move is a pseudo-legal move after which the mover's own king is not attacked. One test covers pins, discovered checks, moves into check, and en passant on an open rank.
- The position is an immutable value with the six FEN fields. The legality filter, the repetition rules and the snapshots then need no undo code.
- Castling needs the right, empty squares, and no attack on the king's start square or on the square it crosses. En passant is legal for one move only. Promotion needs the client to name the piece.
- Each way a game ends has a rule: checkmate, stalemate, dead position, threefold and fivefold repetition, 50 and 75 moves, resignation, agreement, and time. A timeout against a lone king is a draw.
- The clock check runs before every action. The flag timer only wakes the game, so a late timer cannot let a late move through.
- One lock per game, and each move carries a ply number. A retry or a stale client applies nothing twice.
- Perft counts prove the move generator.

**Staff signal:** A strong answer tests each move by the king's safety after the move, on an immutable position, and proves the generator with perft.

## 2. What Are We Designing?

The server side of one game between two players. It accepts moves, enforces the rules of chess, detects the end of the game, and runs the clock. It sends each change to the players and the spectators. The examples use one game: Alice plays White, Bob plays Black, and each has 3 minutes plus 2 seconds for each move.

Everything the rules need to know about a moment of the game fits in six fields. FEN, the standard text form of a position, writes them in one line:

![Position after 1. e4 a6 2. e5 d5](assets/chess-game-lld/01-position-fields.svg)

The board alone is not enough. White can capture the pawn on d5 en passant now, and never again after this move. Only the fourth field holds that fact. The game supports these actions:

| Action | What it does | Writes? |
|---|---|---|
| `Start` | Begin play and start the clock of the side to move. | Yes |
| `Submit` | Check one move for a given ply, apply it, press the clock, and detect the end of the game. | Yes |
| `Resign` | End the game. The other side wins. | Yes |
| `OfferDraw` / `AcceptDraw` | Open a draw offer. End the game in a draw when the other side accepts. | Yes |
| `ClaimDraw` | End the game in a draw by threefold repetition or by the 50-move rule. | Yes |
| `Abort` | Cancel a game before it starts. Nobody wins. | Yes |
| `Snapshot` | Return an immutable copy of the game: position, clocks and status. | No |

Out of scope: an engine that finds good moves, and matchmaking and ratings (HLD). Display notation (SAN) and variants such as Chess960 are extensions (see Extension Points).

## 3. Glossary

| Term | Meaning in this design |
|---|---|
| Position | The six FEN fields: board, side to move, castling rights, en passant square, halfmove clock and fullmove number. |
| FEN | Forsyth–Edwards Notation, a one-line text form of a position. Tests and snapshots use it. |
| UCI move | Move text with the from square, the to square and an optional promotion letter, for example `e2e4` or `e7e8q`. |
| Ply | One move by one side. The ply of a game is the count of moves played so far. |
| Pseudo-legal move | A move that follows the movement pattern of its piece. It can leave the mover's own king attacked. |
| Legal move | A pseudo-legal move after which the mover's own king is not attacked. |
| Attacked | A square is attacked by a side when a piece of that side can capture on it now. A pawn attacks only diagonally forward. |
| Pin | A piece cannot leave a line, because the move would expose its own king to an attack along that line. |
| Check | The king of the side to move is attacked. |
| Checkmate | The side to move is in check and has no legal move. It loses. |
| Stalemate | The side to move is not in check and has no legal move. The game is a draw. |
| Castling right | Permission to castle on one side. It is lost for good when the king or that rook moves, or when the rook is captured. |
| En passant square | The square that a pawn passed over on a double push. This design sets it only when a legal en passant capture onto it exists. |
| Halfmove clock | The count of moves since the last pawn move or capture. The 50-move and 75-move rules read it. |
| Repetition | Two positions with the same board, side to move, castling rights and en passant square. The move counters do not count. |
| Dead position | A position where no sequence of legal moves can end in checkmate. This design detects the material cases. |
| Claim | A player asks for a draw that the rules allow but do not force: threefold repetition, or 50 moves. |
| Copy-make | Apply a move to a copy of the position. The original value stays as it was. |
| Increment | Time added to a side after each of its moves. |
| Deadline | The instant the side to move runs out of time. |
| Flag | The clock state after the time of one side reaches zero. That side loses on time. |
| Snapshot | An immutable copy of the game that `Game` sends to clients after each change. |
| Perft | The count of leaf positions in the tree of legal moves to a given depth. Published counts test a move generator. |

## 4. Clarifying Questions

| Question | What it changes |
|---|---|
| Is this a server for remote players, or one local board? | A server needs a lock per game, a ply number on each move, and notifications. A local board needs none of them. |
| Which draw rules apply? | Repetition and the 50-move rule need the position history. A dead position needs a material test. FIDE rules are assumed. |
| Is threefold repetition automatic or a claim? | A claim needs `ClaimDraw`. FIDE: a claim at three occurrences, automatic at five. 50 moves is a claim; 75 moves is automatic. |
| Is there a clock? Increment or delay? | A clock adds `GameClock`, a flag timer and a timeout result. A Fischer increment is assumed; a delay is an extension. |
| What happens when time runs out and the opponent has only a king? | A draw, because a lone king cannot mate. `GameClock` cannot decide this alone; `Game` reads the position. |
| How does a client send a move? | As UCI text. The server matches it against its own legal moves, so the client never sets flags such as castling. |
| Can a client send the same move two times? | Yes, on a retry. A ply number on each move lets the game see a retry and apply it once. |
| Is undo required? | A takeback needs the other player's consent. The history of positions makes its effect two lines. Assumed out of scope (see Extension Points). |
| Is there a computer opponent? | A bot is a client that calls `Submit`. `Game` does not change. |
| Variants such as Chess960? | They change the start position and castling. They sit behind `Rules`. |

**Assumptions:** standard FIDE rules apply. One server process holds each game in memory. Moves arrive as UCI text. The clock uses a Fischer increment and starts at `Start`. Either player can claim threefold repetition or 50 moves. Fivefold repetition, 75 moves and dead positions end the game without a claim. There are no takebacks.

## 5. Requirements and Use Cases

| Requirement | Primary use case | Observable result |
|---|---|---|
| Accept only legal moves | Alice moves a knight that a bishop pins to her king. | `ErrIllegalMove`. The position does not change. |
| Special moves | Alice captures en passant right after Bob's double push. | The pawn moves diagonally and Bob's pawn leaves the board. One move later, the same capture is illegal. |
| Promotion | Alice sends `e7e8n`. | The pawn becomes a knight. `e7e8` without a letter is rejected. |
| Checkmate | 1. f3 e5 2. g4 Qh4 (Fool's mate). | `Over`, Black wins by `Checkmate`. |
| Stalemate | Black has no legal move and is not in check. | `Over`, a draw by `Stalemate`. |
| Draw by claim | The knights go out and back two times, and the start position occurs a third time. | `ClaimDraw` ends the game in a draw. At two occurrences, the claim fails. |
| Automatic draw | The fifth occurrence, the 75th move without a pawn move or capture, or king and bishop against king. | `Over`, a draw, without a claim. |
| Clock with increment | Alice takes 10 s for her first move in a 3 + 2 game. | Alice has 2:52. Bob's time runs. |
| Timeout | Bob does not move in time. | Alice wins by `Timeout`. If Alice has only her king, the game is a draw. |
| Safe retry | Alice's phone sends `e2e4` two times. | The move applies once. Players get one notification. |
| Live updates | Any change to the game. | Each player and spectator receives one `Snapshot` with a higher `Version`. |

## 6. How We Derive the Entities

**Nouns:** game, player, turn, move, piece, square, board, rule, castling, en passant, promotion, check, checkmate, stalemate, draw, chess clock, time, draw offer, spectator.

| Noun | Becomes | Reason |
|---|---|---|
| Game | Entity → `Game` | It has an ID and a lifecycle: `Waiting`, `Active`, `Over`. It owns the lock for every change. |
| Player | Attribute → `Game.players` | An ID in a seat. A human and a bot both call `Submit`, so no `Player` class is needed. |
| Turn | Attribute → `Position.Side` | The side to move. The same board with the other side to move is a different position. |
| Move | Value Object → `Move` | From, to, promotion kind and flags. Two moves with the same fields are the same move. |
| Piece | Value Object → `Piece` | A colour and a kind in one byte. Two white knights are equal. Its movement is a row in a table, not a subclass. |
| Square | Value Object → `Square` | An index from 0 to 63. |
| Board | Attribute → `Position.Board` | 64 bytes inside the position. No board rule works without the side to move, the castling rights and the en passant square. |
| Rule | Interface → `Rules` | A strategy: `Standard` generates and applies moves for FIDE chess, and a variant replaces it. |
| Castling | Attribute → `Move.Flags` | A king move with the `Castle` flag. `Apply` also moves the rook. The permission is `Position.Castle`. |
| En passant | Attribute → `Move.Flags` | A pawn capture with the `EnPassant` flag. Its target square is `Position.EP`. |
| Promotion | Attribute → `Move.Promo` | The kind the pawn becomes. |
| Check | Derived → `Rules.InCheck` | Computed from the position when needed. Never stored. |
| Checkmate | Attribute → `Game.reason` | `checkEnd` sets the reason `Checkmate` when the side to move has no legal move and is in check. |
| Stalemate | Attribute → `Game.reason` | The reason `Stalemate`: no legal move and no check. |
| Draw | Attribute → `Game.result` | The result `Draw`. The reason says which rule caused it. |
| Chess clock | Entity → `GameClock` | It has its own lifecycle, from `ClockReady` to `ClockFlagged` or `ClockStopped`. `Game` creates and owns it. |
| Time | Interface → `TimeSource` | A port: the current time and the flag timer. Tests replace it with a fake. |
| Draw offer | Attribute → `Game.drawOffer` | The side with an open offer, or `NoColor`. A move by the other side clears it. |
| Spectator | Interface → `Listener` | A port: anyone who receives a `Snapshot` after each change. Players and spectators use the same interface. |

**Responsibilities:** each type that the design keeps, with its one responsibility.

```text
Game         own one game: seats, position history, clock, draw offer, status; one lock
Position     hold one immutable chess position: the six FEN fields
Move         record one move: from, to, promotion kind, flags
Piece        pack a colour and a kind into one byte
Square       name one of the 64 squares
Rules        generate legal moves, apply a move, test check and dead positions
Standard     implement Rules for FIDE chess with offset tables
GameClock    keep the time of each side; charge it, add the increment, flag at zero
TimeControl  hold the base time and the increment
TimeSource   give the current time and start the flag timer
Timer        stop a flag timer that is no longer needed
Listener     receive a Snapshot after each change
Snapshot     give clients an immutable copy of the game
```

## 7. Core Types

The full code, with perft tests and a test for each example in this note, is in [labs/lld/chess](../../labs/lld/chess/). Run it with `go test -race ./...`.

### Primitives and Enums

```go
// Color is a side. NoColor means "no side", for example no open draw offer.
type Color uint8

const (
	White Color = iota
	Black
	NoColor
)

func (c Color) Other() Color { return c ^ 1 }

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

func NewPiece(c Color, k Kind) Piece { return Piece(c)<<3 | Piece(k) }
func (p Piece) Kind() Kind           { return Kind(p & 7) }
func (p Piece) Color() Color         { return Color(p >> 3) }

// Square is an index from 0 (a1) to 63 (h8): rank*8 + file.
type Square int8

const NoSquare Square = -1

// Step returns the square df files and dr ranks away. It returns false off the board.
func (s Square) Step(df, dr int) (Square, bool) {
	f, r := s.File()+df, s.Rank()+dr
	if f < 0 || f > 7 || r < 0 || r > 7 {
		return NoSquare, false
	}
	return Square(r*8 + f), true
}

// CastleRights is a bit set: WhiteKingside, WhiteQueenside, BlackKingside, BlackQueenside.
type CastleRights uint8

// MoveFlag marks what a move does besides moving one piece: Capture, DoublePush,
// EnPassant, Castle, Promotion. Rules sets the flags; a client never does.
type MoveFlag uint8

type Status uint8     // Waiting, Active, Over
type Result uint8     // NoResult, WhiteWins, BlackWins, Draw
type ClockState uint8 // ClockReady, ClockRunning, ClockFlagged, ClockStopped

// Reason says why a game is Over: Checkmate, Resignation, Timeout, Stalemate,
// InsufficientMaterial, TimeoutVsInsufficientMaterial, Agreement,
// ThreefoldRepetition, FivefoldRepetition, FiftyMoveRule, SeventyFiveMoveRule, Aborted.
type Reason uint8

type PlayerID string
```

### Value Types

```go
// Move is one move by one side. Immutable.
type Move struct {
	From, To Square
	Promo    Kind     // the kind a pawn becomes; NoKind for other moves
	Flags    MoveFlag // set by Rules, never by a client
}

// Position is one chess position: the six FEN fields. Immutable: Rules.Apply
// returns a new Position and never changes its input.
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

// TimeControl is the clock setting, for example 3 minutes + 2 seconds a move.
// The zero value means an untimed game. Immutable.
type TimeControl struct {
	Base      time.Duration
	Increment time.Duration
}

// Snapshot is an immutable copy of a game for clients. Game makes a new one
// after each change.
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
```

`Position` has no pointers, so an assignment copies all of it: 88 bytes, 64 of them the board. Copy-make, `==` on the board array, and snapshots depend on this.

### Interfaces

```go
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

// TimeSource is called by Game; implemented by RealTime and, in tests, fakeTime.
// It gives the time and starts the flag timer.
type TimeSource interface {
	Now() time.Time
	AfterFunc(d time.Duration, f func()) Timer
}

// Timer is called by Game to stop an old flag timer; implemented by *time.Timer.
type Timer interface {
	Stop() bool
}

// Listener is called by Game after the game lock is released; implemented by the
// connection hub that sends snapshots to players and spectators.
type Listener interface {
	OnUpdate(s Snapshot)
}
```

### Entities

```go
// Game is the aggregate root. Every change to a game goes through its methods,
// under its one lock: the position history, the clock, the draw offer and the status.
type Game struct {
	mu        sync.Mutex
	ID        string
	players   [2]PlayerID // indexed by Color
	rules     Rules
	time      TimeSource
	clock     *GameClock // nil in an untimed game
	timer     Timer      // the flag timer of the current ply
	status    Status
	result    Result
	reason    Reason
	history   []Position // history[0] is the start; the last entry is the current position
	moves     []Move     // moves[i] was played in history[i]
	legal     []Move     // the legal moves in the current position
	drawOffer Color      // the side with an open draw offer; NoColor when none
	version   int
	listeners []Listener
}

// GameClock keeps the time of both sides. It reads no time itself: Game reads
// the time once for each action and passes it in, so one action sees one instant.
type GameClock struct {
	state     ClockState
	inc       time.Duration
	left      [2]time.Duration // time left for each side at the start of its current turn
	running   Color            // the side whose time runs; NoColor unless ClockRunning
	turnStart time.Time
}

// Standard implements Rules for FIDE chess. It has no state: movement is data in
// offset tables that one step function and one slide function read.
type Standard struct{}

// RealTime is the production TimeSource: time.Now and time.AfterFunc.
type RealTime struct{}
```

## 8. Entity and Communication Diagram

```mermaid
classDiagram
    direction LR
    %% ── Interfaces ──
    class Rules {
        <<interface>>
        +Start() Position
        +LegalMoves(p Position) []Move
        +Apply(p Position, m Move) Position
        +InCheck(p Position) bool
        +Dead(p Position) bool
    }
    class TimeSource {
        <<interface>>
        +Now() time.Time
        +AfterFunc(d time.Duration, f func()) Timer
    }
    class Timer {
        <<interface>>
        +Stop() bool
    }
    class Listener {
        <<interface>>
        +OnUpdate(s Snapshot) void
    }
    %% ── Concrete classes ──
    class Game {
        -mu sync.Mutex
        +ID string
        -players [2]PlayerID
        -rules Rules
        -time TimeSource
        -clock *GameClock
        -timer Timer
        -status Status
        -result Result
        -reason Reason
        -history []Position
        -moves []Move
        -legal []Move
        -drawOffer Color
        -version int
        -listeners []Listener
        +Start() (Snapshot, error)
        +Submit(player PlayerID, ply int, uci string) (Snapshot, error)
        +Resign(player PlayerID) (Snapshot, error)
        +OfferDraw(player PlayerID) (Snapshot, error)
        +AcceptDraw(player PlayerID) (Snapshot, error)
        +ClaimDraw(player PlayerID) (Snapshot, error)
        +Abort(player PlayerID) (Snapshot, error)
        +Snapshot() Snapshot
        +Subscribe(l Listener) void
    }
    class GameClock {
        -state ClockState
        -inc time.Duration
        -left [2]time.Duration
        -running Color
        -turnStart time.Time
        +Start(side Color, now time.Time) void
        +Left(side Color, now time.Time) time.Duration
        +Deadline() time.Time
        +Flag(now time.Time) bool
        +Press(now time.Time) void
        +Stop(now time.Time) void
    }
    class Standard {
        +Start() Position
        +LegalMoves(p Position) []Move
        +Apply(p Position, m Move) Position
        +InCheck(p Position) bool
        +Dead(p Position) bool
    }
    class RealTime {
        +Now() time.Time
        +AfterFunc(d time.Duration, f func()) Timer
    }
    %% ── Value types ──
    class Position {
        +Board [64]Piece
        +Side Color
        +Castle CastleRights
        +EP Square
        +HalfMove int
        +FullMove int
        +Repeats(q Position) bool
        +FEN() string
    }
    class Move {
        +From Square
        +To Square
        +Promo Kind
        +Flags MoveFlag
        +UCI() string
    }
    class TimeControl {
        +Base time.Duration
        +Increment time.Duration
    }
    class Snapshot {
        +GameID string
        +Version int
        +Ply int
        +FEN string
        +LastMove string
        +Check bool
        +Status Status
        +Result Result
        +Reason Reason
        +Left [2]time.Duration
        +Deadline time.Time
        +DrawOffer Color
    }
    %% ── Realizations ──
    Standard ..|> Rules
    RealTime ..|> TimeSource
    %% ── Aggregations and compositions ──
    Game o-- "1" Rules
    Game o-- "1" TimeSource
    Game o-- "*" Listener
    Game "1" *-- "0..1" GameClock
    Game "1" *-- "1..*" Position : history
    Game "1" *-- "*" Move : moves and legal
    %% ── Associations ──
    Game --> "0..1" Timer : flag timer
    %% ── Dependencies ──
    Rules ..> Position : reads and returns
    Rules ..> Move : returns
    TimeSource ..> Timer : returns
    GameClock ..> TimeControl : built from
    Game ..> Snapshot : builds
    Listener ..> Snapshot : receives
```

## 9. Design Patterns Used

| Pattern | Where | Why it fits |
|---|---|---|
| Strategy | `Rules`: `Standard` | A variant changes the start position, castling or the end rules. `Game` keeps the turn order, the clock and the claims, and does not change. |
| Value Object | `Position`, `Move`, `Snapshot` | A move makes a new `Position`. The legality filter, the repetition rules and the clients read values that no code changes later. |
| Aggregate | `Game` | One move changes the history, the clock, the draw offer and maybe the status. One lock makes the four changes one step. |
| Observer | `Listener` | Players and spectators get each `Snapshot` after the lock is released, so a slow connection cannot hold the game. |
| Adapter | `TimeSource`, `Timer` | Production wraps `time.Now` and `time.AfterFunc`. Tests use a fake that moves only on `Advance`, so no test sleeps. |

### SOLID in This Design

**Single Responsibility:** `Standard` changes when the movement rules change. `Game` changes when the rules for turns, claims, offers or time change. `GameClock` changes when the time rule changes, for example a delay instead of an increment. A `Listener` changes with the transport.

**Open/Closed:** Chess960 is a new `Chess960` type that implements `Rules`. It has its own `Start` and castling generator, and it reuses `stepMoves`, `slideMoves`, `pawnMoves` and `attacked`. `Game` does not change. A new push channel is a new `Listener`.

**Liskov Substitution:** every `Rules` must return only moves after which the mover's king is not attacked, and its `Apply` must not change its input. Every `TimeSource` must run a timer function no earlier than the duration it got. If a source runs it early, `onTimer` finds time left and arms the timer again.

**Interface Segregation:** `Rules` has five methods, and `Game` calls all five. A puzzle checker or an engine needs only `LegalMoves` and `Apply`. When the first such caller arrives, split a `MoveGen` interface out of `Rules`. `Listener` and `Timer` have one method each.

**Dependency Inversion:** `NewGame` receives `Rules`, `TimeSource` and the start `Position`, and `Subscribe` receives each `Listener`. `Game` creates only the `GameClock` that it owns, at construction.

## 10. Conceptual Foundations

### Legal moves from pseudo-legal moves

Three properties define the move generator:

1. A pseudo-legal move follows the movement pattern of its piece and the pieces on the board.
2. A pseudo-legal move is legal when the mover's own king is not attacked after it.
3. Checkmate and stalemate both mean "no legal move". The check test separates them.

![Legal move filter: copy, apply, test the king](assets/chess-game-lld/02-legal-filter.svg)

The naive alternative has a rule for each hazard: pins, check evasion, king steps and en passant. Each rule is a place for a bug, and section 14 shows one that a pin rule misses. The filter replaces all of them with one question. In Go, `LegalMoves` calls `pseudoMoves`, then keeps each move `m` for which `attacked(apply(p, m), king, enemy)` is false.

### The position as an immutable value

1. `Position` holds arrays and integers, and no pointers. An assignment copies it.
2. `Apply` takes a `Position` by value and returns a new one. The input does not change.
3. Two positions compare with `==` on their fields, so the repetition rules need no hash.

The naive alternative is one mutable board with make and unmake. A move does not hold the old castling rights, the old en passant square, the old halfmove clock or the captured piece. Unmake must save and restore all four, and section 14 shows the bug when it does not. Engines accept that cost for speed. A game server checks about 40 candidate moves for each accepted move, and a whole `Submit` with all its copies takes about 4 µs.

### The attack test from the target square

![attacked(e4, Black): probes outward from the square](assets/chess-game-lld/03-attack-rays.svg)

1. The test starts at the target square and looks outward. It does not visit the enemy pieces.
2. Each probe uses one movement pattern. Knight steps find a knight, clear rays find a rook, bishop or queen, and the diagonal behind the square finds a pawn.
3. Attacks are symmetric for every piece except the pawn: a knight on X attacks Y if a knight on Y attacks X. The pawn probe looks at the diagonal behind the square.

The naive alternative builds every enemy move and looks for one that lands on the square. It builds about 40 moves to answer one yes-or-no question. The outward test reads at most 18 single squares and 8 rays, and each ray stops at the first piece. The same function serves `InCheck`, the castling rule and the legality filter.

### The lazy clock

1. The clock stores the time left at the start of the current turn, and the instant that turn started.
2. The time left now is that stored value minus the time since the turn started.
3. Each action reads the time once and compares it with the deadline before it changes anything.

The naive alternative is a ticker that subtracts one second each second. It has a one-second resolution, it drifts under load, and it needs a goroutine for each game. A lazy clock needs one subtraction. The flag timer only ends a game in which the side to move never acts again.

## 11. External Inputs

| Client input | Source | Game call |
|---|---|---|
| Move text such as `e7e8q`, with the ply the client has seen | Player connection | `Submit(player, ply, uci)` |
| Resign button | Player connection | `Resign(player)` |
| Draw offer, or accept | Player connection | `OfferDraw(player)`, `AcceptDraw(player)` |
| Draw claim | Player connection | `ClaimDraw(player)` |
| Flag timer of a ply fires | `TimeSource` | `onTimer(ply)` |
| Match found | Matchmaker | `NewGame(id, players, rules, start, tc, ts)`, then `Start` |

The connection adapter turns each message into one method call. `ParseUCI` reads the move text into a from square, a to square and a promotion kind. It returns `ErrBadMoveText` for any other text. `Submit` then looks for the legal move with the same three values:

```go
for _, m := range g.legal {
	if m.From == from && m.To == to && m.Promo == promo {
		g.play(m, now) // m carries the flags that Rules set
		return true, nil
	}
}
return false, ErrIllegalMove
```

> [!IMPORTANT]
> The client never sends flags. If a client could set the castling or en passant flag, `Apply` would move a rook or remove a pawn against the rules. The server takes every flag from its own legal move.

Tests replace the inputs on both sides. They call the `Game` methods directly, and `fakeTime` moves the time only when a test calls `Advance`.

## 12. State Machine: Game

![State machine: Game](assets/chess-game-lld/04-game-state-machine.svg)

| From | Event | Guard | To | Effect |
|---|---|---|---|---|
| [*] | NewGame | | Waiting | compute the legal moves of the start position |
| Waiting | Start | | Active | start the clock of the side to move; arm the flag timer |
| Waiting | Abort | | Over | reason Aborted; no result |
| Active | Submit | legal move; the game goes on | Active | apply; press the clock; clear the other side's draw offer; arm the flag timer |
| Active | Submit | legal move; no legal reply; the reply side is in check | Over | the mover wins by Checkmate |
| Active | Submit | legal move; no legal reply; no check | Over | draw by Stalemate |
| Active | Submit | legal move; dead position | Over | draw by InsufficientMaterial |
| Active | Submit | legal move; fifth occurrence of the position | Over | draw by FivefoldRepetition |
| Active | Submit | legal move; halfmove clock reaches 150 | Over | draw by SeventyFiveMoveRule |
| Active | Submit | illegal move, stale ply, or not the player's turn | Active | return an error; no change |
| Active | Flag | no time left; the other side has more than a king | Over | the other side wins by Timeout |
| Active | Flag | no time left; the other side has only its king | Over | draw by TimeoutVsInsufficientMaterial |
| Active | Resign | | Over | the other side wins by Resignation |
| Active | OfferDraw | no open offer from the other side | Active | record the offer |
| Active | OfferDraw | open offer from the other side | Over | draw by Agreement |
| Active | AcceptDraw | open offer from the other side | Over | draw by Agreement |
| Active | ClaimDraw | third occurrence of the position | Over | draw by ThreefoldRepetition |
| Active | ClaimDraw | halfmove clock at 100 or more | Over | draw by FiftyMoveRule |

`Flag` is not a client message. `update` raises it before every action, and the flag timer raises it when no action comes. Every public method runs through `update`:

```go
// update runs change under the lock, after the clock check that every action
// shares. It notifies listeners after the lock is released.
func (g *Game) update(change func(now time.Time) (bool, error)) (Snapshot, error) {
	g.mu.Lock()
	now := g.time.Now()
	flagged := g.status == Active && g.clock != nil && g.clock.Flag(now)
	if flagged {
		g.endOnTime(now)
	}
	changed, err := change(now)
	if flagged || changed {
		g.version++
	}
	snap, listeners := g.snapshot(now), g.listeners
	g.mu.Unlock()
	if flagged || changed {
		for _, l := range listeners {
			l.OnUpdate(snap)
		}
	}
	return snap, err
}
```

`Submit` checks the ply before the turn. A ply that is already played is either a retry of the same move, which changes nothing, or a stale request:

```go
func (g *Game) Submit(player PlayerID, ply int, uci string) (Snapshot, error) {
	return g.update(func(now time.Time) (bool, error) {
		from, to, promo, err := ParseUCI(uci)
		if err != nil {
			return false, err
		}
		if ply < len(g.moves) {
			m := g.moves[ply]
			if g.players[g.history[ply].Side] == player && m.From == from && m.To == to && m.Promo == promo {
				return false, nil // a retry of a move already played
			}
			return false, ErrStalePly
		}
		if g.status != Active {
			return false, ErrNotActive
		}
		pos := g.current()
		if g.players[pos.Side] != player {
			return false, ErrNotYourTurn
		}
		if ply != len(g.moves) {
			return false, ErrStalePly
		}
		for _, m := range g.legal {
			if m.From == from && m.To == to && m.Promo == promo {
				g.play(m, now)
				return true, nil
			}
		}
		return false, ErrIllegalMove
	})
}
```

`play` holds the first Submit row of the table, and `checkEnd` holds the five rows that end the game without a claim:

```go
// play applies a legal move: a new position, the clock press, the offer and the end checks.
func (g *Game) play(m Move, now time.Time) {
	next := g.rules.Apply(g.current(), m)
	g.history = append(g.history, next)
	g.moves = append(g.moves, m)
	g.legal = g.rules.LegalMoves(next)
	if g.drawOffer == next.Side {
		g.drawOffer = NoColor // a move declines the opponent's open offer
	}
	if g.clock != nil {
		g.clock.Press(now)
	}
	g.checkEnd(now)
	if g.status == Active && g.clock != nil {
		g.armFlag(now)
	}
}

// checkEnd ends the game when the current position ends it without a claim.
// Checkmate comes first: it wins even when the same move also reaches 75 moves.
func (g *Game) checkEnd(now time.Time) {
	pos := g.current()
	switch {
	case len(g.legal) == 0 && g.rules.InCheck(pos):
		g.end(winner(pos.Side.Other()), Checkmate, now)
	case len(g.legal) == 0:
		g.end(Draw, Stalemate, now)
	case g.rules.Dead(pos):
		g.end(Draw, InsufficientMaterial, now)
	case g.repetitions() >= 5:
		g.end(Draw, FivefoldRepetition, now)
	case pos.HalfMove >= 150:
		g.end(Draw, SeventyFiveMoveRule, now)
	}
}
```

`g.legal` serves two jobs. `Submit` matches the client's move against it, and `checkEnd` reads its length. So the generator runs once for each accepted move.

### Repetition from the history

A pawn move or a capture cannot be undone, so no position before it can repeat a later one. The halfmove clock counts the moves since that point, so the scan stops after `HalfMove` positions. It also steps by two, because a repeated position must have the same side to move:

```go
// repetitions counts how often the current position has occurred. Only the last
// HalfMove positions can match it: a pawn move or a capture cannot be undone.
func (g *Game) repetitions() int {
	last := len(g.history) - 1
	cur := g.history[last]
	n := 1
	for i := last - 2; i >= 0 && i >= last-cur.HalfMove; i -= 2 {
		if g.history[i].Repeats(cur) {
			n++
		}
	}
	return n
}
```

The scan reads at most 75 positions, because the game ends at a halfmove clock of 150. A position whose castling rights changed does not match, because `Repeats` compares `Castle`. A test lets the kings step out and back. The start position has rights and the later ones do not, so the claim needs three later occurrences.

> [!CAUTION]
> `EP` must be set only when a legal en passant capture exists. FEN conventions differ here: some tools write the square after every double push. If `Position` copied that, two positions with the same legal moves would differ in `EP`, and a real repetition would not count. `apply` and `ParseFEN` both clear `EP` when no legal capture uses it.

`ClaimDraw` and the other actions are short:

```go
// ClaimDraw ends the game in a draw when the current position has occurred three
// times, or after 50 moves by each side without a pawn move or a capture.
func (g *Game) ClaimDraw(player PlayerID) (Snapshot, error) {
	return g.update(func(now time.Time) (bool, error) {
		if _, err := g.seat(player); err != nil {
			return false, err
		}
		if g.status != Active {
			return false, ErrNotActive
		}
		switch {
		case g.repetitions() >= 3:
			g.end(Draw, ThreefoldRepetition, now)
		case g.current().HalfMove >= 100:
			g.end(Draw, FiftyMoveRule, now)
		default:
			return false, ErrNoClaim
		}
		return true, nil
	})
}
```

`Resign`, `OfferDraw`, `AcceptDraw` and `Abort` follow the same form: find the seat, check the status, then call `end` or set `drawOffer`. `OfferDraw` while the other side's offer is open counts as an accept, so two crossed offers end in a draw.

## 13. Sub-Component Lifecycle: Clock

The clock is the one part of a game that changes when nobody acts. Two sources can end a game at the same moment: a move from a player and the flag timer from the runtime. A timer can also fire after the move that made it useless, and the network delays every move by a different amount. The clock must give the same result for every order of these events.

![Sub-component lifecycle: GameClock](assets/chess-game-lld/05-clock-lifecycle.svg)

| From | Event | Guard | To | Effect |
|---|---|---|---|---|
| [*] | NewGameClock | | ClockReady | each side gets the base time |
| ClockReady | Start(side) | | ClockRunning | `turnStart = now`; the time of side runs |
| ClockReady | Stop | | ClockStopped | the game was aborted |
| ClockRunning | Press | | ClockRunning | `left[running] += Increment − used`; the other side runs |
| ClockRunning | Flag | time left | ClockRunning | |
| ClockRunning | Flag | no time left | ClockFlagged | `left[running] = 0` |
| ClockRunning | Stop | | ClockStopped | freeze the time of both sides |
| ClockFlagged | Stop | | ClockFlagged | |

`GameClock` reads no time itself. `update` reads the time once, under the lock, and passes the same `now` to `Flag`, `Press` and the snapshot. So a move that passes `Flag` cannot fail in `Press` a microsecond later.

```go
// Left returns the time side has at now. Only the running side's time goes down.
func (c *GameClock) Left(side Color, now time.Time) time.Duration {
	if c.state != ClockRunning || side != c.running {
		return c.left[side]
	}
	return max(c.left[side]-now.Sub(c.turnStart), 0)
}

// Deadline returns the instant the running side reaches zero.
func (c *GameClock) Deadline() time.Time {
	return c.turnStart.Add(c.left[c.running])
}

// Flag moves the clock to ClockFlagged when the running side has no time left at now.
// It returns false and changes nothing when time is left.
func (c *GameClock) Flag(now time.Time) bool {
	if c.state != ClockRunning || c.Left(c.running, now) > 0 {
		return false
	}
	c.left[c.running], c.state = 0, ClockFlagged
	return true
}

// Press ends the running side's turn: charge the time used, add the increment,
// and run the other side. Game calls Flag first, so the side still has time left.
func (c *GameClock) Press(now time.Time) {
	side := c.running
	c.left[side] += c.inc - now.Sub(c.turnStart)
	c.running, c.turnStart = side.Other(), now
}
```

### Normal path: two moves in a 3 + 2 game

```text
 t = 0:00   Start(White)
 ┌────────────────────────────────┐
 │ ClockRunning   White runs      │   left  W 3:00  B 3:00    deadline 0:00 + 3:00 = 3:00
 └───────────────┬────────────────┘   armFlag(ply 0): timer at 3:00
                 │ Press at 0:10: White used 0:10, gets +0:02
 ┌───────────────▼────────────────┐
 │ ClockRunning   Black runs      │   left  W 2:52  B 3:00    deadline 0:10 + 3:00 = 3:10
 └───────────────┬────────────────┘   armFlag(ply 1): stop the ply-0 timer, new timer at 3:10
                 │ Press at 0:30: Black used 0:20, gets +0:02
 ┌───────────────▼────────────────┐
 │ ClockRunning   White runs      │   left  W 2:52  B 2:42    deadline 0:30 + 2:52 = 3:22
 └────────────────────────────────┘   armFlag(ply 2): new timer at 3:22
```

The snapshot after each press carries both values of `left` and the deadline. A client counts down from the deadline with its own clock. The server value decides.

### Timeout: Bob does not move

```text
t = 0:10   Alice plays e2e4. Black runs: left 3:00, deadline 3:10. Timer for ply 1 at 3:10.
t = 1:00   A spectator reads Snapshot. update: Flag(1:00) finds 2:10 left. No change.
t = 3:10   The ply-1 timer fires: onTimer(1) → update → Flag(3:10) finds 0 left → ClockFlagged.
           endOnTime: White has more than a king → WhiteWins by Timeout. version + 1. Notify.
t = 3:11   Bob's move arrives. update: status is Over → ErrNotActive.
```

If Alice had only her king, `endOnTime` would give a draw by `TimeoutVsInsufficientMaterial`. A lone king cannot mate, so the side with time has nothing to win with.

### Stale timers and late moves

![A move and the flag timer race for the lock](assets/chess-game-lld/06-flag-race.svg)

The time that `update` reads under the lock decides each case in the figure.

In the first case, Bob's move takes the lock 2 µs before the deadline. `Flag` finds time left, and the move applies. The ply-1 timer fires during the move and waits for the lock, so `Stop` in `armFlag` returns false. When the timer function runs, it finds ply 2, and `Flag` finds time left for Alice. Nothing changes.

In the second case, the runtime runs the ply-1 timer late. Bob's move takes the lock 3 µs after the deadline. `update` calls `Flag` before the move and ends the game on time, so `Submit` returns `ErrNotActive`. The timer function then finds the game `Over`.

```go
// armFlag starts the flag timer for the current ply. The timer only wakes the
// game; the clock check in update decides whether time ran out.
func (g *Game) armFlag(now time.Time) {
	if g.timer != nil {
		g.timer.Stop()
	}
	ply := len(g.moves)
	g.timer = g.time.AfterFunc(g.clock.Deadline().Sub(now), func() { g.onTimer(ply) })
}

// onTimer runs when the flag timer of ply fires. update has already flagged the
// clock if time ran out. A timer from an older ply finds a different ply and does nothing.
func (g *Game) onTimer(ply int) {
	g.update(func(now time.Time) (bool, error) {
		if g.status == Active && len(g.moves) == ply {
			g.armFlag(now) // fired before the deadline; wait again
		}
		return false, nil
	})
}

// endOnTime ends the game after the side to move ran out of time. The other side
// wins, unless it has only its king: then it cannot mate, and the game is a draw.
func (g *Game) endOnTime(now time.Time) {
	pos := g.current()
	other := pos.Side.Other()
	if loneKing(&pos, other) {
		g.end(Draw, TimeoutVsInsufficientMaterial, now)
		return
	}
	g.end(winner(other), Timeout, now)
}
```

> [!WARNING]
> Do not end a game inside the timer function without a fresh check. `timer.Stop()` returns false when the function has already started, so a stale timer can run after a move. If it ended the game on its own, Bob would lose on time with time left on his clock.

The ply in the timer is safe because plies only go up while a clock runs. A takeback would make a ply repeat, so a design with takebacks needs a timer generation counter instead.

### Clock configuration

| Value | Too low | Too high |
|---|---|---|
| `TimeControl.Base` | Games end on time before the position is decided. | Games take long, and servers hold more live games. |
| `TimeControl.Increment` | A player with a won endgame loses on time while the moves are still simple. | A player can stall without risk, because each move gives back more time than it costs. |
| Lag credit (an extension, not in the lab) | Players far from the server lose network delay on every move. | A client can claim less time than it used. |

### The clock in the snapshot

`Snapshot.Left` holds the time of both sides at the moment of the snapshot, and `Snapshot.Deadline` holds the deadline of the side to move. `Deadline` is zero when no clock runs, for example after the game ends. `Game` uses the clock in two places only: `update` asks `Flag` before every action, and `play` calls `Press` after each accepted move.

## 14. Why Not the Naive Approach?

### Naive 1: Each piece class checks its own move

```text
White: Ke1, Nd2      Black: Ke8, Bb4

  4  . b . . . . . .      Knight.CanMove(d2, f3)?
  3  . . . . . . . .        L-shape: yes. f3 empty: yes.     → accepted
  2  . . . N . . . .
  1  . . . . K . . .      Board after Nf3:
     a b c d e f g h        b4 → c3 → d2 → e1 is a clear diagonal
                            the bishop attacks the king      → an illegal move was accepted
```

**Fails because:** a piece knows its own pattern only. The pin, the check, the castling right and the en passant square all depend on the whole position.

### Naive 2: Pin rays from the king

```text
White: Ka5, Pe5      Black: Kh1, Pd5 (just played d7-d5), Rh5

  5  K . . p P . . r      Pin rule: walk from a5 toward h5.
     a b c d e f g h        the first piece, d5, is Black   → no white piece is pinned
                          exd6 en passant removes d5 AND e5 from rank 5:
                            a5 . . . . . . h5               → the rook attacks the king
```

**Fails because:** a pin rule assumes that one piece leaves the line. En passant removes two pieces from the same rank. Engines with pin rays add a special case for it. Copy-make needs none, and perft position 3 tests it.

### Naive 3: Generate every enemy move to find check

```text
Question: is e1 attacked after a candidate move?

Enemy move generation    visit 64 squares, walk every ray of every piece,
                         build about 40 moves, look for one that ends on e1
Outward test from e1     8 knight squares + 8 king squares + 2 pawn squares,
                         8 rays that each stop at the first piece

About 40 candidates      about 1,600 enemy moves built   vs   40 outward tests
for each position
```

**Fails because:** it builds about 40 moves to answer one yes-or-no question about one square, for each candidate move.

### Naive 4: Make and unmake on one shared board

```text
Position: White Ke1, Rh1, right K. The filter tries each candidate in turn.

make     Rh1-h2      board: rook on h2    rights: -     castleMask[h1] clears K
unmake   Rh2-h1      board: rook on h1    rights: -     the move holds no old rights
after the filter     the position has lost K for good
next turn            e1-g1 is never generated again
```

**Fails because:** a move does not hold the old castling rights, the old en passant square, the old halfmove clock or the captured piece. Unmake must save all four. Copy-make keeps them in the original value.

## 15. Chosen Algorithm: Visualised

`LegalMoves` runs four generators, one for each movement shape, then one filter. Cases 1 to 4 make pseudo-legal moves. Case 5 removes the moves that leave the king attacked.

### Case 1: Knight and king steps

```text
Knight on d4. White pawn on e2 (own). Black pawn on f5 (enemy).

  6  . . x . x . . .
  5  . x . . . X . .      X = capture: f5 holds a black pawn
  4  . . . N . . . .
  3  . x . . . x . .
  2  . . x . P . . .      e2 holds a white pawn: skipped
     a b c d e f g h

knightSteps = (±1, ±2), (±2, ±1): 8 offsets → 7 moves, 1 of them a capture
```

**Result:** each step needs one bounds test and one square read. The king uses the same function with `kingSteps`, the 8 neighbours.

### Case 2: Bishop, rook and queen rays

```text
Rook on d4. White bishop on d6 (own). Black knight on g4 (enemy).

  6  . . . B . . . .      d6: own piece, the ray stops before it
  5  . . . x . . . .
  4  x x x R x x X .      g4: capture, then the ray stops
  3  . . . x . . . .
  2  . . . x . . . .
  1  . . . x . . . .
     a b c d e f g h

rookDirs = (±1, 0), (0, ±1): 4 rays → 1 + 3 + 3 + 3 = 10 moves, 1 of them a capture
```

**Result:** a ray stops at the edge or at the first piece, and it includes that piece if it is an enemy. The queen walks the rook rays and the bishop rays.

### Case 3: Pawn moves

```text
White pawns on a5, e2 and g7. Black pawns on b5 (just played b7-b5) and d3.

  8  . . . . . . o .      g7-g8: promotion to Q, R, B or N → 4 moves
  7  . . . . . . P .
  6  . e . . . . . .      e = en passant square b6: a5xb6, the pawn on b5 leaves
  5  P p . . . . . .
  4  . . . . o . . .      e2-e4: double push through an empty e3
  3  . . . p o . . .      e2-e3: push; e2xd3: diagonal capture
  2  . . . . P . . .
     a b c d e f g h
```

**Result:** a pawn is the only piece whose capture squares differ from its move squares. Its moves also depend on its colour, its rank and the last move. One function holds all five rules.

### Case 4: Castling

![Castling: squares that must be empty and squares that must be safe](assets/chess-game-lld/07-castling-squares.svg)

```text
Rule             Right   Empty          Safe        Destination
White kingside   K       f1 g1          e1 f1       g1: the filter checks it
White queenside  Q       d1 c1 b1       e1 d1       c1: the filter checks it; b1 may be attacked
Black kingside   k       f8 g8          e8 f8       g8: the filter checks it
Black queenside  q       d8 c8 b8       e8 d8       c8: the filter checks it; b8 may be attacked
```

**Result:** the castle generator checks the right, the empty squares, and two safe squares. The legality filter checks the destination, as for any king move.

### Case 5: The legality filter

```text
for each pseudo-legal move m:
    next = apply(p, m)                         copy-make: p does not change
    keep m when the mover's king is not attacked in next

Pinned knight    Nd2-f3      next: b4 → c3 → d2 → e1 is clear      → dropped
En passant       exd6        next: a5 → b5 ... g5 → h5 is clear    → dropped
King step        Ke1-f1      next: nothing attacks f1              → kept
```

**Result:** pins, discovered checks, king steps into check, and the en passant capture that opens a rank all fail the same test. No case needs its own code.

## 16. Chosen Algorithm: Code

Movement is data. Two tables of offsets and two of directions serve five piece kinds:

```go
var (
	knightSteps = [][2]int{{1, 2}, {2, 1}, {2, -1}, {1, -2}, {-1, -2}, {-2, -1}, {-2, 1}, {-1, 2}}
	kingSteps   = [][2]int{{1, 0}, {1, 1}, {0, 1}, {-1, 1}, {-1, 0}, {-1, -1}, {0, -1}, {1, -1}}
	rookDirs    = [][2]int{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}
	bishopDirs  = [][2]int{{1, 1}, {1, -1}, {-1, 1}, {-1, -1}}
	queenDirs   = append(append([][2]int{}, rookDirs...), bishopDirs...)
	promoKinds  = []Kind{Queen, Rook, Bishop, Knight}
)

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
```

```go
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
```

```go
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
```

`castleRules` holds the table of Case 4, and `castleMask` removes rights. A move from or to a corner or a king square clears the rights of that square. So one line in `apply` handles a king move, a rook move and a rook capture:

```go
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
```

`apply` is copy-make. `p` arrives by value, so every write below changes the copy:

```go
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
		p.EP = NoSquare // keep EP only when it changes the legal moves, so repetitions compare correctly
	}
	return p
}
```

`epLegal` tries each en passant capture onto `EP`, at most two, with `apply` and the king test. An en passant capture is not a double push, so this inner `apply` sets no `EP` and does not call `epLegal` again.

The filter and the attack test complete the generator:

```go
// Case 5: keep the pseudo-legal moves after which the mover's king is not attacked.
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
```

`hits` checks one piece on each step square. `rayHits` walks each ray and reports whether the first piece is one of two pieces. `Dead` counts material: any pawn, rook or queen means mate is still possible. Otherwise the position is dead with no knight and all bishops on one square colour, or with one knight and no bishop.

### Perft counts

A move generator can look right on ten test positions and still be wrong on the eleventh. Perft counts every leaf of the legal-move tree to a fixed depth. Its published values for a few hard positions catch almost every generator bug:

```go
func perft(r Rules, p Position, depth int) int {
	moves := r.LegalMoves(p)
	if depth == 1 {
		return len(moves)
	}
	n := 0
	for _, m := range moves {
		n += perft(r, r.Apply(p, m), depth-1)
	}
	return n
}
```

| Position | What it tests | Depth | Count |
|---|---|---:|---:|
| Start | the moves from the start position | 4 | 197,281 |
| Kiwipete | castling through attacked squares, en passant, promotions | 4 | 4,085,603 |
| Position 3 | the en passant capture that opens a rank to the king | 5 | 674,624 |
| Position 4 | promotions, castling rights after captures, checks | 3 | 9,467 |
| Position 5 | a promotion with check | 3 | 62,379 |
| Position 6 | a quiet middlegame | 3 | 89,890 |

The lab checks each depth from 1, not only the last. All counts match the published values. Kiwipete depth 4 takes under one second on an M1 Pro. `LegalMoves` takes about 4 µs for the 48 moves of Kiwipete.

## 17. Notification Flow

```mermaid
sequenceDiagram
    participant A as Alice (client)
    participant G as Game
    participant C as GameClock
    participant R as Standard
    participant T as TimeSource
    participant L as Listener (hub)
    A->>G: Submit("alice", ply 4, "g1f3")
    Note over G: lock, now = Now()
    G->>C: Flag(now)
    C-->>G: false (time left)
    Note over G: ply 4 matches, Alice is to move, g1f3 is legal
    G->>R: Apply(pos, m)
    G->>R: LegalMoves(next)
    G->>C: Press(now)
    Note over G: checkEnd: the game goes on
    G->>T: AfterFunc(deadline − now, onTimer(5))
    Note over G: version + 1, build Snapshot, unlock
    G->>L: OnUpdate(Snapshot, version 6)
    G-->>A: Snapshot, nil
    L-->>A: push to Alice, Bob and the spectators
```

`Game` calls each listener after it releases the lock, in the goroutine of the caller. A listener must not block. The hub puts the snapshot into a small buffered channel for each connection, and it closes a connection whose buffer is full. That client reconnects and reads `Snapshot` again. No snapshot is lost for a client that keeps up, and a slow one cannot hold the game.

Two changes can notify in the opposite order. Alice's move unlocks first, Bob resigns and notifies, and then Alice's goroutine sends its older snapshot. `Version` goes up with each change, so the hub drops a snapshot that is not newer than the last one it sent.

> [!NOTE]
> A read can end the game too. `Snapshot` runs through `update`, so a spectator who reads after Bob's deadline ends the game on time and notifies everyone. The read writes nothing that was not already true: the time had run out.

## 18. Concurrency Model

```text
 Alice's connection ──┐
 Bob's connection ────┼──► Submit / Resign / OfferDraw / AcceptDraw / ClaimDraw
 spectators (read) ───┘                     │
                                            ▼
                        ┌───────────────────────────────────────────┐
 flag timer goroutine ─►│ Game.mu: one mutex for each game          │
 onTimer(ply)           │  now = Now(); Flag(now) first             │
                        │  ply check, turn check, legal-move match  │
                        │  Apply, LegalMoves, Press, checkEnd, arm  │
                        │  version + 1; build Snapshot              │
                        └─────────────────────┬─────────────────────┘
                                              │ after unlock
                                              ▼
                              Listener.OnUpdate (hub: buffered channel per connection)
```

The game uses a mutex, not a goroutine that owns it. A game gets less than one action a second: moves, offers, reads and one timer. An accepted move holds the lock for about 4 µs, measured in the lab, so contention is close to zero. An actor costs a goroutine for each game, with at least 2 KB of stack. A server with one million correspondence games, most idle for days, would hold at least 2 GB of stacks for them. A mutex costs 8 bytes, and `time.AfterFunc` holds no goroutine until it fires.

No lock order can deadlock. `update` takes only `Game.mu`, and it calls listeners and nothing else after the unlock. `TimeSource.AfterFunc` and `Timer.Stop` never wait for a timer function to finish, so `armFlag` can call them under the lock.

**Ownership invariant:** The state of a game is written only while its `Game.mu` is held. Every `Position` in `history` and every `Snapshot` is a value that no code changes after it is made, so readers need no lock.

## 19. Key Design Decisions and Rejected Alternatives

### Movement is data, not piece subclasses

**Chosen:** `Piece` is one byte, and `Standard` reads offset tables with one step function and one slide function.

**Rejected: a `Piece` interface with `CanMove(from, to)` for each kind.** A piece cannot see pins, check, castling rights or the en passant square. Either each method receives the whole position, or the rules are wrong. Bishop, rook and queen would also repeat the same ray walk.

**Rejected: `Board [8][8]*Piece` with pointers.** An assignment copies only the pointers, so copy-make changes the original pieces. The board is also not comparable with `==`.

### A move is legal when the king is safe after it

**Chosen:** apply each pseudo-legal move to a copy, then test the mover's king with `attacked`.

**Rejected: pin masks and check-evasion generators.** They are faster and engines use them. But they need a special case for the en passant capture that opens a rank, and each special case is a source of bugs. A server does not need the speed: 4 µs a move.

**Rejected: generate every enemy reply to find check.** It is correct but builds about 40 moves for each candidate.

### The position is an immutable value

**Chosen:** `Position` holds arrays and integers. `Apply` returns a new value, and `Game` keeps one value for each ply.

**Rejected: one mutable board with make and unmake.** Unmake must restore the castling rights, the en passant square, the halfmove clock and the captured piece. The move holds none of them.

**Rejected: Command objects with `Undo()`.** Each command must save the same four facts. A stored value already holds them.

### The clock is checked on each action; the timer only wakes the game

**Chosen:** `update` calls `Flag(now)` before every action. The flag timer calls `update` and changes nothing else.

**Rejected: trust the timer to end the game.** A late timer lets a move apply after its deadline. A stale timer can end a game after the move that saved it.

**Rejected: a ticker that subtracts one second each second.** It has a one-second resolution, it drifts under load, and it costs a goroutine for each game.

### One lock for each game, and a ply number on each move

**Chosen:** `Game.mu` guards all state. `Submit` takes the ply the client has seen, so a retry or a stale move is visible.

**Rejected: an actor goroutine for each game.** It costs at least 2 KB of stack for each idle game. The event order it gives, a mutex also gives.

**Rejected: no ply number.** A retry of `e2e4` after Bob's reply looks like a new move by Alice. A premove sent for an old position can apply to a new one.

### Repetition is counted from the history

**Chosen:** scan the last `HalfMove` positions of `history`, two at a time, with `Repeats`.

**Rejected: a map from position to count.** It must be kept in step with every change to the history, for example a takeback.

**Rejected: Zobrist hashes.** They have collisions and need tables of random numbers. Engines need them for a transposition table. A game reads at most 75 positions, and `==` on the board is exact.

## 20. Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| A player moves a pinned knight | The filter applies the move on a copy, finds the bishop attack on the king, and drops the move. |
| exd6 en passant opens a rank between a rook and the king | In the copy, both pawns are gone and the rook attacks the king, so the filter drops the move. Perft position 3 tests this. |
| En passant one move late | `apply` resets `EP` after every move that is not a double push. |
| Castling while in check | The king's start square is in `safe`, so `castleMoves` skips the rule. |
| Castling through an attacked f1 | f1 is in `safe` for white kingside, so the castle is not generated. |
| b1 is attacked during white queenside castling | Allowed. b1 is in `empty` but not in `safe`, because the king never stands on it. |
| The king would land on an attacked g1 | The legality filter drops it, as for any king move into check. |
| A rook is captured on h8 | `castleMask[H8]` clears Black's kingside right through the `To` square. |
| The king steps out and back | `castleMask[E1]` clears both rights for good. The board repeats, but `Repeats` sees the lost rights. |
| Promotion text without a letter, `e7e8` | No legal move on the last rank has `Promo == NoKind`, so `Submit` returns `ErrIllegalMove`. |
| Promotion to a knight that gives check | `pawnMoves` makes four moves for each promotion square. |
| A client tries to mark a move as castling | Move text has no flags. `Submit` takes the flags of the matched legal move. |
| The move that mates also reaches 150 halfmoves | `checkEnd` tests checkmate first. The mover wins. |
| A player has no legal move and is not in check | A draw by `Stalemate`. That player does not lose. |
| The same board occurs three times with different castling rights | `Repeats` compares `Castle`, so these are not repetitions. |
| The same board occurs, but en passant was legal only the first time | `EP` is set only when a legal capture exists, so `Repeats` sees the difference. |
| A player claims a draw after two occurrences | `ClaimDraw` returns `ErrNoClaim`. Nothing changes. |
| A position occurs for the fifth time | `checkEnd` ends the game as a draw without a claim. |
| A capture leaves king and bishop against king | `Dead` is true, and `checkEnd` ends the game as a draw. |
| A move arrives after the deadline, before the timer runs | `update` calls `Flag` first, ends the game on time, and `Submit` returns `ErrNotActive`. |
| The flag timer fires after a move | Its ply does not match, and `Flag` finds time left. Nothing changes. |
| Time runs out and the other side has only its king | `endOnTime` gives a draw by `TimeoutVsInsufficientMaterial`. |
| The phone sends the same move two times | The second call names a played ply with the same move. No change, no error, no notification. |
| Two clients race for one ply with different moves | The lock orders them. The first legal move applies; the other gets `ErrStalePly`. Tested with 100 goroutines under `-race`. |
| The player who is not to move sends a move | `ErrNotYourTurn`. Nothing changes. |
| A draw offer, then a move by the other side | The move clears the offer. A later `AcceptDraw` returns `ErrNoOffer`. |
| Both players offer a draw | The second offer accepts the first. |
| Any action after the game is over | `ErrNotActive`. `Over` is final. |
| Two notifications arrive in the wrong order | Each `Snapshot` has a `Version`. The hub drops one that is not newer than the last one it sent. |
| A game starts from a position that is already checkmate | `Start` calls `checkEnd`, so the game is `Over` at once. |
| A listener blocks | Only the caller's goroutine waits, after the unlock. The hub uses buffered channels and closes a full connection. |

## 21. Extension Points

| Extension | What changes |
|---|---|
| Chess960 | A new `Chess960` type implements `Rules`, with its own start positions and castling generator. `Game` does not change. |
| SAN for display | A function over `Rules.LegalMoves` adds a file or a rank when two pieces of one kind can reach the same square. `Move` does not change. |
| Takeback with consent | `Game` gets a takeback offer like `drawOffer`. The effect removes the last entries of `history` and `moves`. The flag timer then needs a generation counter, because a ply can repeat. |
| Lag credit | `GameClock.Press` takes a capped network delay and subtracts it from the time used. |
| Delay instead of increment | `GameClock.Press` adds back the smaller of the delay and the time used. `Game` does not change. |
| Save and resume | Store the start FEN and the UCI moves. Replay them through `Rules.Apply` to rebuild `history`. |
| PGN export | Read `Game.moves` and the result. |
| A computer opponent | A bot is a client that calls `Submit`. `Game` does not change. |
| A fast engine generator | A new `Rules` implementation with bitboards. The perft tests check it without change. |
| A puzzle checker that needs only moves | Split a `MoveGen` interface with `LegalMoves` and `Apply` out of `Rules`. |
| Many spectators | The `Listener` hub forwards to a fan-out service. That is HLD. |

## 22. Staff-Level Summary

```text
INPUT     move text, buttons ──► Submit / Resign / OfferDraw / AcceptDraw / ClaimDraw
          flag timer ─────────► onTimer(ply)                     Adapter: TimeSource
                                       │
GAME      Game                         Aggregate: one mutex
          clock check first            GameClock.Flag(now), then the action
          turn, ply, offers, claims    history of Position values (Value Object)
                                       │ LegalMoves, Apply, InCheck, Dead
RULES     Standard                     Strategy: Rules
          offset tables                Table-driven step and slide functions
          copy-make filter             attacked: outward from the king square
                                       │
OUTPUT    Snapshot (Value Object) ──► Listener after unlock (Observer) ──► players, spectators
```

### Invariants

1. **Legal moves only.** `Game` applies a move only if it is in `Rules.LegalMoves` for the current position. Client text gives squares and a promotion kind, never flags.
2. **King safety.** After any applied move, the mover's king is not attacked.
3. **Immutable history.** `history` holds one `Position` value for each ply, and no code changes a stored value.
4. **One move per ply.** A move applies only when its ply equals the count of moves played. A retry of a played move changes nothing.
5. **Time first.** Every action checks the clock before it changes anything, so no move applies after its deadline.
6. **Over is final.** After `Over`, every action returns an error and changes nothing.
7. **Notify after unlock.** Listeners run outside the game lock and receive snapshots with a higher `Version` each time.

### Sources

- [FIDE Laws of Chess](https://handbook.fide.com/chapter/E012023): castling, en passant, promotion, the draw rules (articles 5 and 9) and the timeout rule (article 6.9).
- [Perft Results](https://www.chessprogramming.org/Perft_Results): the positions and counts in section 16.
- [Forsyth–Edwards Notation](https://www.chessprogramming.org/Forsyth-Edwards_Notation): the six fields of `Position`.
