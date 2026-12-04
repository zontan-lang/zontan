package main

import (
	"crypto/aes"
	"crypto/cipher"
	"crypto/ecdh"
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"math/big"
	"os"

	"golang.org/x/crypto/chacha20"
	"golang.org/x/crypto/chacha20poly1305"
	"golang.org/x/crypto/field"
	"golang.org/x/crypto/internal/poly1305"
)

const (
	limbMask     = 1<<52 - 1
	counterLimit = 1 << 32
)

func fuzzWord(seed, index uint64) uint64 {
	z := seed*0xbf58476d1ce4e5b9 + (index+1)*0x9e3779b97f4a7c15
	z = (z ^ z>>30) * 0xbf58476d1ce4e5b9
	z = (z ^ z>>27) * 0x94d049bb133111eb
	return z ^ z>>31
}

func fuzzBytes(seed, salt uint64, count int) []byte {
	out := make([]byte, count)
	for i := range out {
		out[i] = byte(fuzzWord(seed, salt*1048576+uint64(i)))
	}
	return out
}

func fuzzLength(word uint64) int {
	edges := []int{0, 1, 15, 16, 17, 63, 64, 65, 127, 128, 129, 255, 256, 257}
	if word&1 == 0 {
		return edges[(word>>1)%uint64(len(edges))]
	}
	return int(word >> 8 & 1023)
}

func filled(count int) []byte {
	out := make([]byte, count)
	for i := range out {
		out[i] = 0xff
	}
	return out
}

func sweepElement(seed, salt uint64) *field.Element {
	if fuzzWord(seed, salt)&15 == 0 {
		return field.FromLimbs(limbMask, limbMask, limbMask, limbMask, limbMask)
	}
	var l [5]uint64
	for i := range l {
		l[i] = fuzzWord(seed, salt+1+uint64(i)) & limbMask
	}
	return field.FromLimbs(l[0], l[1], l[2], l[3], l[4])
}

func fieldCase(c uint64) []byte {
	a := sweepElement(101, c*16)
	b := sweepElement(101, c*16+8)
	var product, square field.Element
	product.Multiply(a, b)
	square.Square(a)
	return append(product.Bytes(), square.Bytes()...)
}

func x25519Case(c uint64) []byte {
	salt := c * 16
	scalar := fuzzBytes(102, salt, 32)
	point := fuzzBytes(102, salt+1, 32)
	kind := c % 8
	if kind == 1 || kind == 2 {
		point = filled(32)
		point[0] = byte(0xed + fuzzWord(102, salt+2)&15)
		point[31] = 0x7f
	}
	if kind == 2 || kind == 3 {
		point[31] |= 0x80
	}
	priv, err := ecdh.X25519().NewPrivateKey(scalar)
	if err != nil {
		panic(err)
	}
	pub, err := ecdh.X25519().NewPublicKey(point)
	if err != nil {
		panic(err)
	}
	shared, err := priv.ECDH(pub)
	if err != nil {
		return make([]byte, 32)
	}
	return shared
}

func poly1305Case(c uint64) []byte {
	msg := filled(int(c))
	key := [32]byte(filled(32))
	if c%4 != 3 {
		msg = fuzzBytes(103, c*16, int(c))
		key = [32]byte(fuzzBytes(103, c*16+1, 32))
	}
	var tag [16]byte
	poly1305.Sum(&tag, msg, &key)
	return tag[:]
}

func chacha20Case(c uint64) []byte {
	salt := c * 16
	key := fuzzBytes(104, salt, 32)
	nonce := fuzzBytes(104, salt+1, 12)
	src := fuzzBytes(104, salt+2, fuzzLength(fuzzWord(104, salt+3)))
	blocks := uint64(max((len(src)+63)/64, 1))
	word := fuzzWord(104, salt+4)
	counter := counterLimit - blocks - word&1
	if c%2 == 1 {
		counter = min(word>>1&0xffffffff, counter)
	}
	cipher, err := chacha20.NewUnauthenticatedCipher(key, nonce)
	if err != nil {
		panic(err)
	}
	cipher.SetCounter(uint32(counter))
	out := make([]byte, len(src))
	cipher.XORKeyStream(out, src)
	return out
}

func aeadCase(c uint64) []byte {
	salt := c * 16
	plaintext := fuzzBytes(105, salt, fuzzLength(fuzzWord(105, salt+1)))
	aad := fuzzBytes(105, salt+2, fuzzLength(fuzzWord(105, salt+3))%80)
	aead, err := chacha20poly1305.New(fuzzBytes(105, salt+4, 32))
	if err != nil {
		panic(err)
	}
	return aead.Seal(nil, fuzzBytes(105, salt+5, 12), plaintext, aad)
}

func aesGcmCase(c uint64) []byte {
	salt := c * 16
	plaintext := fuzzBytes(106, salt, fuzzLength(fuzzWord(106, salt+1)))
	aad := fuzzBytes(106, salt+2, fuzzLength(fuzzWord(106, salt+3))%80)
	block, err := aes.NewCipher(fuzzBytes(106, salt+4, 16+16*int(c%2)))
	if err != nil {
		panic(err)
	}
	gcm, err := cipher.NewGCM(block)
	if err != nil {
		panic(err)
	}
	return gcm.Seal(nil, fuzzBytes(106, salt+5, 12), plaintext, aad)
}

var rsaEdges = []uint64{0, 1, 2, 1<<63 - 1, 1 << 63, 1<<63 + 1, ^uint64(0) - 1, ^uint64(0)}

func rsaWord(seed, index uint64) uint64 {
	w := fuzzWord(seed, index)
	if w&3 == 0 {
		return rsaEdges[w>>2&7]
	}
	return fuzzWord(seed+1, index)
}

func rsaWords(seed, salt uint64, size int) []uint64 {
	words := make([]uint64, size)
	for j := range words {
		words[j] = rsaWord(seed, salt+uint64(j))
	}
	return words
}

func rsaInt(words []uint64) *big.Int {
	v := new(big.Int)
	for j := len(words) - 1; j >= 0; j-- {
		v.Lsh(v, 64).Or(v, new(big.Int).SetUint64(words[j]))
	}
	return v
}

func rsaFill(v *big.Int, size int) []byte {
	return v.FillBytes(make([]byte, 8*size))
}

func rsaStandardBits(c uint64) int {
	return []int{2048, 3072, 4096, 8192}[c%4]
}

func rsaBits(seed, c uint64) int {
	if c%8 < 4 {
		return rsaStandardBits(c)
	}
	return 2049 + int(fuzzWord(seed, c*1024+1000)&63)
}

func rsaModulus(seed, salt uint64, bits int) []uint64 {
	size := (bits + 63) / 64
	words := rsaWords(seed, salt, size)
	top := bits - 64*(size-1)
	words[size-1] = words[size-1]&(1<<top-1) | 1<<(top-1)
	words[0] |= 1
	return words
}

func rsaBelow(seed, salt uint64, n []uint64, bits int) []uint64 {
	size := len(n)
	words := make([]uint64, size)
	switch fuzzWord(seed, salt) & 7 {
	case 0:
		copy(words, n)
		words[0] ^= 1
	case 1:
	case 2:
		words[0] = 1
	default:
		words = rsaWords(seed, salt+1, size)
		top := bits - 64*(size-1) - 1
		words[size-1] &= 1<<top - 1
	}
	return words
}

func rsaMontCase(c uint64) []byte {
	const seed = 140
	salt := c * 1024
	bits := rsaBits(seed, c)
	nw := rsaModulus(seed, salt, bits)
	size := len(nw)
	n := rsaInt(nw)
	a := rsaInt(rsaBelow(seed, salt+256, nw, bits))
	b := rsaInt(rsaBelow(seed, salt+512, nw, bits))
	rInverse := new(big.Int).ModInverse(new(big.Int).Lsh(big.NewInt(1), uint(64*size)), n)
	product := new(big.Int).Mul(a, b)
	product.Mul(product, rInverse).Mod(product, n)
	square := new(big.Int).Mul(a, a)
	square.Mul(square, rInverse).Mod(square, n)
	return append(rsaFill(product, size), rsaFill(square, size)...)
}

func rsaDivCase(c uint64) []byte {
	const seed = 142
	salt := c * 1024
	bits := rsaBits(seed, c)
	family := c / 8 % 4
	if family == 3 {
		bits = rsaStandardBits(c)
	}
	nw := rsaModulus(seed, salt, bits)
	size := len(nw)
	var s *big.Int
	switch family {
	case 2:
		for j := 0; j < size-2; j++ {
			nw[j] = ^uint64(0)
		}
		q := new(big.Int).SetUint64(fuzzWord(seed, salt+1001) | 1)
		s = new(big.Int).Mul(q, rsaInt(nw))
		s.Rsh(s, 64)
	case 3:
		nw[size-1] = 1 << 63
		nw[size-2] = ^uint64(0)
		sw := rsaWords(seed, salt+256, size)
		sw[size-1] = 1<<63 - 1
		s = rsaInt(sw)
	default:
		s = rsaInt(rsaBelow(seed, salt+256, nw, bits))
	}
	n := rsaInt(nw)
	out := new(big.Int).Lsh(s, uint(64*size))
	return rsaFill(out.Mod(out, n), size)
}

func rsaExpCase(c uint64) []byte {
	const seed = 144
	salt := c * 1024
	bits := rsaBits(seed, c)
	nw := rsaModulus(seed, salt, bits)
	size := len(nw)
	s := rsaInt(rsaBelow(seed, salt+256, nw, bits))
	word := fuzzWord(seed, salt+1001)
	exponents := []uint64{65537, 3, word&0x7fffffff | 1<<30 | 1, word>>1 | 1<<62 | 1}
	e := new(big.Int).SetUint64(exponents[c/8%4])
	return rsaFill(new(big.Int).Exp(s, e, rsaInt(nw)), size)
}

type ecDomain struct {
	modulus *big.Int
	scalar  bool
}

func ecWords(v *big.Int, limbs int) []uint64 {
	words := make([]uint64, limbs)
	t := new(big.Int).Set(v)
	mask := new(big.Int).SetUint64(^uint64(0))
	for j := range words {
		words[j] = new(big.Int).And(t, mask).Uint64()
		t.Rsh(t, 64)
	}
	return words
}

func ecRaw(d ecDomain, seed, salt uint64) *big.Int {
	limbs := (d.modulus.BitLen() + 63) / 64
	m := ecWords(d.modulus, limbs)
	m1 := ecWords(new(big.Int).Sub(d.modulus, big.NewInt(1)), limbs)
	raw := new(big.Int)
	for j := limbs - 1; j >= 0; j-- {
		edges := []uint64{0, 1, 1 << 63, ^uint64(0), 1 << 32, 1<<32 - 1, m[j], m1[j]}
		w := fuzzWord(seed, salt+uint64(j))
		word := fuzzWord(seed, salt+16+uint64(j))
		if w&3 == 0 {
			word = edges[w>>2&7]
		}
		if top := d.modulus.BitLen() % 64; j == limbs-1 && top != 0 {
			word &= 1<<top - 1
		}
		raw.Lsh(raw, 64).Or(raw, new(big.Int).SetUint64(word))
	}
	return raw
}

func ecValue(d ecDomain, raw *big.Int) *big.Int {
	if raw.Cmp(d.modulus) >= 0 {
		return new(big.Int).Sub(d.modulus, big.NewInt(1))
	}
	return raw
}

func ecCase(d ecDomain, seed uint64) func(uint64) []byte {
	return func(c uint64) []byte {
		m := d.modulus
		size := (m.BitLen() + 7) / 8
		rawA := ecRaw(d, seed, c*256)
		rawB := ecRaw(d, seed, c*256+128)
		last := new(big.Int).Sub(m, big.NewInt(1))
		switch c % 8 {
		case 1:
			rawA = big.NewInt(0)
		case 2:
			rawA = big.NewInt(1)
		case 3:
			rawA = last
		case 4:
			rawA, rawB = last, last
		case 5:
			rawB = big.NewInt(0)
		}
		a, b := ecValue(d, rawA), ecValue(d, rawB)
		fill := func(v *big.Int) []byte { return new(big.Int).Mod(v, m).FillBytes(make([]byte, size)) }
		inverse := new(big.Int)
		if a.Sign() != 0 {
			inverse.ModInverse(a, m)
		}
		out := fill(new(big.Int).Mul(a, b))
		out = append(out, fill(new(big.Int).Mul(a, a))...)
		if d.scalar {
			out = append(out, fill(inverse)...)
			return append(out, fill(rawA)...)
		}
		out = append(out, fill(new(big.Int).Add(a, b))...)
		out = append(out, fill(new(big.Int).Sub(a, b))...)
		out = append(out, fill(new(big.Int).Neg(a))...)
		return append(out, fill(inverse)...)
	}
}

type ecPoint struct{ x, y *big.Int }

type ecdsaCurve struct {
	curve elliptic.Curve
	size  int
}

func (k ecdsaCurve) n() *big.Int { return k.curve.Params().N }

func (k ecdsaCurve) mod(v *big.Int) *big.Int { return new(big.Int).Mod(v, k.n()) }

func (k ecdsaCurve) fill(v *big.Int) []byte { return v.FillBytes(make([]byte, k.size)) }

func (k ecdsaCurve) scalar(b []byte) *big.Int {
	c := append([]byte{}, b...)
	c[0] &= byte(0xff >> (8*k.size - k.n().BitLen()))
	return k.mod(new(big.Int).SetBytes(c))
}

func (k ecdsaCurve) mul(a, b *big.Int) *big.Int { return k.mod(new(big.Int).Mul(a, b)) }

func (k ecdsaCurve) inv(a *big.Int) *big.Int { return new(big.Int).ModInverse(a, k.n()) }

func (k ecdsaCurve) g() ecPoint { return ecPoint{k.curve.Params().Gx, k.curve.Params().Gy} }

func (k ecdsaCurve) minusG() ecPoint {
	return ecPoint{k.curve.Params().Gx, new(big.Int).Sub(k.curve.Params().P, k.curve.Params().Gy)}
}

func (k ecdsaCurve) xAboveN() ecPoint {
	p, b := k.curve.Params().P, k.curve.Params().B
	root := new(big.Int).Rsh(new(big.Int).Add(p, big.NewInt(1)), 2)
	for x := new(big.Int).Add(k.n(), big.NewInt(1)); x.Cmp(p) < 0; x.Add(x, big.NewInt(1)) {
		rhs := new(big.Int).Exp(x, big.NewInt(3), p)
		rhs.Sub(rhs, new(big.Int).Mul(big.NewInt(3), x))
		rhs.Add(rhs, b).Mod(rhs, p)
		y := new(big.Int).Exp(rhs, root, p)
		if new(big.Int).Exp(y, big.NewInt(2), p).Cmp(rhs) == 0 {
			return ecPoint{new(big.Int).Set(x), y}
		}
	}
	panic("no point with n <= x < p")
}

func (k ecdsaCurve) mult(k1 *big.Int, p1 ecPoint, k2 *big.Int, p2 ecPoint) ecPoint {
	ax, ay := k.curve.ScalarMult(p1.x, p1.y, k1.Bytes())
	bx, by := k.curve.ScalarMult(p2.x, p2.y, k2.Bytes())
	x, y := k.curve.Add(ax, ay, bx, by)
	return ecPoint{x, y}
}

func (k ecdsaCurve) key(q ecPoint) []byte {
	if q.x.Sign() == 0 && q.y.Sign() == 0 {
		return []byte{}
	}
	return elliptic.Marshal(k.curve, q.x, q.y)
}

func (k ecdsaCurve) bits2int(digest []byte) *big.Int {
	if len(digest) > k.size {
		digest = digest[:k.size]
	}
	e := new(big.Int).SetBytes(digest)
	if excess := 8*len(digest) - k.n().BitLen(); excess > 0 {
		e.Rsh(e, uint(excess))
	}
	return k.mod(e)
}

func (k ecdsaCurve) int2digest(e *big.Int) []byte {
	return k.fill(new(big.Int).Lsh(e, uint(8*k.size-k.n().BitLen())))
}

type ecdsaSigned struct {
	q      ecPoint
	digest []byte
	r, s   *big.Int
}

func (k ecdsaCurve) signedKeyLast(pointR ecPoint, s *big.Int, digest []byte) ecdsaSigned {
	r := k.mod(pointR.x)
	ri := k.inv(r)
	minusOne := new(big.Int).Sub(k.n(), big.NewInt(1))
	q := k.mult(k.mul(s, ri), pointR, k.mul(k.mul(k.bits2int(digest), ri), minusOne), k.g())
	return ecdsaSigned{q, digest, r, s}
}

func (k ecdsaCurve) signedByU(q ecPoint, u1, u2 *big.Int) ecdsaSigned {
	r := k.mod(k.mult(u1, k.g(), u2, q).x)
	s := k.mul(r, k.inv(u2))
	return ecdsaSigned{q, k.int2digest(k.mul(u1, s)), r, s}
}

func (k ecdsaCurve) signed(seed, c uint64) ecdsaSigned {
	salt := c * 16
	random := func(j uint64) *big.Int { return k.scalar(fuzzBytes(seed, salt+j, k.size)) }
	switch kind := c % 8; kind {
	case 3, 4, 5:
		u2 := random(2)
		u1 := u2
		if kind != 4 {
			u1 = random(1)
		}
		q := k.g()
		if kind == 5 {
			q = k.minusG()
		}
		return k.signedByU(q, u1, u2)
	case 6:
		r := random(1)
		return ecdsaSigned{k.minusG(), k.int2digest(r), r, random(2)}
	default:
		pointR := k.xAboveN()
		if kind != 7 {
			pointR = k.mult(random(1), k.g(), new(big.Int), k.g())
		}
		lengths := []int{0, 1, 20, k.size - 1, k.size, k.size + 1, 64, 66, 80}
		digest := fuzzBytes(seed, salt+3, lengths[fuzzWord(seed, salt+4)>>1%uint64(len(lengths))])
		switch fuzzWord(seed, salt+5) & 7 {
		case 0:
			digest = make([]byte, len(digest))
		case 1:
			digest = k.fill(k.n())
		}
		signed := k.signedKeyLast(pointR, random(2), digest)
		if kind == 1 {
			signed.s = new(big.Int).Sub(k.n(), signed.s)
		}
		if kind == 2 && len(digest) > 0 {
			signed.digest = append([]byte{}, digest...)
			signed.digest[len(digest)-1] ^= 1
		}
		return signed
	}
}

func ecdsaCase(curve elliptic.Curve, seed uint64) func(uint64) []byte {
	k := ecdsaCurve{curve, (curve.Params().N.BitLen() + 7) / 8}
	return func(c uint64) []byte {
		signed := k.signed(seed, c)
		key := k.key(signed.q)
		verdict := byte(0)
		if len(key) > 0 && ecdsa.Verify(&ecdsa.PublicKey{Curve: curve, X: signed.q.x, Y: signed.q.y}, signed.digest, signed.r, signed.s) {
			verdict = 1
		}
		out := append(append([]byte{}, key...), signed.digest...)
		out = append(append(out, k.fill(signed.r)...), k.fill(signed.s)...)
		return append(out, verdict)
	}
}

func ecdhP256Case(seed uint64) func(uint64) []byte {
	k := ecdsaCurve{elliptic.P256(), 32}
	minusOne := new(big.Int).Sub(k.n(), big.NewInt(1))
	key := func(s *big.Int) *ecdh.PrivateKey {
		priv, err := ecdh.P256().NewPrivateKey(k.fill(s))
		if err != nil {
			panic(err)
		}
		return priv
	}
	return func(c uint64) []byte {
		salt := c * 16
		scalar := k.scalar(fuzzBytes(seed, salt+1, 32))
		if c%8 == 7 {
			scalar = minusOne
		}
		peerScalar := k.scalar(fuzzBytes(seed, salt+2, 32))
		if c%8 == 6 {
			peerScalar = minusOne
		}
		priv := key(scalar)
		peer := key(peerScalar).PublicKey()
		shared, err := priv.ECDH(peer)
		if err != nil {
			panic(err)
		}
		out := append(k.fill(scalar), priv.PublicKey().Bytes()...)
		return append(append(out, peer.Bytes()...), shared...)
	}
}

type sweep struct {
	name  string
	count uint64
	run   func(uint64) []byte
}

var sweeps = []sweep{
	{"field", 32768, fieldCase},
	{"x25519", 4096, x25519Case},
	{"poly1305", 1025, poly1305Case},
	{"chacha20", 512, chacha20Case},
	{"aead", 512, aeadCase},
	{"aes_gcm", 512, aesGcmCase},
	{"rsa_mont", 512, rsaMontCase},
	{"rsa_div", 256, rsaDivCase},
	{"rsa_exp", 64, rsaExpCase},
	{"ec_p256_field", 512, ecCase(ecDomain{elliptic.P256().Params().P, false}, 120)},
	{"ec_p256_scalar", 512, ecCase(ecDomain{elliptic.P256().Params().N, true}, 121)},
	{"ec_p384_field", 512, ecCase(ecDomain{elliptic.P384().Params().P, false}, 122)},
	{"ec_p384_scalar", 512, ecCase(ecDomain{elliptic.P384().Params().N, true}, 123)},
	{"ec_p521_field", 512, ecCase(ecDomain{elliptic.P521().Params().P, false}, 124)},
	{"ec_p521_scalar", 512, ecCase(ecDomain{elliptic.P521().Params().N, true}, 125)},
	{"ecdsa_p256", 128, ecdsaCase(elliptic.P256(), 130)},
	{"ecdsa_p384", 128, ecdsaCase(elliptic.P384(), 131)},
	{"ecdsa_p521", 128, ecdsaCase(elliptic.P521(), 132)},
	{"ecdh_p256", 128, ecdhP256Case(133)},
}

func main() {
	dump := ""
	if len(os.Args) > 2 && os.Args[1] == "-dump" {
		dump = os.Args[2]
	}
	for _, s := range sweeps {
		digest := []byte{}
		for c := uint64(0); c < s.count; c++ {
			output := s.run(c)
			if s.name == dump {
				fmt.Printf("%s %d %s\n", s.name, c, hex.EncodeToString(output))
			}
			sum := sha256.Sum256(append(digest, output...))
			digest = sum[:]
		}
		if dump == "" {
			fmt.Printf("%s %d %s\n", s.name, s.count, hex.EncodeToString(digest))
		}
	}
}
