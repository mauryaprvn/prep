package chess

import (
	"errors"
	"testing"
)

func TestFoolsMate(t *testing.T) {
	g, rec := newTestGame(t, "", TimeControl{}, nil)
	s := play(t, g, "f2f3 e7e5 g2g4 d8h4")
	if s.Status != Over || s.Result != BlackWins || s.Reason != Checkmate || !s.Check {
		t.Fatalf("got %+v", s)
	}
	if _, err := g.Submit("alice", 4, "e1f2"); !errors.Is(err, ErrNotActive) {
		t.Fatalf("move after mate: err = %v", err)
	}
	if rec.count() != 5 { // Start and four moves
		t.Fatalf("notifications = %d, want 5", rec.count())
	}
}

func TestStalemate(t *testing.T) {
	g, _ := newTestGame(t, "k7/8/8/1Q6/8/8/8/7K w - - 0 1", TimeControl{}, nil)
	s := play(t, g, "b5b6")
	if s.Result != Draw || s.Reason != Stalemate {
		t.Fatalf("got %v %v", s.Result, s.Reason)
	}
}

func TestDeadPositionEndsTheGame(t *testing.T) {
	g, _ := newTestGame(t, "8/8/8/8/8/8/1q6/K6k w - - 0 1", TimeControl{}, nil)
	if s := play(t, g, "a1b2"); s.Reason != InsufficientMaterial {
		t.Fatalf("reason = %v", s.Reason)
	}
}

const shuffle = "g1f3 g8f6 f3g1 f6g8" // returns to the start position after four moves

func TestThreefoldIsAClaim(t *testing.T) {
	g, _ := newTestGame(t, "", TimeControl{}, nil)
	play(t, g, shuffle) // the start position has occurred twice
	if _, err := g.ClaimDraw("bob"); !errors.Is(err, ErrNoClaim) {
		t.Fatalf("claim after two occurrences: err = %v", err)
	}
	s := play(t, g, shuffle) // three times
	if s.Status != Active {
		t.Fatal("threefold must not end the game by itself")
	}
	if s, _ = g.ClaimDraw("bob"); s.Reason != ThreefoldRepetition {
		t.Fatalf("reason = %v", s.Reason)
	}
}

func TestFivefoldIsAutomatic(t *testing.T) {
	g, _ := newTestGame(t, "", TimeControl{}, nil)
	play(t, g, shuffle+" "+shuffle+" "+shuffle)
	if s := play(t, g, shuffle); s.Reason != FivefoldRepetition {
		t.Fatalf("reason = %v", s.Reason)
	}
}

func TestRepetitionNeedsTheSameCastlingRights(t *testing.T) {
	// The kings step out and back. The board returns to the start; the castling rights do not.
	g, _ := newTestGame(t, "r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1", TimeControl{}, nil)
	const outAndBack = "e1e2 e8e7 e2e1 e7e8"
	play(t, g, outAndBack+" "+outAndBack)
	if n := g.repetitions(); n != 2 { // after plies 4 and 8; the start had rights
		t.Fatalf("repetitions = %d, want 2", n)
	}
	if _, err := g.ClaimDraw("alice"); !errors.Is(err, ErrNoClaim) {
		t.Fatalf("claim: err = %v", err)
	}
	play(t, g, outAndBack)
	if _, err := g.ClaimDraw("alice"); err != nil {
		t.Fatalf("claim after plies 4, 8 and 12: err = %v", err)
	}
}

func TestFiftyAndSeventyFiveMoves(t *testing.T) {
	g, _ := newTestGame(t, "4k3/8/8/8/8/8/8/R3K3 w - - 99 80", TimeControl{}, nil)
	play(t, g, "a1a2")
	if s, _ := g.ClaimDraw("bob"); s.Reason != FiftyMoveRule {
		t.Fatalf("reason = %v", s.Reason)
	}
	g, _ = newTestGame(t, "4k3/8/8/8/8/8/8/R3K3 w - - 149 80", TimeControl{}, nil)
	if s := play(t, g, "a1a2"); s.Reason != SeventyFiveMoveRule {
		t.Fatalf("reason = %v", s.Reason)
	}
}

func TestCheckmateBeatsTheSeventyFiveMoveRule(t *testing.T) {
	g, _ := newTestGame(t, "7k/8/6K1/8/8/8/8/R7 w - - 149 120", TimeControl{}, nil)
	if s := play(t, g, "a1a8"); s.Reason != Checkmate || s.Result != WhiteWins {
		t.Fatalf("got %v %v", s.Result, s.Reason)
	}
}

func TestSubmitChecks(t *testing.T) {
	g, rec := newTestGame(t, "", TimeControl{}, nil)
	cases := []struct {
		name   string
		player PlayerID
		ply    int
		uci    string
		want   error
	}{
		{"bad text", "alice", 0, "e2-e4", ErrBadMoveText},
		{"not your turn", "bob", 0, "e7e5", ErrNotYourTurn},
		{"stranger", "eve", 0, "e2e4", ErrNotYourTurn},
		{"client ahead", "alice", 3, "e2e4", ErrStalePly},
		{"illegal", "alice", 0, "e2e5", ErrIllegalMove},
	}
	for _, c := range cases {
		if _, err := g.Submit(c.player, c.ply, c.uci); !errors.Is(err, c.want) {
			t.Errorf("%s: err = %v, want %v", c.name, err, c.want)
		}
	}
	if rec.count() != 1 {
		t.Fatalf("a rejected move must not notify; notifications = %d", rec.count())
	}
}

func TestRetryAppliesOnce(t *testing.T) {
	g, rec := newTestGame(t, "", TimeControl{}, nil)
	if _, err := g.Submit("alice", 0, "e2e4"); err != nil {
		t.Fatal(err)
	}
	s, err := g.Submit("alice", 0, "e2e4") // the response was lost; the phone sends it again
	if err != nil || s.Ply != 1 || rec.count() != 2 {
		t.Fatalf("retry: err = %v, ply = %d, notifications = %d", err, s.Ply, rec.count())
	}
	if _, err := g.Submit("alice", 0, "d2d4"); !errors.Is(err, ErrStalePly) {
		t.Fatalf("a different move for a played ply: err = %v", err)
	}
	if _, err := g.Submit("bob", 0, "e2e4"); !errors.Is(err, ErrStalePly) {
		t.Fatalf("the same move from the other player: err = %v", err)
	}
}

func TestResign(t *testing.T) {
	g, _ := newTestGame(t, "", TimeControl{}, nil)
	if s, _ := g.Resign("alice"); s.Result != BlackWins || s.Reason != Resignation {
		t.Fatalf("got %v %v", s.Result, s.Reason)
	}
	if _, err := g.Resign("bob"); !errors.Is(err, ErrNotActive) {
		t.Fatalf("second resign: err = %v", err)
	}
	if _, err := g.Resign("eve"); !errors.Is(err, ErrNotPlayer) {
		t.Fatalf("stranger: err = %v", err)
	}
}

func TestDrawOffer(t *testing.T) {
	g, _ := newTestGame(t, "", TimeControl{}, nil)
	if _, err := g.AcceptDraw("bob"); !errors.Is(err, ErrNoOffer) {
		t.Fatalf("accept with no offer: err = %v", err)
	}
	g.OfferDraw("alice")
	if _, err := g.AcceptDraw("alice"); !errors.Is(err, ErrNoOffer) {
		t.Fatalf("accept own offer: err = %v", err)
	}
	play(t, g, "e2e4") // Alice's own move keeps her offer open
	if s := g.Snapshot(); s.DrawOffer != White {
		t.Fatalf("offer = %v, want White", s.DrawOffer)
	}
	play(t, g, "e7e5") // Bob moves instead of accepting: the offer is declined
	if _, err := g.AcceptDraw("bob"); !errors.Is(err, ErrNoOffer) {
		t.Fatalf("accept after a move: err = %v", err)
	}
	g.OfferDraw("alice")
	if s, _ := g.OfferDraw("bob"); s.Reason != Agreement {
		t.Fatalf("crossing offers: reason = %v", s.Reason)
	}
}

func TestAbortOnlyBeforeStart(t *testing.T) {
	g := NewGame("g2", players, Standard{}, Standard{}.Start(), TimeControl{}, RealTime{})
	if s, _ := g.Abort("bob"); s.Status != Over || s.Reason != Aborted || s.Result != NoResult {
		t.Fatalf("got %+v", s)
	}
	if _, err := g.Start(); !errors.Is(err, ErrNotWaiting) {
		t.Fatalf("start after abort: err = %v", err)
	}
}
