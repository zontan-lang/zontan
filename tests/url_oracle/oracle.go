package main

import (
	"bufio"
	"encoding/hex"
	"fmt"
	"math/rand/v2"
	"net/url"
	"os"
	"sort"
	"strings"
	"unicode/utf8"
)

const (
	parseCount   = 200000
	resolveCount = 200000
	encodeCount  = 50000
	queryCount   = 50000
	writeCount   = 20000
	shortAlpha   = "a:/?#@[]%."
	shortLongest = 6
)

var shortBases = []string{"http://a/b/c/d;p?q", "https://H.example:8443/x/y/?k=v#f", "http://h"}

var schemes = []string{"http", "https", "HTTP", "HtTpS", "ws", "wss", "ftp", "file", "mailto", "x+y-z.w", "1x", "a b"}
var users = []string{"u", "u:p", "a@b", "", "u%40x", "é", "u:p@q"}
var hosts = []string{"example.com", "Example.COM", "h", "127.0.0.1", "[::1]", "[::1]", "[fe80::1%25en0]", "[::1", "::1]", "café.example", "a%41", "a!b", "_x", "", "xn--caf-dma.example", "a b", "h\\x", "[g::1]", "a.b-c_d"}
var ports = []string{"", "80", "8443", "65535", "65536", "+1", "x", "0", "099999", "8080"}
var segments = []string{"a", "b.c", ".", "..", "", "a b", "é", "%zz", "%41", "%2F", "x:y", ";p", "[x]", "\\", "%C3%A9", "~u"}
var queries = []string{"", "a=1&b=2", "q=caf%C3%A9+au+lait", "a b", "é", "x=%zz", "?", "a=1;b=2", "a=/x?y"}
var fragments = []string{"", "top", "a b", "%zz", "é", "#", "s/../x", "%41"}
var delimiters = []byte("@:/?#[]\\%")
var blanks = []string{" ", "\t"}

var queryWords = []string{"a", "b", "", "q", "caf%C3%A9", "caf%c3%a9", "+", "a+b", "%20", "%zz", "%ff", "%", "x=y", "é", "a b", "~", "%2B", "%26", "%3D", ";"}
var textPieces = []string{"a", "Z", "0", "-", ".", "_", "~", " ", "+", "%", "&", "=", "/", "?", "#", "é", "日", "%41", "%c3%a9", "%zz", "%ff", "\t", "\\", "!", "*", "'", "(", ")"}

func pick(r *rand.Rand, list []string) string { return list[r.IntN(len(list))] }

func escapeField(s string) string {
	s = strings.ReplaceAll(s, "\\", "\\\\")
	s = strings.ReplaceAll(s, "\t", "\\t")
	s = strings.ReplaceAll(s, "\n", "\\n")
	return strings.ReplaceAll(s, "\r", "\\r")
}

func line(out *bufio.Writer, fields ...string) {
	for i, field := range fields {
		if i > 0 {
			out.WriteString("\t")
		}
		out.WriteString(escapeField(field))
	}
	out.WriteString("\n")
}

func flag(b bool) string {
	if b {
		return "true"
	}
	return "false"
}

func spaceAndHighEncoded(s string) string {
	var b strings.Builder
	for i := 0; i < len(s); i++ {
		c := s[i]
		if c == ' ' || c >= 0x80 {
			fmt.Fprintf(&b, "%%%02X", c)
		} else {
			b.WriteByte(c)
		}
	}
	return b.String()
}

func path(r *rand.Rand) string {
	var parts []string
	for n := r.IntN(5); n > 0; n-- {
		parts = append(parts, pick(r, segments))
	}
	return strings.Join(parts, "/")
}

func generated(r *rand.Rand) string {
	var b strings.Builder
	form := r.IntN(10)
	if form < 8 {
		b.WriteString(pick(r, schemes))
		b.WriteString(":")
	}
	if form < 6 || form == 8 {
		b.WriteString("//")
		if r.IntN(5) == 0 {
			b.WriteString(pick(r, users))
			b.WriteString("@")
		}
		b.WriteString(pick(r, hosts))
		if r.IntN(3) == 0 {
			b.WriteString(":")
			b.WriteString(pick(r, ports))
		}
		if p := path(r); p != "" || r.IntN(2) == 0 {
			b.WriteString("/")
			b.WriteString(p)
		}
	} else {
		if r.IntN(2) == 0 {
			b.WriteString("/")
		}
		b.WriteString(path(r))
	}
	if r.IntN(3) == 0 {
		b.WriteString("?")
		b.WriteString(pick(r, queries))
	}
	if r.IntN(4) == 0 {
		b.WriteString("#")
		b.WriteString(pick(r, fragments))
	}
	return b.String()
}

func runeStarts(s string) []int {
	var at []int
	for i := 0; i <= len(s); i++ {
		if i == len(s) || utf8.RuneStart(s[i]) {
			at = append(at, i)
		}
	}
	return at
}

func mutated(r *rand.Rand, s string) string {
	starts := runeStarts(s)
	at := starts[r.IntN(len(starts))]
	switch r.IntN(3) {
	case 0:
		var found []int
		for i := 0; i < len(s); i++ {
			if strings.IndexByte(string(delimiters), s[i]) >= 0 {
				found = append(found, i)
			}
		}
		if len(found) == 0 {
			return s
		}
		from := found[r.IntN(len(found))]
		c := s[from : from+1]
		rest := s[:from] + s[from+1:]
		starts = runeStarts(rest)
		to := starts[r.IntN(len(starts))]
		return rest[:to] + c + rest[to:]
	case 1:
		var found []int
		for i := 0; i < len(s); i++ {
			if strings.IndexByte(string(delimiters), s[i]) >= 0 {
				found = append(found, i)
			}
		}
		if len(found) == 0 {
			return s
		}
		from := found[r.IntN(len(found))]
		return s[:from] + s[from:from+1] + s[from:]
	default:
		return s[:at] + pick(r, blanks) + s[at:]
	}
}

func corpusURL(r *rand.Rand) string {
	s := generated(r)
	for n := r.IntN(3); n > 0 && r.IntN(2) == 0; n-- {
		s = mutated(r, s)
	}
	return s
}

func parts(u *url.URL) []string {
	host := u.Hostname()
	bracketed := strings.HasPrefix(u.Host, "[")
	return []string{
		u.Scheme,
		spaceAndHighEncoded(u.Opaque),
		flag(u.User != nil),
		strings.ToLower(host),
		flag(host != strings.ToLower(host)),
		flag(bracketed),
		u.Port(),
		u.EscapedPath(),
		hex.EncodeToString([]byte(u.Path)),
		spaceAndHighEncoded(u.RawQuery),
		u.EscapedFragment(),
		hex.EncodeToString([]byte(u.Fragment)),
	}
}

func parseLine(out *bufio.Writer, text string) {
	u, err := url.Parse(text)
	if err != nil {
		line(out, "p", text, "false", err.Error())
		return
	}
	line(out, append([]string{"p", text, "true"}, parts(u)...)...)
}

func resolveLine(out *bufio.Writer, base, ref string) {
	b, err := url.Parse(base)
	if err != nil {
		line(out, "r", base, ref, "false", "base: "+err.Error())
		return
	}
	rel, err := url.Parse(ref)
	if err != nil {
		line(out, "r", base, ref, "false", "reference: "+err.Error())
		return
	}
	line(out, append([]string{"r", base, ref, "true"}, parts(b.ResolveReference(rel))...)...)
}

func shortRefs() []string {
	all := []string{""}
	layer := []string{""}
	for size := 1; size <= shortLongest; size++ {
		var next []string
		for _, text := range layer {
			for _, c := range shortAlpha {
				next = append(next, text+string(c))
			}
		}
		all = append(all, next...)
		layer = next
	}
	return all
}

func text(r *rand.Rand) string {
	var b strings.Builder
	for n := r.IntN(12); n > 0; n-- {
		b.WriteString(pick(r, textPieces))
	}
	return b.String()
}

func encodeLine(out *bufio.Writer, s string) {
	decoded, err := url.PathUnescape(s)
	fields := []string{"e", s, strings.ReplaceAll(url.QueryEscape(s), "+", "%20"), flag(err == nil), hex.EncodeToString([]byte(decoded))}
	line(out, fields...)
}

func query(r *rand.Rand) string {
	var pieces []string
	for n := r.IntN(6); n > 0; n-- {
		switch r.IntN(4) {
		case 0:
			pieces = append(pieces, pick(r, queryWords))
		default:
			pieces = append(pieces, pick(r, queryWords)+"="+pick(r, queryWords))
		}
	}
	return strings.Join(pieces, "&")
}

func grouped(values url.Values) string {
	keys := make([]string, 0, len(values))
	for key := range values {
		keys = append(keys, key)
	}
	sort.Strings(keys)
	var groups []string
	for _, key := range keys {
		var hexed []string
		for _, value := range values[key] {
			hexed = append(hexed, hex.EncodeToString([]byte(value)))
		}
		groups = append(groups, hex.EncodeToString([]byte(key))+"="+strings.Join(hexed, ","))
	}
	return strings.Join(groups, ";")
}

func queryLine(out *bufio.Writer, q string) {
	values, err := url.ParseQuery(q)
	line(out, "q", q, flag(err == nil), grouped(values))
}

func pairs(r *rand.Rand) []string {
	var list []string
	for n := r.IntN(5); n > 0; n-- {
		list = append(list, text(r), text(r))
	}
	return list
}

func writeLines(seed uint64) [][]string {
	r := rand.New(rand.NewPCG(seed, 5))
	var all [][]string
	for i := 0; i < writeCount; i++ {
		all = append(all, pairs(r))
	}
	return all
}

func readback() {
	expected := writeLines(4)
	in := bufio.NewScanner(os.Stdin)
	in.Buffer(make([]byte, 1<<20), 1<<20)
	seen, failures := 0, 0
	for in.Scan() {
		got, ok := strings.CutPrefix(in.Text(), "w\t")
		if !ok {
			continue
		}
		if seen >= len(expected) {
			failures++
			continue
		}
		want := url.Values{}
		list := expected[seen]
		for i := 0; i+1 < len(list); i += 2 {
			want.Add(list[i], list[i+1])
		}
		values, err := url.ParseQuery(got)
		if err != nil || grouped(values) != grouped(want) {
			if failures < 5 {
				fmt.Printf("readback: ParseQuery(`%s`) differs from the pairs written (%v)\n", got, err)
			}
			failures++
		}
		seen++
	}
	fmt.Printf("readback: %d texts of query_text read by Go's ParseQuery, %d mismatches\n", seen, failures)
	if failures > 0 || seen != len(expected) {
		os.Exit(1)
	}
}

func main() {
	if len(os.Args) > 1 && os.Args[1] == "readback" {
		readback()
		return
	}
	out := bufio.NewWriter(os.Stdout)
	defer out.Flush()
	r := rand.New(rand.NewPCG(1, 5))
	for i := 0; i < parseCount; i++ {
		parseLine(out, corpusURL(r))
	}
	r = rand.New(rand.NewPCG(2, 5))
	for i := 0; i < resolveCount; i++ {
		resolveLine(out, corpusURL(r), corpusURL(r))
	}
	for _, base := range shortBases {
		for _, ref := range shortRefs() {
			resolveLine(out, base, ref)
		}
	}
	r = rand.New(rand.NewPCG(3, 5))
	for i := 0; i < encodeCount; i++ {
		encodeLine(out, text(r))
	}
	for i := 0; i < queryCount; i++ {
		queryLine(out, query(r))
	}
	for _, list := range writeLines(4) {
		line(out, append([]string{"w"}, list...)...)
	}
}
