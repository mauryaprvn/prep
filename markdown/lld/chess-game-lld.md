# Chess Game LLD

## 1. Interview Positioning

- Pins: a bishop pins Alice's knight to her king. Which code rejects the knight move?
- State: which facts besides the board does a rule need?
- Castling: the king is not in check, but f1 is attacked. Can White castle kingside?
- Draws: the same board occurs three times. Is that always a repetition?
- Clock: Bob's move arrives 3 µs after his deadline, before the flag timer runs. Who wins?
- Retry: Alice's phone sends `e2e4` two times. How many moves apply?
- Proof: how do you show that the move generator is right?

**Staff signal:** The candidate states each guarantee with its assumptions, and shows the input on which the obvious design fails.

## 2. What Are We Designing?

> Design a chess game for two players who play online. The players take turns. Each turn is one move of a piece between squares of the board. The game enforces the rules of chess, such as castling, en passant and promotion, and it detects check, checkmate, stalemate and a draw. A game clock limits the time of each player. A player can resign or make a draw offer. Spectators watch the game live through a listener.

The design is the server side of one game. It accepts moves, enforces the rules, detects the end of the game, runs the clock, and sends each change to players and spectators. An engine, matchmaking and ratings are out of scope. The examples use one game: Alice plays White, Bob plays Black, and each has 3 minutes plus 2 seconds for each move.

![The components of the chess game](assets/chess-game-lld/00-components.svg)

FEN, the standard text form of a position, writes the six fields that the rules need in one line:

![Position after 1. e4 a6 2. e5 d5](assets/chess-game-lld/01-position-fields.svg)

| Action | What it does | Writes? |
|---|---|---|
| `Start` | Begin play and start the clock of the side to move. | Yes |
| `Submit` | Check one move for a given ply, apply it, press the clock, and detect the end of the game. | Yes |
| `Resign` | End the game. The other side wins. | Yes |
| `OfferDraw` / `AcceptDraw` | Open a draw offer. End the game in a draw when the other side accepts. | Yes |
| `ClaimDraw` | End the game in a draw by threefold repetition or by the 50-move rule. | Yes |
| `Abort` | Cancel a game before it starts. Nobody wins. | Yes |
| `Snapshot` | Return an immutable copy of the game: position, clocks and status. | No |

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
| Is this a server for remote players, or one local board? | A server needs a lock for each game, a ply number on each move, and notifications. Layer 7. |
| Which draw rules apply? | FIDE. Repetition and the 50-move rule need the position history; a dead position needs a material test. Layer 4. |
| Is threefold repetition automatic or a claim? | A claim at three occurrences, automatic at five. 50 moves is a claim; 75 moves is automatic. Layer 4. |
| Is there a clock? Increment or delay? | A Fischer increment. This adds `GameClock`, a flag timer and a timeout result. Layers 5 and 6. |
| What happens when time runs out and the opponent has only a king? | A draw, because a lone king cannot mate. `Game` reads the position. Layer 6. |
| How does a client send a move? | As UCI text. The server matches it against its own legal moves, so the client never sets flags. |
| Can a client send the same move two times? | Yes, on a retry. A ply number on each move lets the game apply it once. Layer 7. |
| Is undo required? | Assumed out of scope (see Extension Points). |
| Variants such as Chess960? | They change the start position and castling. They sit behind `Rules`. |

**Assumptions:** standard FIDE rules apply. One server process holds each game in memory. Moves arrive as UCI text. The clock uses a Fischer increment and starts at `Start`. There are no takebacks.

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

**Try it yourself:** sketch the classes and their operations, then read on.

## 6. Layer 1: Accept Only Legal Moves

**Requirement:** a bishop on b4 pins Alice's knight on d2 to her king on e1. `Nf3` returns `ErrIllegalMove`, and the position does not change.

**First attempt: each piece class checks its own move with `CanMove(from, to)`.**

```text
White Ke1 Nd2    Black Ke8 Bb4
Knight.CanMove(d2, f3)   L-shape: yes; f3 empty: yes
board after Nf3          b4 c3 d2 e1 is a clear diagonal
result                   accepted; the king is in check
```

**Fails because:** a piece knows its own pattern only, and a pin, a check, a castling right and the en passant square depend on the whole position. That breaks Accept only legal moves.

**Invariant (safety):** after any applied move, the mover's king is not attacked.

**Smallest change:** a `Piece` is one byte, a colour and a kind, and movement is data. `Standard` reads offset tables with one step function and one slide function, and makes pseudo-legal moves:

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
			moves = stepMoves(p, from, knightSteps, moves) // Layer 1
		case King:
			moves = stepMoves(p, from, kingSteps, moves) // Layer 1
			moves = castleMoves(p, moves)                // Layer 3
		case Bishop:
			moves = slideMoves(p, from, bishopDirs, moves) // Layer 1
		case Rook:
			moves = slideMoves(p, from, rookDirs, moves) // Layer 1
		case Queen:
			moves = slideMoves(p, from, queenDirs, moves) // Layer 1
		case Pawn:
			moves = pawnMoves(p, from, moves) // Layer 3
		}
	}
	return moves
}
```

```go
// Layer 1: a knight or a king moves one fixed offset. It may land on an empty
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

// Layer 1: a bishop, rook or queen walks each ray until the edge or the first piece.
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

![Legal move filter: copy, apply, test the king](assets/chess-game-lld/02-legal-filter.svg)

Then one filter: apply each pseudo-legal move to a copy, and keep it when the mover's king is not attacked.

![attacked(e4, Black): probes outward from the square](assets/chess-game-lld/03-attack-rays.svg)

The attack test starts at the king square and looks outward, so it reads at most 18 squares and 8 rays, not about 40 enemy moves. In the figure, the up-left ray from e4 reaches the bishop on b7, so e4 is attacked:

```go
// Layer 1: keep the pseudo-legal moves after which the mover's king is not attacked.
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

Checkmate and stalemate both mean "no legal move", and `InCheck` separates them. A pin rule from the king fails on one input: exd6 en passant removes two pawns from rank 5, so a rook on h5 attacks a king on a5. The filter needs no special case for it.

> [!IMPORTANT]
> **P1. Test a move by the state after it, not by a rule for each hazard.** Holds when one test on the result, here the king attack, covers every hazard, and the move can be applied cheaply.

## 7. Layer 2: The Position as an Immutable Value

**Requirement:** the filter tries about 40 candidates in each position. After the filter, the position is exactly as it was, castling rights included.

**First attempt: one mutable board with make and unmake.**

```text
start     Ke1 Rh1; rights K
make      Rh1-h2: castleMask[h1] clears K
unmake    Rh2-h1: the move holds no old rights
after     rights none: e1-g1 is never generated again
```

**Fails because:** a move does not hold the old castling rights, the old en passant square, the old halfmove clock or the captured piece. That breaks Accept only legal moves, because a legal castle is lost.

**Invariant (safety):** `Apply` never changes its input, and `history` holds one `Position` value for each ply that no code changes later.

**Smallest change:** `Position` holds the six FEN fields as arrays and integers, with no pointers, so an assignment copies all 88 bytes. `apply` takes `p` by value, so every write changes the copy:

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

Two positions compare with `==` on their fields, so the repetition rules need no hash. A whole `Submit` with all its copies takes about 4 µs, measured in the lab; engines use make and unmake for speed that a game server does not need.

> [!IMPORTANT]
> **P2. Make the state a value that each change copies.** Holds when the state is small, the change rate is low, and callers need the old and the new state together.

## 8. Layer 3: Castling, En Passant and Promotion

**Requirement:** White castles only with the right, empty squares, and no attack on e1 or f1. En passant is legal on the next move only. `e7e8n` makes a knight, and `e7e8` is rejected.

**First attempt: castle when the right holds and the squares between king and rook are empty.**

```text
White Ke1 Rh1, right K    Black Bc4 attacks f1
empty f1 g1: yes          right K: yes
e1-g1 generated           the king crosses f1, an attacked square
filter on g1              g1 is safe: the castle is accepted
```

**Fails because:** the filter tests only the square where the king lands, and the rules also forbid castling out of check and through an attacked square. That breaks Special moves.

**Invariant (safety):** a castle is generated only with the right, empty squares between king and rook, and no attack on the king's start square or on the square it crosses.

**Smallest change:** a table with one row for each castle, and `castleMask`. A move from or to a corner or a king square clears the rights of that square, so one line in `apply` handles a king move, a rook move and a rook capture:

![Castling: squares that must be empty and squares that must be safe](assets/chess-game-lld/07-castling-squares.svg)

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

// Layer 3: castling needs the right, empty squares between king and rook, and no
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

`pawnMoves` holds the five pawn rules. A push to the last rank makes four moves, one for each promotion kind, so a promotion with no letter matches no legal move. The en passant capture reads `p.EP`, which `apply` resets after every move that is not a double push:

```go
// Layer 3: a pawn pushes one square, two from its start rank, captures diagonally,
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

### Your turn

White queenside: d1, c1 and b1 are empty, and a black bishop attacks b1. Can White castle?

<details><summary>Answer</summary>Yes. b1 is in empty, not in safe, because the king never stands on b1. Only e1 and d1 must be safe, and the filter checks c1.</details>

### Perft counts

A move generator can look right on ten positions and fail on the eleventh. Perft counts every leaf of the legal-move tree to a fixed depth, and published values for a few hard positions catch almost every generator bug:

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

The lab checks each depth from 1. All counts match the published values. Kiwipete depth 4 takes under one second on an M1 Pro.

> [!IMPORTANT]
> **P3. Prove a generator by counts over a tree, not by examples.** Holds when published counts exist for hard inputs, and a bug changes a count.

## 9. Layer 4: The End of the Game

**Requirement:** the knights go out and back two times, and the start position occurs a third time: `ClaimDraw` works. The kings step out and back instead: the claim needs three later occurrences.

**First attempt: a repetition compares the boards.**

```text
ply 0    start; rights KQkq
ply 4    Ke1-e2 Ke8-e7 Ke2-e1 Ke7-e8: same board; rights none
ply 8    same board again; rights none
count    3 equal boards: claim accepted
```

**Fails because:** the start position had castling rights and the later ones do not, so their legal moves differ. That breaks Draw by claim.

**Invariant (safety):** a repetition needs the same board, side to move, castling rights and en passant square; `EP` is set only when a legal en passant capture exists.

**Smallest change:** `Repeats` compares the four fields, and `repetitions` scans the history. A pawn move or a capture cannot be undone, so only the last `HalfMove` positions can match; the scan steps by two, because the side to move must match:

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

`checkEnd` holds the five rules that end the game without a claim, and `g.legal` is computed once for each move, for `Submit` and for `checkEnd`:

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

`ClaimDraw` accepts three occurrences or a halfmove clock of 100. `Dead` counts material: any pawn, rook or queen means mate is still possible; otherwise the position is dead with no knight and all bishops on one square colour, or with one knight and no bishop.

> [!CAUTION]
> FEN tools differ on `EP`: some write the square after every double push. If `Position` copied that, two positions with the same legal moves would differ in `EP`, and a real repetition would not count.

### Your turn

Alice's move mates Bob, and the same move brings the halfmove clock to 150. What is the result?

<details><summary>Answer</summary>Alice wins by Checkmate. checkEnd tests checkmate first, so it wins over the 75-move rule.</details>

> [!IMPORTANT]
> **P4. Compare states by every field that changes the future, and by nothing else.** Holds when two states with equal futures must count as one, as in the repetition rules.

## 10. Layer 5: The Game Clock

**Requirement:** Alice takes 10 s for her first move in a 3 + 2 game. She has 2:52, and Bob's time runs.

**First attempt: a ticker that subtracts one second each second.**

```text
0:00.0   White runs; ticker at 1 s steps
0:09.6   Alice moves: the ticker charged 9 s
         Alice used 9.6 s; 0.6 s lost
load     a late tick charges 0 s; a goroutine for each game
```

**Fails because:** the resolution is one second, the count drifts under load, and each game holds a goroutine. That breaks Clock with increment.

**Invariant (safety):** the time left of the side to move is `left[side] - (now - turnStart)`, and each action reads `now` once.

**Smallest change:** a lazy clock. `GameClock` stores the time left at the start of the current turn and the instant the turn started. It reads no time itself: `Game` reads the time once under the lock and passes the same `now` to `Flag`, `Press` and the snapshot, so a move that passes `Flag` cannot fail in `Press` a microsecond later:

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

```text
t      event                  left W   left B   deadline
0:00   Start(White)           3:00     3:00     3:00
0:10   Press: used 0:10, +2   2:52     3:00     3:10
0:30   Press: used 0:20, +2   2:52     2:42     3:22
```

A client counts down from `Snapshot.Deadline` with its own clock. The server value decides.

> [!IMPORTANT]
> **P5. Store when a countdown started, and compute what is left on read.** Holds when a reader can tolerate a computation on each read, and the time source is a port.

## 11. Layer 6: Time Before Every Action

**Requirement:** Bob does not move in time: Alice wins by `Timeout`. Bob's move that arrives after his deadline, before the timer runs, loses. A timer that fires after Bob's move changes nothing.

**First attempt: the flag timer ends the game when it fires.**

```text
3:10.000000  Bob's deadline; the runtime runs the timer late
3:10.000003  Bob's move takes the lock; no flag yet: applied
3:10.000010  timer: the game is not over; the move saved Bob
```

**Fails because:** a late timer lets a move apply after its deadline, and a stale timer can end a game after the move that saved it. That breaks Timeout.

**Invariant (safety):** every action checks the clock before it changes anything, so no move applies after its deadline.

**Smallest change:** every public method runs through `update`, which reads the time and calls `Flag` first. The flag timer only wakes the game: `onTimer` calls `update` with its ply, and a timer from an older ply finds a different ply:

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

![A move and the flag timer race for the lock](assets/chess-game-lld/06-flag-race.svg)

In the first case of the figure, Bob's move takes the lock 2 µs before the deadline and applies; the ply-1 timer then finds ply 2 and time left for Alice. In the second case, Bob's move takes the lock 3 µs after the deadline, `Flag` ends the game first, and `Submit` returns `ErrNotActive`. If Alice had only her king, `endOnTime` would give a draw by `TimeoutVsInsufficientMaterial`.

> [!WARNING]
> `timer.Stop()` returns false when the function has already started, so a stale timer can run after a move. The ply check is safe because plies only go up while a clock runs; takebacks would need a timer generation counter.

> [!IMPORTANT]
> **P6. Check a deadline at the start of every action, and let a timer only wake the owner.** Holds when actions and the timer share one lock, and a late or stale timer is possible.

## 12. Layer 7: One Move for Each Ply

**Requirement:** Alice's phone sends `e2e4` two times, because the first response is lost. The move applies once, and the retry gets no error.

**First attempt: `Submit(player, uci)` with no ply number.**

```text
ply 0   Alice e2e4: applied; the response is lost
ply 1   Bob e7e5: applied
retry   Alice e2e4: no pawn on e2: ErrIllegalMove
app     shows "illegal move" for a move that was played
```

**Fails because:** the server cannot tell a retry from a new move, which breaks Safe retry. A premove sent for an old position can also apply to a new one.

**Invariant (safety):** a move applies only when its ply equals the count of moves played; a retry of a played move changes nothing and returns no error.

**Smallest change:** each `Submit` carries the ply that the client has seen. A ply that is already played is a retry of the same move or a stale request; the lock orders two clients that race for one ply:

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

The client never sends flags. If it could set the castling or en passant flag, `Apply` would move a rook or remove a pawn against the rules, so `Submit` takes every flag from its own legal move.

### Your turn

Alice's phone and laptop both send a move for ply 4: `d1h5` and `f1c4`. What does each get?

<details><summary>Answer</summary>The lock orders them. The first legal move applies. The second names ply 4, which is now played with a different move, so it gets ErrStalePly.</details>

> [!IMPORTANT]
> **P7. Tag each command with the version the client saw.** Holds when clients retry and race, and the server keeps the history to compare a retry with what it applied.

## 13. How We Derive the Entities

**Nouns:** game, player, turn, move, piece, square, board, rules, castling, en passant, promotion, check, checkmate, stalemate, draw, game clock, draw offer, listener; from the requirements: position, standard, time source, real time, timer, time control, snapshot.

| Noun | Becomes | Reason |
|---|---|---|
| Game | Entity → `Game` | It has an ID and a lifecycle: `Waiting`, `Active`, `Over`. It owns the lock for every change. |
| Position | Value Object → `Position` | From "the game enforces the rules": a rule needs the board, the side to move, the castling rights and the en passant square together. `Game` keeps the history of positions for the repetition draw. |
| Move | Value Object → `Move` | From, to, promotion kind and flags. Two moves with the same fields are the same move. |
| Rules | Interface → `Rules` | A strategy that generates and applies moves. `Standard` implements it, and a variant replaces it. |
| Standard | Implementation → `Standard` | Implements `Rules` for FIDE chess with offset tables. It has no state. |
| Piece | Value Object → `Piece` | A colour and a kind in one byte. Two white knights are equal. Its movement is a row in a table, not a subclass. |
| Square | Value Object → `Square` | An index from 0 to 63. |
| Board | Attribute → `Position.Board` | 64 bytes inside the position. No board rule works without the side to move, the castling rights and the en passant square. |
| Turn | Attribute → `Position.Side` | The side to move. The same board with the other side to move is a different position. |
| Game clock | Entity → `GameClock` | It has its own lifecycle, from `ClockReady` to `ClockFlagged` or `ClockStopped`. `Game` creates and owns it. |
| Time control | Value Object → `TimeControl` | The base time and the increment, for example 3 minutes + 2 seconds. `NewGameClock` reads it. |
| Time source | Interface → `TimeSource` | From "the clock flags a side at zero": a port that gives the current time and starts the flag timer. Tests replace it with a fake. |
| Real time | Implementation → `RealTime` | Implements `TimeSource` with `time.Now` and `time.AfterFunc`. |
| Timer | Interface → `Timer` | A port that stops an old flag timer. `TimeSource` returns it, and `*time.Timer` implements it. |
| Listener | Interface → `Listener` | From "spectators watch the game live": a port that receives a `Snapshot` after each change. Players and spectators use the same interface. |
| Snapshot | Value Object → `Snapshot` | From "live updates": an immutable copy of the game for clients, with a higher `Version` after each change. |
| Player | Attribute → `Game.players` | An ID in a seat. A human and a bot both call `Submit`, so no `Player` class is needed. |
| Castling | Attribute → `Move.Flags` | A king move with the `Castle` flag. `Apply` also moves the rook. The permission is `Position.Castle`. |
| En passant | Attribute → `Move.Flags` | A pawn capture with the `EnPassant` flag. Its target square is `Position.EP`. |
| Promotion | Attribute → `Move.Promo` | The kind the pawn becomes. |
| Check | Derived → `Rules.InCheck` | Computed from the position when needed. Never stored. |
| Checkmate | Attribute → `Game.reason` | `checkEnd` sets the reason `Checkmate` when the side to move has no legal move and is in check. |
| Stalemate | Attribute → `Game.reason` | The reason `Stalemate`: no legal move and no check. |
| Draw | Attribute → `Game.result` | The result `Draw`. The reason says which rule caused it. |
| Draw offer | Attribute → `Game.drawOffer` | The side with an open offer, or `NoColor`. A move by the other side clears it. |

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
RealTime     implement TimeSource with time.Now and time.AfterFunc
Timer        stop a flag timer that is no longer needed
Listener     receive a Snapshot after each change
Snapshot     give clients an immutable copy of the game
```

## 14. Core Types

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

## 15. Entity and Communication Diagram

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

## 16. Design Patterns Used

| Pattern | Where | Why it fits |
|---|---|---|
| Strategy | `Rules`: `Standard` | A variant changes the start position, castling or the end rules. `Game` keeps the turn order, the clock and the claims. |
| Value Object | `Position`, `Move`, `Snapshot` | A move makes a new `Position` (Layer 2). |
| Aggregate | `Game` | One move changes the history, the clock, the draw offer and maybe the status, under one lock. |
| Observer | `Listener` | Players and spectators get each `Snapshot` after the lock is released. |
| Adapter | `TimeSource`, `Timer` | Production wraps `time.Now` and `time.AfterFunc`. Tests use a fake that moves only on `Advance`. |

### SOLID in This Design

**Single Responsibility:** `Standard` changes when the movement rules change. `Game` changes when the rules for turns, claims, offers or time change. `GameClock` changes when the time rule changes. A `Listener` changes with the transport.

**Open/Closed:** Chess960 is a new `Chess960` type that implements `Rules`, with its own `Start` and castling generator. It reuses `stepMoves`, `slideMoves`, `pawnMoves` and `attacked`. `Game` does not change.

**Liskov Substitution:** every `Rules` returns only moves after which the mover's king is not attacked, and its `Apply` does not change its input. Every `TimeSource` runs a timer function no earlier than the duration it got; if it runs early, `onTimer` finds time left and arms the timer again.

**Interface Segregation:** `Game` calls all five methods of `Rules`. A puzzle checker needs only `LegalMoves` and `Apply`; when it arrives, split a `MoveGen` interface out of `Rules`.

**Dependency Inversion:** `NewGame` receives `Rules`, `TimeSource` and the start `Position`, and `Subscribe` receives each `Listener`. `Game` creates only the `GameClock` that it owns.

## 17. External Inputs

| Client input | Source | Game call |
|---|---|---|
| Move text such as `e7e8q`, with the ply the client has seen | Player connection | `Submit(player, ply, uci)` |
| Resign button | Player connection | `Resign(player)` |
| Draw offer, or accept | Player connection | `OfferDraw(player)`, `AcceptDraw(player)` |
| Draw claim | Player connection | `ClaimDraw(player)` |
| Flag timer of a ply fires | `TimeSource` | `onTimer(ply)` |
| Match found | Matchmaker | `NewGame(id, players, rules, start, tc, ts)`, then `Start` |

The connection adapter turns each message into one method call. `ParseUCI` reads the move text into a from square, a to square and a promotion kind, and returns `ErrBadMoveText` for any other text. `ParseFEN` and `Position.FEN` read and write positions for tests and snapshots. Tests call the `Game` methods directly, and `fakeTime` moves the time only when a test calls `Advance`.

## 18. State Machine: Game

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

`Flag` is not a client message: `update` raises it before every action (Layer 6). `Resign`, `OfferDraw`, `AcceptDraw` and `Abort` find the seat, check the status, then call `end` or set `drawOffer`. `OfferDraw` while the other side's offer is open counts as an accept.

## 19. Sub-Component Lifecycle: Clock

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

The code is in Layer 5. `Snapshot.Left` holds the time of both sides at the moment of the snapshot, and `Snapshot.Deadline` is zero when no clock runs.

| Value | Too low | Too high |
|---|---|---|
| `TimeControl.Base` | Games end on time before the position is decided. | Games take long, and servers hold more live games. |
| `TimeControl.Increment` | A player with a won endgame loses on time. | A player can stall without risk. |

## 20. Notification Flow

![Alice submits ply 4](assets/chess-game-lld/08-submit-move.svg)

`Game` calls each listener after it releases the lock, in the goroutine of the caller (step 8). A listener must not block. The hub puts the snapshot into a small buffered channel for each connection (step 10), and it closes a connection whose buffer is full. That client reconnects and reads `Snapshot` again. No snapshot is lost for a client that keeps up, and a slow one cannot hold the game.

Two changes can notify in the opposite order. Alice's move unlocks first, Bob resigns and notifies, and then Alice's goroutine sends its older snapshot. `Version` goes up with each change, so the hub drops a snapshot that is not newer than the last one it sent.

> [!NOTE]
> `Snapshot` runs through `update`, so a spectator who reads after Bob's deadline ends the game on time and notifies everyone. The time had already run out.

## 21. Concurrency Model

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

The game uses a mutex, not a goroutine that owns it. A game gets less than one action a second, and an accepted move holds the lock for about 4 µs. An actor costs at least 2 KB of stack for each game, so one million idle correspondence games would hold 2 GB; a mutex costs 8 bytes, and `time.AfterFunc` holds no goroutine until it fires. `update` takes only `Game.mu`, and `AfterFunc` and `Stop` never wait for a timer function, so no lock order can deadlock.

**Ownership invariant:** The state of a game is written only while its `Game.mu` is held. Every `Position` in `history` and every `Snapshot` is a value that no code changes after it is made, so readers need no lock.

## 22. Key Design Decisions and Rejected Alternatives

### Movement is data, not piece subclasses

**Chosen:** `Piece` is one byte, and `Standard` reads offset tables. **Rejected: a `Piece` interface with `CanMove`.** Layer 1.

**Rejected: `Board [8][8]*Piece` with pointers.** An assignment copies only the pointers, so copy-make changes the original pieces. The board is also not comparable with `==`.

### A move is legal when the king is safe after it

**Chosen:** the copy-make filter. **Rejected: pin masks and check-evasion generators.** Engines use them for speed, but they need a special case for the en passant capture that opens a rank. Layer 1.

**Rejected: generate every enemy reply to find check.** Correct, but it builds about 40 moves for each candidate.

### The position is an immutable value

**Chosen:** `Position` values in `history`. **Rejected: make and unmake, or Command objects with `Undo()`.** Each must save the same four facts that a stored value already holds. Layer 2.

### The clock is checked on each action

**Chosen:** `Flag(now)` in `update`. **Rejected: a timer that ends the game, or a ticker.** Layers 5 and 6.

### One lock for each game, and a ply number on each move

**Chosen:** `Game.mu` and the ply. **Rejected: an actor goroutine for each game.** It costs at least 2 KB of stack for each idle game, for the same event order. Layer 7.

### Repetition is counted from the history

**Chosen:** scan the last `HalfMove` positions with `Repeats`.

**Rejected: a map from position to count.** It must be kept in step with every change to the history, for example a takeback.

**Rejected: Zobrist hashes.** They have collisions and need tables of random numbers. A game reads at most 75 positions, and `==` on the board is exact.

## 23. Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| A player moves a pinned knight | The filter applies the move on a copy, finds the bishop attack on the king, and drops the move. |
| exd6 en passant opens a rank between a rook and the king | In the copy, both pawns are gone and the rook attacks the king, so the filter drops the move. Perft position 3 tests this. |
| En passant one move late | `apply` resets `EP` after every move that is not a double push. |
| Castling while in check | The king's start square is in `safe`, so `castleMoves` skips the rule. |
| Castling through an attacked f1 | f1 is in `safe` for white kingside, so the castle is not generated. |
| b1 is attacked, and White castles queenside | Allowed. b1 is in `empty` but not in `safe`, because the king never stands on it. |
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

## 24. Extension Points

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

## 25. Staff-Level Summary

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

1. **Legal moves only.** `Game` applies a move only if it is in `Rules.LegalMoves` for the current position. Client text gives squares and a promotion kind, never flags. Safety.
2. **King safety.** After any applied move, the mover's king is not attacked. Safety.
3. **Immutable history.** `history` holds one `Position` value for each ply, and no code changes a stored value. Safety.
4. **Equal positions.** A repetition needs the same board, side, castling rights and en passant square. Safety.
5. **One move for each ply.** A move applies only when its ply equals the count of moves played. A retry of a played move changes nothing. Safety.
6. **Time first.** Every action checks the clock before it changes anything, so no move applies after its deadline. Safety.
7. **Over is final.** After `Over`, every action returns an error and changes nothing. Safety.
8. **A flag ends the game.** A side that runs out of time loses, or draws against a lone king. Liveness, while the flag timer runs.

### Sources

- [FIDE Laws of Chess](https://handbook.fide.com/chapter/E012023): castling, en passant, promotion, the draw rules (articles 5 and 9) and the timeout rule (article 6.9).
- [Perft Results](https://www.chessprogramming.org/Perft_Results): the positions and counts in Layer 3.
- [Forsyth–Edwards Notation](https://www.chessprogramming.org/Forsyth-Edwards_Notation): the six fields of `Position`.

## 26. Practice

### Change One Requirement

For each change, name the first decision and the smallest change. Then open the answers.

1. Players may take back a move with the other player's consent.
2. The clock uses a 2 s delay instead of an increment.
3. The game must support Chess960.
4. Moves are shown to spectators in SAN, such as `Nbd2`.

<details><summary>Answers</summary>1. The first decision is the flag timer: a ply can now repeat, so the timer needs a generation counter. The takeback removes the last entries of history and moves; the immutable history makes that two lines. 2. GameClock.Press adds back the smaller of the delay and the time used; Game does not change. 3. A new Rules type with its own Start and castling table; Game and the perft tests do not change, and Chess960 has its own published perft counts. 4. A function over Rules.LegalMoves that adds a file or a rank when two pieces of one kind reach the same square; Move does not change.</details>

### Transfer Problem

Give this to someone who has not read this page, or do it yourself in 25 minutes on a blank page.

> Design the server for an online game of Connect Four with a twist: a player may pop a disc of their own colour out of the bottom row, and all discs above it drop by one. A move that gives the opponent four in a row loses at once, even if it also makes four for the mover. Each player has 2 minutes with a 3 s increment. Phones retry moves on a bad network, and spectators watch live.

Write the operations, the owner of each piece of state, the invariants, the method signatures, and one trace of an input on which an obvious design fails.

<details><summary>Answer key: one point each</summary>1. A move is tested by the board after it: four for the opponent loses, whatever the move type. 2. The board is a value that each move copies. 3. Pop moves are generated from data, and a count over a small tree checks the generator. 4. The game end checks run in a fixed order, and the order is written down. 5. A lazy clock with the time left and the turn start. 6. Every action checks the clock first, and the timer only wakes the game. 7. Each move carries a ply. Where a rule of this note does not apply as it is: a pop changes the board in a way that a later pop can undo, so a draw by repetition needs a rule of its own, and the HalfMove shortcut in the repetition scan does not apply. A score is a diagnostic. It does not prove that the reader learned the method.</details>

### Rebuild Check

Two days after you read this page, take a blank page and 30 minutes, with no notes. Design the game again: the types, `LegalMoves`, `attacked`, `apply`, `castleMoves`, `repetitions`, `checkEnd`, `GameClock.Press`, `update` and `Submit`. Then check the result against each invariant of the Staff-Level Summary, and against your sketch from Try it yourself. Each invariant that your design breaks names the layer to read again.

### Recall Cards

<details><summary>P1. Which code rejects a pinned knight move?</summary>The filter: apply the move to a copy and test the mover's king. Counterexample: Knight.CanMove accepts Nf3 with the king in check.</details>

<details><summary>P2. Why is Position a value?</summary>Apply returns a new value, so the filter and the history need no undo. Counterexample: make and unmake loses a castling right.</details>

<details><summary>P3. How do you show that the generator is right?</summary>Perft counts against published values for hard positions. Counterexample: ten example positions pass, and the en passant pin bug stays.</details>

<details><summary>P4. The same board occurs three times. Is that a repetition?</summary>Only with the same side, castling rights and en passant square. Counterexample: kings out and back lose the rights.</details>

<details><summary>P5. How does the clock know the time left?</summary>left minus the time since the turn started, with now read once. Counterexample: a ticker loses 0.6 s on each move.</details>

<details><summary>P6. Bob's move arrives 3 µs late, before the timer runs. Who wins?</summary>Alice: update flags the clock before the move. Counterexample: a timer that alone ends the game lets the move apply.</details>

<details><summary>P7. Alice's phone sends e2e4 two times. How many moves apply?</summary>One: the retry names a played ply with the same move. Counterexample: with no ply, the retry gets ErrIllegalMove.</details>

<details><summary>Invariant: Legal moves only</summary>Submit matches the text against g.legal. Counterexample: a client that sets the castle flag moves a rook.</details>

<details><summary>Invariant: King safety</summary>The mover's king is never attacked after a move. Counterexample: a pin rule misses exd6 on an open rank.</details>

<details><summary>Invariant: Immutable history</summary>No stored Position changes. Counterexample: Board [8][8]*Piece shares pieces between copies.</details>

<details><summary>Invariant: Equal positions</summary>Four fields, not the move counters. Counterexample: EP after every double push hides a real repetition.</details>

<details><summary>Invariant: One move for each ply</summary>A stale ply gets ErrStalePly. Counterexample: two devices for one ply both try to apply.</details>

<details><summary>Invariant: Time first</summary>Flag before the action. Counterexample: a late timer lets a move apply after the deadline.</details>

<details><summary>Invariant: Over is final</summary>Every action after Over returns ErrNotActive. Counterexample: a late move after a timeout.</details>

<details><summary>Invariant: A flag ends the game</summary>The flag timer wakes update at the deadline. Counterexample: with no timer, a player who never moves never loses.</details>

## 27. Principles and Where Else They Apply

| Principle | Holds when | Other notes |
|---|---|---|
| P1. Test a move by the state after it, not by a rule for each hazard | One test on the result covers every hazard, and the move can be applied cheaply. | None yet |
| P2. Make the state a value that each change copies | The state is small, the change rate is low, and callers need the old and new state together. | [Text editor](text-editor-lld.md) |
| P3. Prove a generator by counts over a tree, not by examples | Published counts exist for hard inputs, and a bug changes a count. | None yet |
| P4. Compare states by every field that changes the future, and by nothing else | Two states with equal futures must count as one. | None yet |
| P5. Store when a countdown started, and compute what is left on read | A reader can compute on each read, and the time source is a port. | [Rate limiter](rate-limiter-lld.md) |
| P6. Check a deadline at the start of every action, and let a timer only wake the owner | Actions and the timer share one lock, and a late or stale timer is possible. | [Ride hailing](ride-hailing-lld.md) |
| P7. Tag each command with the version the client saw | Clients retry and race, and the server keeps the history to compare a retry. | [Text editor](text-editor-lld.md) |

## 28. Evidence

The lab is [labs/lld/chess](../../labs/lld/chess/). `go test -race ./...` passes all 35 tests.

| Claim | Test | Status |
|---|---|---|
| A pinned knight has no moves, and the en passant capture that opens a rank is illegal (Layer 1). | `TestPinnedKnightHasNoMoves`, `TestEnPassantThatOpensTheRankIsIllegal` | Passes |
| Fool's mate ends the game by checkmate (Layer 1). | `TestFoolsMate` | Passes |
| A position survives a FEN round trip (Layer 2). | `TestFENRoundTrip` | Passes |
| Castling needs the right, empty and safe squares, moves the rook, and a captured rook loses its right (Layer 3). | `TestCastling`, `TestCastlingMovesTheRook`, `TestCapturedRookLosesItsRight` | Passes |
| En passant only on the next move, and it removes the captured pawn (Layer 3). | `TestEnPassantOnlyOnTheNextMove`, `TestEnPassantRemovesTheCapturedPawn` | Passes |
| A promotion offers four kinds (Layer 3). | `TestPromotionOffersFourKinds` | Passes |
| Perft counts match the published values (Layer 3). | `TestPerft`, `TestPerftDeep` | Passes |
| Stalemate and dead positions end in a draw (Layer 4). | `TestStalemate`, `TestDeadPosition`, `TestDeadPositionEndsTheGame` | Passes |
| Threefold is a claim, fivefold is automatic, and a repetition needs the same castling rights (Layer 4). | `TestThreefoldIsAClaim`, `TestFivefoldIsAutomatic`, `TestRepetitionNeedsTheSameCastlingRights` | Passes |
| 50 moves is a claim, 75 is automatic, and checkmate wins over 75 (Layer 4). | `TestFiftyAndSeventyFiveMoves`, `TestCheckmateBeatsTheSeventyFiveMoveRule` | Passes |
| The clock charges the time used and adds the increment (Layer 5). | `TestGameClockArithmetic`, `TestIncrementInSnapshot` | Passes |
| The end of the game stops the clock (Layer 5). | `TestEndStopsTheClock` | Passes |
| The flag timer ends the game, a late move loses before the timer runs, and a stale timer does nothing (Layer 6). | `TestFlagTimerEndsTheGame`, `TestLateMoveLosesBeforeTheTimerRuns`, `TestStaleTimerDoesNothing` | Passes |
| A timeout against a lone king is a draw (Layer 6). | `TestTimeoutAgainstALoneKingIsADraw` | Passes |
| A real timer flags under the race detector (Layer 6). | `TestRealTimerFlagsUnderRace` | Passes |
| `Submit` checks the ply, the turn and the text; a retry applies once (Layer 7). | `TestSubmitChecks`, `TestRetryAppliesOnce`, `TestParseUCI` | Passes |
| Concurrent submits for one ply apply one move (Layer 7). | `TestConcurrentSubmitsApplyOneMove` | Passes |
| Resign, draw offers and abort follow the state machine. | `TestResign`, `TestDrawOffer`, `TestAbortOnlyBeforeStart` | Passes |
| An accepted move holds the lock for about 4 µs. | None | Not checked |
| The transfer-problem score shows that a reader learned the method. | None | Not checked |
