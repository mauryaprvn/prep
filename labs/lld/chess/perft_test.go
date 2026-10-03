package chess

import "testing"

// perft counts the leaf positions of the legal-move tree at a depth. Published
// counts for these positions catch almost every move-generation bug: castling
// through check, en passant pins, promotions, and lost castling rights.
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

// Counts from https://www.chessprogramming.org/Perft_Results
var perftCases = []struct {
	name   string
	fen    string
	counts []int // counts[i] is perft at depth i+1
}{
	{"start", StartFEN, []int{20, 400, 8902, 197281}},
	{"kiwipete", "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1", []int{48, 2039, 97862}},
	{"position 3: en passant pins", "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", []int{14, 191, 2812, 43238, 674624}},
	{"position 4: promotions", "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1", []int{6, 264, 9467}},
	{"position 5", "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8", []int{44, 1486, 62379}},
	{"position 6", "r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10", []int{46, 2079, 89890}},
}

func TestPerft(t *testing.T) {
	for _, tc := range perftCases {
		t.Run(tc.name, func(t *testing.T) {
			p := mustFEN(t, tc.fen)
			for i, want := range tc.counts {
				if got := perft(Standard{}, p, i+1); got != want {
					t.Fatalf("depth %d: got %d, want %d", i+1, got, want)
				}
			}
		})
	}
}

// TestPerftDeep runs the slower counts. Skip it with -short.
func TestPerftDeep(t *testing.T) {
	if testing.Short() {
		t.Skip("slow")
	}
	if got := perft(Standard{}, mustFEN(t, perftCases[1].fen), 4); got != 4085603 {
		t.Fatalf("kiwipete depth 4: got %d, want 4085603", got)
	}
}

func BenchmarkLegalMovesKiwipete(b *testing.B) {
	p := mustFEN(b, perftCases[1].fen)
	for i := 0; i < b.N; i++ {
		Standard{}.LegalMoves(p)
	}
}

// BenchmarkSubmit measures one accepted move: the work done under the game lock
// plus the snapshot.
func BenchmarkSubmit(b *testing.B) {
	moves := []string{"g1f3", "g8f6", "f3g1", "f6g8"}
	var g *Game
	for i := 0; i < b.N; i++ {
		if i%8 == 0 { // start again before the fivefold rule ends the game
			b.StopTimer()
			g = NewGame("bench", players, Standard{}, Standard{}.Start(), TimeControl{}, RealTime{})
			g.Start()
			b.StartTimer()
		}
		if _, err := g.Submit(players[i%2], i%8, moves[i%4]); err != nil {
			b.Fatal(err)
		}
	}
}
