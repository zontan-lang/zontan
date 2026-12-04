package main

import (
	"bufio"
	"bytes"
	"compress/flate"
	"compress/gzip"
	"compress/zlib"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"fmt"
	"io"
	"os"
)

const (
	rawKind  = 0
	zlibKind = 1
	gzipKind = 2
)

var kindNames = []string{"raw", "zlib", "gzip"}

func fuzzWord(seed, index uint64) uint64 {
	z := seed*0xbf58476d1ce4e5b9 + (index+1)*0x9e3779b97f4a7c15
	z = (z ^ z>>30) * 0xbf58476d1ce4e5b9
	z = (z ^ z>>27) * 0x94d049bb133111eb
	return z ^ z>>31
}

type sweepCase struct {
	kind   int
	stream []byte
	about  string
}

var vocabulary = []string{"the ", "deflate ", "stream ", "block ", "code ", "length ", "distance ", "a", "\n", "{\"id\": ", "}, ", "0", "1", "    "}

func generatedInput(seed uint64) []byte {
	edges := []int{0, 1, 2, 3, 4, 257, 258, 259, 260, 32767, 32768, 32769, 65535, 65536}
	word := fuzzWord(seed, 0)
	length := int(word >> 16 % 4000)
	if word&3 == 0 {
		length = edges[(word>>2)%uint64(len(edges))]
	}
	out := make([]byte, 0, length)
	for i := uint64(1); len(out) < length; i++ {
		w := fuzzWord(seed, i)
		switch seed % 5 {
		case 0:
			out = append(out, byte(w))
		case 1:
			out = append(out, vocabulary[w%uint64(len(vocabulary))]...)
		case 2:
			out = append(out, bytes.Repeat([]byte{byte(w >> 8 % 3)}, int(w>>16%300))...)
		case 3:
			if w%4 == 0 {
				out = append(out, byte(w>>8))
			} else {
				out = append(out, vocabulary[w>>8%uint64(len(vocabulary))]...)
			}
		default:
			out = append(out, byte('a'+w%4))
		}
	}
	return out[:length]
}

func compressed(kind, level int, input []byte, name string) []byte {
	var buf bytes.Buffer
	var w io.WriteCloser
	var err error
	switch kind {
	case rawKind:
		w, err = flate.NewWriter(&buf, level)
	case zlibKind:
		w, err = zlib.NewWriterLevel(&buf, level)
	default:
		var g *gzip.Writer
		g, err = gzip.NewWriterLevel(&buf, level)
		if err == nil {
			g.Name = name
			w = g
		}
	}
	if err != nil {
		panic(err)
	}
	if _, err := w.Write(input); err != nil {
		panic(err)
	}
	if err := w.Close(); err != nil {
		panic(err)
	}
	return buf.Bytes()
}

func allZero(b []byte) bool {
	for _, x := range b {
		if x != 0 {
			return false
		}
	}
	return true
}

func reservedFlagsSet(member []byte) bool {
	return len(member) > 3 && member[3]&0xe0 != 0
}

func goDecoded(kind int, stream []byte) ([]byte, bool) {
	r := bytes.NewReader(stream)
	switch kind {
	case rawKind:
		out, err := io.ReadAll(flate.NewReader(r))
		return out, err == nil && r.Len() == 0
	case zlibKind:
		z, err := zlib.NewReader(r)
		if err != nil {
			return nil, false
		}
		out, err := io.ReadAll(z)
		return out, err == nil && r.Len() == 0
	}
	var all []byte
	for {
		if reservedFlagsSet(stream[len(stream)-r.Len():]) {
			return nil, false
		}
		z, err := gzip.NewReader(r)
		if err != nil {
			return nil, false
		}
		z.Multistream(false)
		out, err := io.ReadAll(z)
		if err != nil {
			return nil, false
		}
		all = append(all, out...)
		rest := stream[len(stream)-r.Len():]
		if allZero(rest) {
			return all, true
		}
	}
}

func verdictLine(kind int, stream []byte) string {
	out, ok := goDecoded(kind, stream)
	if !ok {
		return "err"
	}
	sum := sha256.Sum256(out)
	return "ok " + hex.EncodeToString(sum[:])
}

type bitWriter struct {
	out   []byte
	acc   uint64
	count uint
}

func (w *bitWriter) bits(value uint64, n uint) {
	w.acc |= value << w.count
	w.count += n
	for w.count >= 8 {
		w.out = append(w.out, byte(w.acc))
		w.acc >>= 8
		w.count -= 8
	}
}

func (w *bitWriter) bytes() []byte {
	if w.count > 0 {
		return append(w.out, byte(w.acc))
	}
	return w.out
}

func canonicalCodes(lengths []int) []uint64 {
	var counts [16]int
	for _, l := range lengths {
		counts[l]++
	}
	counts[0] = 0
	var next [16]uint64
	code := uint64(0)
	for bits := 1; bits < 16; bits++ {
		code = (code + uint64(counts[bits-1])) << 1
		next[bits] = code
	}
	codes := make([]uint64, len(lengths))
	for i, l := range lengths {
		if l != 0 {
			codes[i] = next[l]
			next[l]++
		}
	}
	return codes
}

func reversed(code uint64, length int) uint64 {
	out := uint64(0)
	for i := 0; i < length; i++ {
		out = out<<1 | code>>i&1
	}
	return out
}

type huffman struct {
	lengths []int
	codes   []uint64
}

func newHuffman(lengths []int) huffman {
	return huffman{lengths, canonicalCodes(lengths)}
}

func (h huffman) put(w *bitWriter, symbol int) {
	w.bits(reversed(h.codes[symbol], h.lengths[symbol]), uint(h.lengths[symbol]))
}

var codeLengthOrder = []int{16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15}

func fourBitCodeLengths() []int {
	lengths := make([]int, 19)
	for i := 0; i < 16; i++ {
		lengths[i] = 4
	}
	return lengths
}

type symbol struct {
	code, extra   int
	extraBits     uint
	dist, distBit int
	distExtraBits uint
	isMatch       bool
}

func literal(c int) symbol { return symbol{code: c} }

func match(code, extra int, extraBits uint, dist, distExtra int, distExtraBits uint) symbol {
	return symbol{code: code, extra: extra, extraBits: extraBits, dist: dist, distBit: distExtra, distExtraBits: distExtraBits, isMatch: true}
}

func dynamicBlock(w *bitWriter, final bool, litLengths, distLengths, clLengths []int, symbols []symbol) {
	finalBit := uint64(0)
	if final {
		finalBit = 1
	}
	w.bits(finalBit, 1)
	w.bits(2, 2)
	w.bits(uint64(len(litLengths)-257), 5)
	w.bits(uint64(len(distLengths)-1), 5)
	w.bits(uint64(19-4), 4)
	for _, s := range codeLengthOrder {
		w.bits(uint64(clLengths[s]), 3)
	}
	cl := newHuffman(clLengths)
	for _, l := range append(append([]int{}, litLengths...), distLengths...) {
		cl.put(w, l)
	}
	lit := newHuffman(litLengths)
	dist := newHuffman(distLengths)
	for _, s := range symbols {
		lit.put(w, s.code)
		if s.isMatch {
			w.bits(uint64(s.extra), s.extraBits)
			dist.put(w, s.dist)
			w.bits(uint64(s.distBit), s.distExtraBits)
		}
	}
}

func fixedLengths() []int {
	lengths := make([]int, 288)
	for i := range lengths {
		switch {
		case i < 144:
			lengths[i] = 8
		case i < 256:
			lengths[i] = 9
		case i < 280:
			lengths[i] = 7
		default:
			lengths[i] = 8
		}
	}
	return lengths
}

var fixedLit = newHuffman(fixedLengths())

func fixedBlock(w *bitWriter, final bool, symbols []symbol) {
	finalBit := uint64(0)
	if final {
		finalBit = 1
	}
	w.bits(finalBit, 1)
	w.bits(1, 2)
	for _, s := range symbols {
		fixedLit.put(w, s.code)
		if s.isMatch {
			w.bits(uint64(s.extra), s.extraBits)
			w.bits(reversed(uint64(s.dist), 5), 5)
			w.bits(uint64(s.distBit), s.distExtraBits)
		}
	}
}

func lengthsWith(count int, set map[int]int) []int {
	lengths := make([]int, count)
	for s, l := range set {
		lengths[s] = l
	}
	return lengths
}

func dynamicStream(litLengths, distLengths, clLengths []int, symbols []symbol) []byte {
	w := &bitWriter{}
	dynamicBlock(w, true, litLengths, distLengths, clLengths, symbols)
	return w.bytes()
}

func fixedStream(symbols []symbol) []byte {
	w := &bitWriter{}
	fixedBlock(w, true, symbols)
	return w.bytes()
}

func gzipMember(raw, data []byte) []byte {
	out := []byte{0x1f, 0x8b, 8, 0, 0, 0, 0, 0, 0, 255}
	out = append(out, raw...)
	out = binary.LittleEndian.AppendUint32(out, crc32IEEE(data))
	return binary.LittleEndian.AppendUint32(out, uint32(len(data)))
}

func crc32IEEE(data []byte) uint32 {
	crc := ^uint32(0)
	for _, b := range data {
		crc ^= uint32(b)
		for i := 0; i < 8; i++ {
			crc = crc>>1 ^ 0xedb88320&-(crc&1)
		}
	}
	return ^crc
}

func pinnedCases() []sweepCase {
	end := literal(256)
	a := literal('a')
	four := fourBitCodeLengths()
	lit2 := lengthsWith(257, map[int]int{'a': 1, 256: 1})
	dist1 := lengthsWith(1, map[int]int{0: 1})
	litMatch := lengthsWith(258, map[int]int{'a': 1, 256: 2, 257: 2})
	cases := []sweepCase{
		{rawKind, dynamicStream(lengthsWith(257, map[int]int{'a': 2, 256: 2}), dist1, four, []symbol{a, end}), "incomplete literal/length code (two codes of length 2)"},
		{rawKind, dynamicStream(lengthsWith(257, map[int]int{256: 1}), dist1, four, []symbol{end}), "literal/length code holding only end-of-block, length 1"},
		{rawKind, dynamicStream(lengthsWith(257, map[int]int{256: 2}), dist1, four, []symbol{end}), "literal/length code holding only end-of-block, length 2"},
		{rawKind, dynamicStream(lengthsWith(257, map[int]int{'a': 1}), dist1, four, []symbol{a, a}), "literal/length code with no end-of-block"},
		{rawKind, dynamicStream(lengthsWith(257, map[int]int{'a': 1, 'b': 1, 256: 1}), dist1, four, []symbol{end}), "over-subscribed literal/length code"},
		{rawKind, dynamicStream(lit2, lengthsWith(1, nil), four, []symbol{a, end}), "no distance codes, no matches"},
		{rawKind, dynamicStream(litMatch, lengthsWith(1, nil), four, []symbol{a, match(257, 0, 0, 0, 0, 0), end}), "no distance codes, a match"},
		{rawKind, dynamicStream(litMatch, dist1, four, []symbol{a, match(257, 0, 0, 0, 0, 0), end}), "one distance code of length 1, a match"},
		{rawKind, dynamicStream(litMatch, lengthsWith(1, map[int]int{0: 2}), four, []symbol{a, match(257, 0, 0, 0, 0, 0), end}), "one distance code of length 2, a match"},
		{rawKind, dynamicStream(litMatch, lengthsWith(2, map[int]int{0: 1, 1: 2}), four, []symbol{a, match(257, 0, 0, 0, 0, 0), end}), "incomplete distance code (lengths 1 and 2)"},
		{rawKind, dynamicStream(litMatch, lengthsWith(3, map[int]int{0: 1, 1: 1, 2: 1}), four, []symbol{a, end}), "over-subscribed distance code"},
		{rawKind, dynamicStream(lit2, dist1, lengthsWith(19, map[int]int{0: 1, 1: 1}), []symbol{a, end}), "complete code-length code of two symbols"},
		{rawKind, dynamicStream(lit2, dist1, lengthsWith(19, map[int]int{0: 2, 1: 2, 2: 2}), []symbol{a, end}), "incomplete code-length code (three codes of length 2)"},
		{rawKind, dynamicStream(lit2, dist1, lengthsWith(19, map[int]int{1: 1}), []symbol{}), "code-length code of one symbol (stream cut short)"},
		{rawKind, fixedStream([]symbol{a, match(284, 31, 5, 0, 0, 0), end}), "length symbol 284 with extra bits 31 (258 by arithmetic)"},
		{rawKind, fixedStream([]symbol{a, match(284, 30, 5, 0, 0, 0), end}), "length symbol 284 with extra bits 30 (257)"},
		{rawKind, fixedStream([]symbol{a, match(285, 0, 0, 0, 0, 0), end}), "length symbol 285 (258)"},
		{rawKind, fixedStream([]symbol{a, literal(286), end}), "literal/length symbol 286 in a fixed block"},
		{rawKind, fixedStream([]symbol{a, literal(287), end}), "literal/length symbol 287 in a fixed block"},
		{rawKind, fixedStream([]symbol{a, match(257, 0, 0, 30, 0, 0), end}), "distance symbol 30 in a fixed block"},
		{rawKind, fixedStream([]symbol{a, match(257, 0, 0, 31, 0, 0), end}), "distance symbol 31 in a fixed block"},
		{rawKind, fixedStream([]symbol{a, match(257, 0, 0, 1, 0, 0), end}), "distance 2 after one byte"},
		{rawKind, fixedStream([]symbol{match(257, 0, 0, 0, 0, 0), end}), "a match before any output"},
		{rawKind, []byte{0x07, 0x00}, "block type 3"},
		{rawKind, []byte{0x01, 0x00, 0x00, 0xff, 0xff}, "empty stored block"},
		{rawKind, []byte{0x01, 0x05, 0x00, 0xfa, 0xff, 'x'}, "stored block length past the end"},
		{rawKind, []byte{0x01, 0x01, 0x00, 0xfe, 0xff, 'x'}, "stored block length and complement match"},
		{rawKind, []byte{0x01, 0x01, 0x00, 0xff, 0xff, 'x'}, "stored block length does not match its complement"},
		{rawKind, []byte{}, "empty raw stream"},
		{zlibKind, []byte{}, "empty zlib stream"},
		{gzipKind, []byte{}, "empty gzip stream"},
		{gzipKind, []byte{0, 0}, "gzip stream of two zero bytes"},
	}
	w := &bitWriter{}
	for i := 0; i < 100000; i++ {
		fixedBlock(w, false, []symbol{end})
	}
	fixedBlock(w, true, []symbol{a, end})
	cases = append(cases, sweepCase{rawKind, w.bytes(), "100,000 empty fixed blocks"})

	first := gzipMember(fixedStream([]symbol{literal('h'), literal('i'), end}), []byte("hi"))
	second := gzipMember(fixedStream([]symbol{match(257, 0, 0, 0, 0, 0), end}), []byte("iii"))
	cases = append(cases, sweepCase{gzipKind, append(append([]byte{}, first...), second...), "second gzip member's match reaches into the first"})
	cases = append(cases, sweepCase{gzipKind, append(append([]byte{}, first...), first...), "two gzip members"})
	cases = append(cases, sweepCase{gzipKind, append(append([]byte{}, first...), 0, 0, 0), "gzip member, zero padding"})
	cases = append(cases, sweepCase{gzipKind, append(append([]byte{}, first...), 0, 'x'), "gzip member, padding then garbage"})

	header := func(flags byte, extra ...byte) []byte {
		raw := fixedStream([]symbol{literal('h'), literal('i'), end})
		m := append([]byte{0x1f, 0x8b, 8, flags, 0, 0, 0, 0, 0, 255}, extra...)
		m = append(m, raw...)
		m = binary.LittleEndian.AppendUint32(m, crc32IEEE([]byte("hi")))
		return binary.LittleEndian.AppendUint32(m, 2)
	}
	for bit := 5; bit < 8; bit++ {
		cases = append(cases, sweepCase{gzipKind, header(1 << bit), fmt.Sprintf("gzip reserved flag bit %d", bit)})
	}
	cases = append(cases, sweepCase{gzipKind, header(4, 3, 0, 'a', 'b', 'c'), "gzip FEXTRA"})
	cases = append(cases, sweepCase{gzipKind, header(4, 200, 0, 'a'), "gzip FEXTRA longer than the data"})
	cases = append(cases, sweepCase{gzipKind, header(8, 'n', 0), "gzip FNAME"})
	cases = append(cases, sweepCase{gzipKind, header(16, 'c', 0), "gzip FCOMMENT"})
	hcrc := crc32IEEE([]byte{0x1f, 0x8b, 8, 2, 0, 0, 0, 0, 0, 255})
	cases = append(cases, sweepCase{gzipKind, header(2, byte(hcrc), byte(hcrc>>8)), "gzip FHCRC right"})
	cases = append(cases, sweepCase{gzipKind, header(2, byte(hcrc)+1, byte(hcrc>>8)), "gzip FHCRC wrong"})
	cases = append(cases, sweepCase{gzipKind, []byte{0x1f, 0x8b, 7, 0, 0, 0, 0, 0, 0, 255, 3, 0, 0, 0, 0, 0, 0, 0, 0, 0}, "gzip compression method 7"})

	zlibOf := func(cmf, flg byte, raw []byte, adler uint32) []byte {
		out := append([]byte{cmf, flg}, raw...)
		return binary.BigEndian.AppendUint32(out, adler)
	}
	emptyRaw := []byte{0x03, 0x00}
	for _, cmf := range []byte{0x08, 0x18, 0x48, 0x78, 0x88, 0xf8, 0x77, 0x79} {
		flg := byte(31 - int(cmf)*256%31)
		if flg == 31 {
			flg = 0
		}
		cases = append(cases, sweepCase{zlibKind, zlibOf(cmf, flg, emptyRaw, 1), fmt.Sprintf("zlib CMF %#02x", cmf)})
	}
	cases = append(cases, sweepCase{zlibKind, zlibOf(0x78, 0x9d, emptyRaw, 1), "zlib FCHECK wrong"})
	cases = append(cases, sweepCase{zlibKind, zlibOf(0x78, 0xbb, emptyRaw, 1), "zlib FDICT"})
	cases = append(cases, sweepCase{zlibKind, zlibOf(0x78, 0x9c, emptyRaw, 2), "zlib Adler-32 wrong"})
	cases = append(cases, sweepCase{zlibKind, append(zlibOf(0x78, 0x9c, emptyRaw, 1), 0), "zlib trailing byte"})
	cases = append(cases, sweepCase{rawKind, append(append([]byte{}, emptyRaw...), 0), "raw trailing byte"})
	return cases
}

func baseCases() []sweepCase {
	var cases []sweepCase
	for seed := uint64(0); seed < 60; seed++ {
		input := generatedInput(seed)
		for level := -2; level <= 9; level++ {
			for kind := rawKind; kind <= gzipKind; kind++ {
				name := ""
				if seed%7 == 0 {
					name = fmt.Sprintf("input-%d.txt", seed)
				}
				stream := compressed(kind, level, input, name)
				if out, ok := goDecoded(kind, stream); !ok || !bytes.Equal(out, input) {
					panic(fmt.Sprintf("Go does not round-trip seed %d level %d %s", seed, level, kindNames[kind]))
				}
				cases = append(cases, sweepCase{kind, stream, fmt.Sprintf("input %d (%d bytes) at level %d", seed, len(input), level)})
			}
		}
		if seed%3 == 0 {
			members := append(compressed(gzipKind, 6, input, ""), compressed(gzipKind, 1, input[:len(input)/2], "half")...)
			cases = append(cases, sweepCase{gzipKind, members, fmt.Sprintf("input %d and its first half, two gzip members", seed)})
		}
	}
	return cases
}

func mutated(stream []byte, seed, index uint64) ([]byte, string) {
	w := fuzzWord(seed, index*8)
	at := func(k uint64, n int) int { return int(fuzzWord(seed, index*8+k) % uint64(n)) }
	out := append([]byte{}, stream...)
	switch w % 6 {
	case 0, 1:
		flips := int(w>>8%3) + 1
		desc := "flip bits"
		for i := 0; i < flips; i++ {
			bit := at(uint64(i+1), len(out)*8)
			out[bit/8] ^= 1 << (bit % 8)
			desc += fmt.Sprintf(" %d", bit)
		}
		return out, desc
	case 2:
		n := at(1, len(out))
		return out[:n], fmt.Sprintf("truncate to %d", n)
	case 3:
		p := at(1, len(out)+1)
		count := int(w>>8%4) + 1
		insert := make([]byte, count)
		for i := range insert {
			insert[i] = byte(fuzzWord(seed, index*8+2+uint64(i)))
		}
		return append(append(append([]byte{}, out[:p]...), insert...), out[p:]...), fmt.Sprintf("insert %x at %d", insert, p)
	case 4:
		p := at(1, len(out))
		out[p] = byte(fuzzWord(seed, index*8+2))
		return out, fmt.Sprintf("set byte %d to %d", p, out[p])
	default:
		p := at(1, len(out))
		return append(out[:p:p], out[p+1:]...), fmt.Sprintf("delete byte %d", p)
	}
}

func encodeInputs() [][]byte {
	var inputs [][]byte
	for seed := uint64(0); seed < 60; seed++ {
		inputs = append(inputs, generatedInput(seed))
	}
	for mode := uint64(0); mode < 5; mode++ {
		var big []byte
		for seed := mode; len(big) < 300000; seed += 5 {
			big = append(big, generatedInput(seed)...)
		}
		inputs = append(inputs, big)
	}
	return inputs
}

func writeInputs(path string) {
	var out []byte
	for _, input := range encodeInputs() {
		out = binary.LittleEndian.AppendUint32(out, uint32(len(input)))
		out = append(out, input...)
	}
	if err := os.WriteFile(path, out, 0o644); err != nil {
		panic(err)
	}
}

func checkEncodings(path string) bool {
	packed, err := os.ReadFile(path)
	if err != nil {
		panic(err)
	}
	pos, streams, failures := 0, 0, 0
	for i, input := range encodeInputs() {
		for level := 0; level <= 9; level++ {
			for kind := rawKind; kind <= gzipKind; kind++ {
				if pos+4 > len(packed) {
					fmt.Printf("encode sweep: packed file ends before input %d level %d %s\n", i, level, kindNames[kind])
					return false
				}
				length := int(binary.LittleEndian.Uint32(packed[pos:]))
				stream := packed[pos+4 : pos+4+length]
				pos += 4 + length
				streams++
				if out, ok := goDecoded(kind, stream); !ok || !bytes.Equal(out, input) {
					failures++
					if failures <= 20 {
						fmt.Printf("encode sweep: Go does not decode our %s level %d of input %d (%d bytes) to the input\n", kindNames[kind], level, i, len(input))
					}
				}
			}
		}
	}
	if pos != len(packed) {
		fmt.Printf("encode sweep: %d bytes left after the last stream\n", len(packed)-pos)
		return false
	}
	if failures > 0 {
		fmt.Printf("encode sweep: %d of %d streams differ\n", failures, streams)
		return false
	}
	fmt.Printf("encode sweep: Go decodes all %d streams (levels 0-9, raw/zlib/gzip) to their input\n", streams)
	return true
}

func main() {
	if len(os.Args) == 3 && os.Args[1] == "inputs" {
		writeInputs(os.Args[2])
		return
	}
	if len(os.Args) == 3 && os.Args[1] == "check" {
		if !checkEncodings(os.Args[2]) {
			os.Exit(1)
		}
		return
	}
	if len(os.Args) != 4 {
		fmt.Fprintln(os.Stderr, "usage: sweep <cases out> <verdicts out> <descriptions out> | sweep inputs <out> | sweep check <packed>")
		os.Exit(2)
	}
	const mutants = 100000
	cases := append(pinnedCases(), baseCases()...)
	var small []sweepCase
	for _, c := range cases {
		if len(c.stream) > 0 && len(c.stream) <= 8192 {
			small = append(small, c)
		}
	}
	for i := uint64(0); i < mutants; i++ {
		source := small[fuzzWord(7, i*8+7)%uint64(len(small))]
		stream, desc := mutated(source.stream, 7, i)
		cases = append(cases, sweepCase{source.kind, stream, desc + " of " + source.about})
	}
	packed, _ := os.Create(os.Args[1])
	verdicts, _ := os.Create(os.Args[2])
	about, _ := os.Create(os.Args[3])
	p, v, d := bufio.NewWriter(packed), bufio.NewWriter(verdicts), bufio.NewWriter(about)
	for _, c := range cases {
		p.WriteByte(byte(c.kind))
		p.Write(binary.LittleEndian.AppendUint32(nil, uint32(len(c.stream))))
		p.Write(c.stream)
		fmt.Fprintln(v, verdictLine(c.kind, c.stream))
		fmt.Fprintf(d, "%s %s\n", kindNames[c.kind], c.about)
	}
	for _, w := range []*bufio.Writer{p, v, d} {
		if err := w.Flush(); err != nil {
			panic(err)
		}
	}
}
