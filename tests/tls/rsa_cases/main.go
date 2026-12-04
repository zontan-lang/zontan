package main

import (
	"crypto"
	"crypto/rsa"
	"crypto/sha256"
	"crypto/sha512"
	"encoding/hex"
	"fmt"
	"hash"
	"math/big"
	"math/rand/v2"
)

const message = "zontan s6 contract"

var exponents = []int64{3, 65537, 1<<31 - 1, 1<<31 + 1, 1<<32 + 1, 1<<62 + 1, 1<<63 - 1}

var digestInfoPrefixes = map[string]string{
	"sha256": "3031300d060960864801650304020105000420",
	"sha384": "3041300d060960864801650304020205000430",
	"sha512": "3051300d060960864801650304020305000440",
}

type key struct {
	name    string
	n       *big.Int
	private map[int64]*big.Int
}

type hashChoice struct {
	id   crypto.Hash
	make func() hash.Hash
}

var hashes = map[string]hashChoice{
	"sha256": {crypto.SHA256, sha256.New},
	"sha384": {crypto.SHA384, sha512.New384},
	"sha512": {crypto.SHA512, sha512.New},
}

func digestOf(h hashChoice, data []byte) []byte {
	w := h.make()
	w.Write(data)
	return w.Sum(nil)
}

func seededPrime(source *rand.Rand, bits int) *big.Int {
	for {
		p := new(big.Int)
		for i := 0; i < bits; i++ {
			if source.IntN(2) == 1 {
				p.SetBit(p, i, 1)
			}
		}
		p.SetBit(p, bits-1, 1)
		p.SetBit(p, bits-2, 1)
		p.SetBit(p, 0, 1)
		if p.ProbablyPrime(32) {
			return p
		}
	}
}

func seededKey(name string, source *rand.Rand, bits int) key {
	one := big.NewInt(1)
	for {
		p := seededPrime(source, bits/2)
		q := seededPrime(source, bits-bits/2)
		n := new(big.Int).Mul(p, q)
		if n.BitLen() != bits || p.Cmp(q) == 0 {
			continue
		}
		phi := new(big.Int).Mul(new(big.Int).Sub(p, one), new(big.Int).Sub(q, one))
		private := map[int64]*big.Int{}
		for _, e := range exponents {
			d := new(big.Int).ModInverse(big.NewInt(e), phi)
			if d == nil {
				break
			}
			private[e] = d
		}
		if len(private) == len(exponents) {
			return key{name, n, private}
		}
	}
}

func octetLength(n *big.Int) int {
	return (n.BitLen() + 7) / 8
}

func signed(k key, e int64, em []byte) []byte {
	m := new(big.Int).SetBytes(em)
	if m.Cmp(k.n) >= 0 {
		panic("encoded message not below the modulus")
	}
	s := new(big.Int).Exp(m, k.private[e], k.n)
	return s.FillBytes(make([]byte, octetLength(k.n)))
}

func pkcs1Encoded(k key, suffix []byte, padding func([]byte)) []byte {
	length := octetLength(k.n)
	em := make([]byte, length)
	em[1] = 1
	separator := length - len(suffix) - 1
	for i := 2; i < separator; i++ {
		em[i] = 0xff
	}
	copy(em[separator+1:], suffix)
	padding(em)
	return em
}

func mgf1(h hashChoice, seed []byte, length int) []byte {
	var out []byte
	for counter := uint32(0); len(out) < length; counter++ {
		block := append(append([]byte{}, seed...), byte(counter>>24), byte(counter>>16), byte(counter>>8), byte(counter))
		out = append(out, digestOf(h, block)...)
	}
	return out[:length]
}

type pssPlant struct {
	trailer   byte
	topBits   byte
	separator int
	marker    byte
	padding   bool
}

func pssEncoded(k key, h hashChoice, digest, salt []byte, plant pssPlant) []byte {
	encodedBits := k.n.BitLen() - 1
	emLength := (encodedBits + 7) / 8
	hLength := len(digest)
	mPrime := append(append(make([]byte, 8), digest...), salt...)
	seed := digestOf(h, mPrime)
	dbLength := emLength - hLength - 1
	db := make([]byte, dbLength)
	separator := dbLength - len(salt) - 1
	db[separator] = 1
	copy(db[separator+1:], salt)
	if plant.separator != 0 {
		db[separator] = 0
		db[separator+plant.separator] = 1
	}
	if plant.marker != 0 {
		db[separator] = plant.marker
	}
	if plant.padding {
		db[separator/2] = 2
	}
	mask := mgf1(h, seed, dbLength)
	for i := range db {
		db[i] ^= mask[i]
	}
	db[0] &= byte(0xff >> (8*emLength - encodedBits))
	db[0] |= plant.topBits
	em := append(append(db, seed...), plant.trailer)
	return em
}

type row struct {
	label     string
	scheme    string
	hash      string
	key       key
	exponent  int64
	signature []byte
}

func goVerdict(r row) string {
	h := hashes[r.hash]
	digest := digestOf(h, []byte(message))
	public := &rsa.PublicKey{N: r.key.n, E: int(r.exponent)}
	var err error
	if r.scheme == "pkcs1" {
		err = rsa.VerifyPKCS1v15(public, h.id, digest, r.signature)
	} else {
		err = rsa.VerifyPSS(public, h.id, digest, r.signature, &rsa.PSSOptions{SaltLength: rsa.PSSSaltLengthEqualsHash})
	}
	if err == nil {
		return "ok"
	}
	return err.Error()
}

func saltOf(source *rand.Rand, length int) []byte {
	salt := make([]byte, length)
	for i := range salt {
		salt[i] = byte(source.IntN(256))
	}
	return salt
}

func pssBelowModulus(source *rand.Rand, k key, h hashChoice, saltLength int, plant pssPlant) []byte {
	digest := digestOf(h, []byte(message))
	for {
		em := pssEncoded(k, h, digest, saltOf(source, saltLength), plant)
		if octetLength(k.n) > len(em) {
			em = append([]byte{0}, em...)
		}
		if new(big.Int).SetBytes(em).Cmp(k.n) < 0 {
			return em
		}
	}
}

func main() {
	source := rand.New(rand.NewPCG(0x5a6f6e74616e, 0x5336))
	main1024 := seededKey("k1024", source, 1024)
	odd1025 := seededKey("k1025", source, 1025)
	odd1031 := seededKey("k1031", source, 1031)
	valid := pssPlant{trailer: 0xbc}
	suffixOf := func(name string) []byte {
		prefix, _ := hex.DecodeString(digestInfoPrefixes[name])
		return append(prefix, digestOf(hashes[name], []byte(message))...)
	}
	untouched := func([]byte) {}
	var rows []row
	for _, e := range exponents {
		em := pkcs1Encoded(main1024, suffixOf("sha256"), untouched)
		rows = append(rows, row{fmt.Sprintf("pkcs1-e%d", e), "pkcs1", "sha256", main1024, e, signed(main1024, e, em)})
	}
	for _, name := range []string{"sha384", "sha512"} {
		em := pkcs1Encoded(main1024, suffixOf(name), untouched)
		rows = append(rows, row{"pkcs1-" + name, "pkcs1", name, main1024, 65537, signed(main1024, 65537, em)})
	}
	withoutNull, _ := hex.DecodeString("302f300b0609608648016503040201" + "0420")
	withoutNull = append(withoutNull, digestOf(hashes["sha256"], []byte(message))...)
	longForm, _ := hex.DecodeString("308131300d060960864801650304020105000420")
	longForm = append(longForm, digestOf(hashes["sha256"], []byte(message))...)
	planted := []struct {
		label   string
		suffix  []byte
		padding func([]byte)
	}{
		{"pkcs1-digestinfo-without-null", withoutNull, untouched},
		{"pkcs1-digestinfo-long-form-length", longForm, untouched},
		{"pkcs1-padding-octet-fe", suffixOf("sha256"), func(em []byte) { em[20] = 0xfe }},
		{"pkcs1-padding-block-type-2", suffixOf("sha256"), func(em []byte) { em[1] = 2 }},
	}
	for _, p := range planted {
		em := pkcs1Encoded(main1024, p.suffix, p.padding)
		rows = append(rows, row{p.label, "pkcs1", "sha256", main1024, 65537, signed(main1024, 65537, em)})
	}
	pss := func(label string, k key, hashName string, e int64, saltLength int, plant pssPlant) {
		em := pssBelowModulus(source, k, hashes[hashName], saltLength, plant)
		rows = append(rows, row{label, "pss", hashName, k, e, signed(k, e, em)})
	}
	pss("pss-salt32", main1024, "sha256", 65537, 32, valid)
	pss("pss-salt0", main1024, "sha256", 65537, 0, valid)
	pss("pss-salt20", main1024, "sha256", 65537, 20, valid)
	pss("pss-salt33", main1024, "sha256", 65537, 33, valid)
	pss("pss-e9223372036854775807", main1024, "sha256", 1<<63-1, 32, valid)
	pss("pss-e2147483649", main1024, "sha256", 1<<31+1, 32, valid)
	pss("pss-sha384", main1024, "sha384", 65537, 48, valid)
	pss("pss-sha512-em-too-short", main1024, "sha512", 65537, 0, valid)
	pss("pss-trailer-bd", main1024, "sha256", 65537, 32, pssPlant{trailer: 0xbd})
	pss("pss-separator-one-early", main1024, "sha256", 65537, 32, pssPlant{trailer: 0xbc, separator: -1})
	pss("pss-separator-one-late", main1024, "sha256", 65537, 32, pssPlant{trailer: 0xbc, separator: 1})
	pss("pss-separator-octet-02", main1024, "sha256", 65537, 32, pssPlant{trailer: 0xbc, marker: 2})
	pss("pss-padding-octet-nonzero", main1024, "sha256", 65537, 32, pssPlant{trailer: 0xbc, padding: true})
	for _, k := range []key{odd1025, odd1031} {
		em := pkcs1Encoded(k, suffixOf("sha256"), untouched)
		rows = append(rows, row{"pkcs1-" + k.name, "pkcs1", "sha256", k, 65537, signed(k, 65537, em)})
		pss("pss-"+k.name, k, "sha256", 65537, 32, valid)
		pss("pss-"+k.name+"-sha384", k, "sha384", 3, 48, valid)
	}
	pss("pss-k1031-unused-top-bit-set", odd1031, "sha256", 65537, 32, pssPlant{trailer: 0xbc, topBits: 0x40})
	leading := pssBelowModulus(source, odd1025, hashes["sha256"], 32, valid)
	leading[0] = 1
	for new(big.Int).SetBytes(leading).Cmp(odd1025.n) >= 0 {
		leading = pssBelowModulus(source, odd1025, hashes["sha256"], 32, valid)
		leading[0] = 1
	}
	rows = append(rows, row{"pss-k1025-leading-octet-01", "pss", "sha256", odd1025, 65537, signed(odd1025, 65537, leading)})

	var lines []string
	for _, k := range []key{main1024, odd1025, odd1031} {
		lines = append(lines, fmt.Sprintf("key %s %x", k.name, k.n.Bytes()))
	}
	for _, r := range rows {
		lines = append(lines, fmt.Sprintf("%s %s %s %s %d %x %s", r.label, r.scheme, r.hash, r.key.name, r.exponent, r.signature, goVerdict(r)))
	}
	fmt.Println("fn contract_rows() -> List[Str] {")
	fmt.Println("    [")
	for _, line := range lines {
		fmt.Printf("        %q,\n", line)
	}
	fmt.Println("    ]")
	fmt.Println("}")
}
