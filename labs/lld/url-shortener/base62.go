package urlshortener

import "math/bits"

const alphabet = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"

const (
	CodeLen        = 7                                // length of every generated code
	Space   uint64 = 62 * 62 * 62 * 62 * 62 * 62 * 62 // 62^7 = 3,521,614,606,208
)

// mul is odd and not a multiple of 31. Space is 2^7 × 31^7, so mul and Space
// have no common factor, and id × mul mod Space is a bijection on [0, Space).
const mul uint64 = 2_176_477_521_915 // about Space / 1.618, so neighbours land far apart

// encode writes n in base62, left-padded with '0' to CodeLen characters. n < Space.
func encode(n uint64) Code {
	var b [CodeLen]byte
	for i := CodeLen - 1; i >= 0; i-- {
		b[i] = alphabet[n%62]
		n /= 62
	}
	return Code(b[:])
}

// permute returns id × m mod mod.
func permute(id, m, mod uint64) uint64 {
	hi, lo := bits.Mul64(id, m) // id × m can pass 2^64, so the product is 128 bits
	return bits.Rem64(hi, lo, mod)
}

// scramble maps consecutive ids to codes that do not look consecutive.
// It hides the order from a casual reader. It is not a secret: for two
// neighbour ids, (c2 - c1) mod Space is mul.
func scramble(id uint64) uint64 { return permute(id, mul, Space) }

func isBase62(c byte) bool {
	return '0' <= c && c <= '9' || 'a' <= c && c <= 'z' || 'A' <= c && c <= 'Z'
}
