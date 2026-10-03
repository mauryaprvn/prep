package chess

import "testing"

func TestPinnedKnightHasNoMoves(t *testing.T) {
	// The bishop on b4 pins the knight on d2 to the king on e1.
	p := mustFEN(t, "4k3/8/8/8/1b6/8/3N4/4K3 w - - 0 1")
	for _, m := range legalUCI(p) {
		if m[:2] == "d2" {
			t.Fatalf("pinned knight has legal move %s", m)
		}
	}
}

func TestEnPassantThatOpensTheRankIsIllegal(t *testing.T) {
	// exd6 removes d5 and e5 together, so the rook on h5 would attack the king on a5.
	p := mustFEN(t, "8/8/8/K2pP2r/8/8/8/7k w - d6 0 1")
	if p.EP != NoSquare {
		t.Fatalf("EP = %v, want none: no legal en passant capture exists", p.EP)
	}
	if contains(legalUCI(p), "e5d6") {
		t.Fatal("e5d6 must be illegal")
	}
}

func TestEnPassantOnlyOnTheNextMove(t *testing.T) {
	g, _ := newTestGame(t, "", TimeControl{}, nil)
	play(t, g, "e2e4 a7a6 e4e5 d7d5")
	if !contains(legalUCI(g.current()), "e5d6") {
		t.Fatal("e5d6 must be legal right after d7d5")
	}
	play(t, g, "h2h3 h7h6")
	if contains(legalUCI(g.current()), "e5d6") {
		t.Fatal("e5d6 must be illegal one move later")
	}
	play(t, g, "e5e6") // a move by the same pawn still works
}

func TestEnPassantRemovesTheCapturedPawn(t *testing.T) {
	g, _ := newTestGame(t, "", TimeControl{}, nil)
	s := play(t, g, "e2e4 a7a6 e4e5 d7d5 e5d6")
	if want := "rnbqkbnr/1pp1pppp/p2P4/8/8/8/PPPP1PPP/RNBQKBNR b KQkq - 0 3"; s.FEN != want {
		t.Fatalf("FEN = %s, want %s", s.FEN, want)
	}
}

func TestCastling(t *testing.T) {
	cases := []struct {
		name string
		fen  string
		in   []string
		out  []string
	}{
		{"both sides free", "r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1", []string{"e1g1", "e1c1"}, nil},
		{"f1 attacked", "r3kr2/8/8/8/8/8/8/R3K2R w KQq - 0 1", []string{"e1c1"}, []string{"e1g1"}},
		{"b1 attacked is fine", "1r2k3/8/8/8/8/8/8/R3K2R w KQ - 0 1", []string{"e1c1", "e1g1"}, nil},
		{"d1 attacked", "3rk3/8/8/8/8/8/8/R3K2R w KQ - 0 1", []string{"e1g1"}, []string{"e1c1"}},
		{"in check", "4r1k1/8/8/8/8/8/8/R3K2R w KQ - 0 1", nil, []string{"e1g1", "e1c1"}},
		{"g1 attacked", "6rk/8/8/8/8/8/8/R3K2R w KQ - 0 1", []string{"e1c1"}, []string{"e1g1"}},
		{"piece between", "4k3/8/8/8/8/8/8/RN2K2R w KQ - 0 1", []string{"e1g1"}, []string{"e1c1"}},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			legal := legalUCI(mustFEN(t, c.fen))
			for _, m := range c.in {
				if !contains(legal, m) {
					t.Errorf("%s must be legal; legal = %v", m, legal)
				}
			}
			for _, m := range c.out {
				if contains(legal, m) {
					t.Errorf("%s must be illegal", m)
				}
			}
		})
	}
}

func TestCastlingMovesTheRook(t *testing.T) {
	p := mustFEN(t, "r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1")
	m := Move{From: E1, To: G1, Flags: Castle}
	if got := (Standard{}).Apply(p, m).FEN(); got != "r3k2r/8/8/8/8/8/8/R4RK1 b kq - 1 1" {
		t.Fatalf("FEN = %s", got)
	}
	if p.Board[E1] != NewPiece(White, King) {
		t.Fatal("Apply changed its input")
	}
}

func TestCapturedRookLosesItsRight(t *testing.T) {
	p := mustFEN(t, "r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1")
	next := (Standard{}).Apply(p, Move{From: H1, To: H8, Flags: Capture})
	if next.Castle != WhiteQueenside|BlackQueenside {
		t.Fatalf("rights = %04b, want white and black queenside only", next.Castle)
	}
}

func TestPromotionOffersFourKinds(t *testing.T) {
	legal := legalUCI(mustFEN(t, "8/P7/8/8/8/8/8/k6K w - - 0 1"))
	for _, m := range []string{"a7a8q", "a7a8r", "a7a8b", "a7a8n"} {
		if !contains(legal, m) {
			t.Errorf("%s missing from %v", m, legal)
		}
	}
	if contains(legal, "a7a8") {
		t.Error("a promotion without a kind must not exist")
	}
}

func TestDeadPosition(t *testing.T) {
	cases := []struct {
		fen  string
		dead bool
	}{
		{"4k3/8/8/8/8/8/8/4K3 w - - 0 1", true},      // K v K
		{"4k3/8/8/8/8/8/8/2B1K3 w - - 0 1", true},    // K+B v K
		{"4k3/8/8/8/8/8/8/1N2K3 w - - 0 1", true},    // K+N v K
		{"2b1k3/8/8/8/8/8/8/2B1K3 w - - 0 1", false}, // bishops on c1 (dark) and c8 (light)
		{"3bk3/8/8/8/8/8/8/2B1K3 w - - 0 1", true},   // bishops on c1 and d8: both dark
		{"4k3/8/8/8/8/8/8/1NN1K3 w - - 0 1", false},  // two knights can still mate with help
		{"4k3/8/8/8/8/8/8/1NB1K3 w - - 0 1", false},
		{"4k3/8/8/8/8/8/P7/4K3 w - - 0 1", false},
	}
	for _, c := range cases {
		if got := (Standard{}).Dead(mustFEN(t, c.fen)); got != c.dead {
			t.Errorf("%s: Dead = %v, want %v", c.fen, got, c.dead)
		}
	}
}

func TestFENRoundTrip(t *testing.T) {
	for _, c := range perftCases {
		if got := mustFEN(t, c.fen).FEN(); got != c.fen {
			t.Errorf("round trip: got %s, want %s", got, c.fen)
		}
	}
}

func TestParseUCI(t *testing.T) {
	for _, bad := range []string{"", "e2", "e2e9", "i2e4", "e7e8k", "e7e8qq"} {
		if _, _, _, err := ParseUCI(bad); err == nil {
			t.Errorf("ParseUCI(%q) must fail", bad)
		}
	}
	from, to, promo, err := ParseUCI("e7e8n")
	if err != nil || from.String() != "e7" || to.String() != "e8" || promo != Knight {
		t.Fatalf("got %v %v %v %v", from, to, promo, err)
	}
}
