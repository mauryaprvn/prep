package chess

import (
	"sync"
	"time"
)

// Listener is called by Game after the game lock is released; implemented by the
// connection hub that sends snapshots to players and spectators.
type Listener interface {
	OnUpdate(s Snapshot)
}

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

func NewGame(id string, players [2]PlayerID, rules Rules, start Position, tc TimeControl, ts TimeSource) *Game {
	g := &Game{ID: id, players: players, rules: rules, time: ts, drawOffer: NoColor,
		history: []Position{start}, legal: rules.LegalMoves(start)}
	if tc.Base > 0 {
		g.clock = NewGameClock(tc)
	}
	return g
}

// Subscribe adds a listener. It receives a Snapshot after each later change.
func (g *Game) Subscribe(l Listener) {
	g.mu.Lock()
	defer g.mu.Unlock()
	g.listeners = append(g.listeners, l)
}

// Snapshot returns an immutable copy of the game. It changes nothing.
func (g *Game) Snapshot() Snapshot {
	s, _ := g.update(func(time.Time) (bool, error) { return false, nil })
	return s
}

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

func (g *Game) Start() (Snapshot, error) {
	return g.update(func(now time.Time) (bool, error) {
		if g.status != Waiting {
			return false, ErrNotWaiting
		}
		g.status = Active
		if g.clock != nil {
			g.clock.Start(g.current().Side, now)
			g.armFlag(now)
		}
		g.checkEnd(now) // a loaded position can already be checkmate or stalemate
		return true, nil
	})
}

// Abort cancels a game that has not started. Nobody wins.
func (g *Game) Abort(player PlayerID) (Snapshot, error) {
	return g.update(func(now time.Time) (bool, error) {
		if _, err := g.seat(player); err != nil {
			return false, err
		}
		if g.status != Waiting {
			return false, ErrNotWaiting
		}
		g.end(NoResult, Aborted, now)
		return true, nil
	})
}

// Submit plays uci for player. ply is the number of moves the client has seen;
// it must equal the number of moves played. A retry of a move already played
// changes nothing and returns no error.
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

func (g *Game) Resign(player PlayerID) (Snapshot, error) {
	return g.update(func(now time.Time) (bool, error) {
		side, err := g.seat(player)
		if err != nil {
			return false, err
		}
		if g.status != Active {
			return false, ErrNotActive
		}
		g.end(winner(side.Other()), Resignation, now)
		return true, nil
	})
}

// OfferDraw opens a draw offer. An offer while the other side's offer is open accepts it.
func (g *Game) OfferDraw(player PlayerID) (Snapshot, error) {
	return g.update(func(now time.Time) (bool, error) {
		side, err := g.seat(player)
		if err != nil {
			return false, err
		}
		if g.status != Active {
			return false, ErrNotActive
		}
		if g.drawOffer == side.Other() {
			g.end(Draw, Agreement, now)
			return true, nil
		}
		changed := g.drawOffer != side
		g.drawOffer = side
		return changed, nil
	})
}

func (g *Game) AcceptDraw(player PlayerID) (Snapshot, error) {
	return g.update(func(now time.Time) (bool, error) {
		side, err := g.seat(player)
		if err != nil {
			return false, err
		}
		if g.status != Active {
			return false, ErrNotActive
		}
		if g.drawOffer != side.Other() {
			return false, ErrNoOffer
		}
		g.end(Draw, Agreement, now)
		return true, nil
	})
}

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

func (g *Game) end(r Result, why Reason, now time.Time) {
	g.status, g.result, g.reason, g.drawOffer = Over, r, why, NoColor
	if g.clock != nil {
		g.clock.Stop(now)
	}
	if g.timer != nil {
		g.timer.Stop()
	}
}

func (g *Game) current() Position { return g.history[len(g.history)-1] }

func (g *Game) seat(player PlayerID) (Color, error) {
	for c, id := range g.players {
		if id == player {
			return Color(c), nil
		}
	}
	return NoColor, ErrNotPlayer
}

func (g *Game) snapshot(now time.Time) Snapshot {
	pos := g.current()
	s := Snapshot{GameID: g.ID, Version: g.version, Ply: len(g.moves), FEN: pos.FEN(),
		Check: g.rules.InCheck(pos), Status: g.status, Result: g.result, Reason: g.reason,
		DrawOffer: g.drawOffer}
	if len(g.moves) > 0 {
		s.LastMove = g.moves[len(g.moves)-1].UCI()
	}
	if g.clock != nil {
		s.Left = [2]time.Duration{g.clock.Left(White, now), g.clock.Left(Black, now)}
		if g.clock.state == ClockRunning {
			s.Deadline = g.clock.Deadline()
		}
	}
	return s
}

func loneKing(p *Position, c Color) bool {
	for _, pc := range p.Board {
		if pc != NoPiece && pc.Color() == c && pc.Kind() != King {
			return false
		}
	}
	return true
}
