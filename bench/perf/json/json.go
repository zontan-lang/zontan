package main

import (
	"bufio"
	"fmt"
	"os"
	"sort"
	"strconv"
	"strings"
	"unicode/utf8"
)

const modulus = 1000000007
const letters = "abcdefghijklmnopqrstuvwxyz"

type Value interface{}

type Null struct{}
type Flag bool
type Num int64
type Text string
type Arr []Value
type Obj map[string]Value

type Rng struct {
	state int64
}

func (r *Rng) next(bound int64) int64 {
	r.state = (r.state*1103515245 + 12345) % 2147483648
	return (r.state / 65536) % bound
}

func word(k int64) string {
	var text strings.Builder
	for {
		text.WriteByte(letters[k%26])
		k /= 26
		if k == 0 {
			return text.String()
		}
	}
}

func genValue(depth int64, rng *Rng) Value {
	bound := int64(6)
	if depth == 0 {
		bound = 4
	}
	kind := rng.next(bound)
	switch kind {
	case 0:
		return Num(rng.next(200000) - 100000)
	case 1:
		return Text(word(rng.next(5000)))
	case 2:
		return Flag(rng.next(2) == 0)
	case 3:
		return Null{}
	}
	count := rng.next(4)
	if kind == 4 {
		items := Arr{}
		for i := int64(0); i < count; i++ {
			items = append(items, genValue(depth-1, rng))
		}
		return items
	}
	fields := Obj{}
	for i := int64(0); i < count; i++ {
		key := word(rng.next(40))
		fields[key] = genValue(depth-1, rng)
	}
	return fields
}

func genRecord(id int64, rng *Rng) Value {
	fields := Obj{}
	fields["id"] = Num(id)
	fields["name"] = Text(word(rng.next(100000)))
	tagCount := rng.next(4)
	tags := Arr{}
	for i := int64(0); i < tagCount; i++ {
		tags = append(tags, Text(word(rng.next(30))))
	}
	fields["tags"] = tags
	fields["score"] = Num(rng.next(1000) - 400)
	fields["active"] = Flag(rng.next(3) != 0)
	fields["meta"] = genValue(3, rng)
	return fields
}

func sortedKeys(fields Obj) []string {
	keys := make([]string, 0, len(fields))
	for k := range fields {
		keys = append(keys, k)
	}
	sort.Strings(keys)
	return keys
}

func render(v Value, out *strings.Builder) {
	switch v := v.(type) {
	case Null:
		out.WriteString("null")
	case Flag:
		if v {
			out.WriteString("true")
		} else {
			out.WriteString("false")
		}
	case Num:
		out.WriteString(strconv.FormatInt(int64(v), 10))
	case Text:
		out.WriteByte('"')
		out.WriteString(string(v))
		out.WriteByte('"')
	case Arr:
		out.WriteByte('[')
		for i, x := range v {
			if i > 0 {
				out.WriteByte(',')
			}
			render(x, out)
		}
		out.WriteByte(']')
	case Obj:
		out.WriteByte('{')
		for i, k := range sortedKeys(v) {
			if i > 0 {
				out.WriteByte(',')
			}
			out.WriteByte('"')
			out.WriteString(k)
			out.WriteString("\":")
			render(v[k], out)
		}
		out.WriteByte('}')
	}
}

type Parser struct {
	text string
	pos  int
}

func (p *Parser) peek() byte {
	if p.pos < len(p.text) {
		return p.text[p.pos]
	}
	return 0
}

func isSpace(c byte) bool {
	return c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\f'
}

func isDigit(c byte) bool {
	return c >= '0' && c <= '9'
}

func (p *Parser) skipSpace() {
	for p.pos < len(p.text) && isSpace(p.text[p.pos]) {
		p.pos++
	}
}

func (p *Parser) expect(c byte) error {
	p.skipSpace()
	if p.peek() != c {
		return fmt.Errorf("expected %c at %d", c, p.pos)
	}
	p.pos++
	return nil
}

func (p *Parser) expectWord(w string) error {
	if !strings.HasPrefix(p.text[p.pos:], w) {
		return fmt.Errorf("expected %s at %d", w, p.pos)
	}
	p.pos += len(w)
	return nil
}

func (p *Parser) parseString() (string, error) {
	if err := p.expect('"'); err != nil {
		return "", err
	}
	start := p.pos
	for p.pos < len(p.text) && p.text[p.pos] != '"' {
		p.pos++
	}
	s := p.text[start:p.pos]
	if err := p.expect('"'); err != nil {
		return "", err
	}
	return s, nil
}

func (p *Parser) parseNumber() (Value, error) {
	start := p.pos
	if p.peek() == '-' {
		p.pos++
	}
	for p.pos < len(p.text) && isDigit(p.text[p.pos]) {
		p.pos++
	}
	digits := p.text[start:p.pos]
	n, err := strconv.ParseInt(digits, 10, 64)
	if err != nil {
		return nil, fmt.Errorf("bad number %s", digits)
	}
	return Num(n), nil
}

func (p *Parser) parseArray() (Value, error) {
	if err := p.expect('['); err != nil {
		return nil, err
	}
	items := Arr{}
	p.skipSpace()
	if p.peek() == ']' {
		p.pos++
		return items, nil
	}
	for {
		item, err := p.parseValue()
		if err != nil {
			return nil, err
		}
		items = append(items, item)
		p.skipSpace()
		if p.peek() == ']' {
			p.pos++
			return items, nil
		}
		if err := p.expect(','); err != nil {
			return nil, err
		}
	}
}

func (p *Parser) parseObject() (Value, error) {
	if err := p.expect('{'); err != nil {
		return nil, err
	}
	fields := Obj{}
	p.skipSpace()
	if p.peek() == '}' {
		p.pos++
		return fields, nil
	}
	for {
		p.skipSpace()
		key, err := p.parseString()
		if err != nil {
			return nil, err
		}
		if err := p.expect(':'); err != nil {
			return nil, err
		}
		value, err := p.parseValue()
		if err != nil {
			return nil, err
		}
		fields[key] = value
		p.skipSpace()
		if p.peek() == '}' {
			p.pos++
			return fields, nil
		}
		if err := p.expect(','); err != nil {
			return nil, err
		}
	}
}

func (p *Parser) parseValue() (Value, error) {
	p.skipSpace()
	switch c := p.peek(); {
	case c == '{':
		return p.parseObject()
	case c == '[':
		return p.parseArray()
	case c == '"':
		s, err := p.parseString()
		if err != nil {
			return nil, err
		}
		return Text(s), nil
	case c == 't':
		return Flag(true), p.expectWord("true")
	case c == 'f':
		return Flag(false), p.expectWord("false")
	case c == 'n':
		return Null{}, p.expectWord("null")
	case c == '-' || isDigit(c):
		return p.parseNumber()
	default:
		return nil, fmt.Errorf("unexpected %c at %d", c, p.pos)
	}
}

type Stats struct {
	nodes     int64
	numberSum int64
	keyChars  int64
}

func tally(v Value, s *Stats) {
	s.nodes++
	switch v := v.(type) {
	case Num:
		s.numberSum = (s.numberSum + int64(v) + 100000) % modulus
	case Arr:
		for _, x := range v {
			tally(x, s)
		}
	case Obj:
		for k, x := range v {
			s.keyChars += int64(utf8.RuneCountInString(k))
			tally(x, s)
		}
	}
}

func groupKey(fields Obj) (string, bool) {
	score, ok := fields["score"].(Num)
	if !ok {
		return "", false
	}
	active, _ := fields["active"].(Flag)
	if score <= 0 || !bool(active) {
		return "", false
	}
	tags, ok := fields["tags"].(Arr)
	if !ok || len(tags) == 0 {
		return "none", true
	}
	first, ok := tags[0].(Text)
	if !ok {
		return "none", true
	}
	return string(first), true
}

func run() error {
	line, _ := bufio.NewReader(os.Stdin).ReadString('\n')
	n, err := strconv.ParseInt(strings.TrimSpace(line), 10, 64)
	if err != nil {
		return err
	}
	rng := &Rng{state: 11}
	records := Arr{}
	for id := int64(0); id < n; id++ {
		records = append(records, genRecord(id, rng))
	}
	var builder strings.Builder
	render(records, &builder)
	text := builder.String()
	p := &Parser{text: text}
	doc, err := p.parseValue()
	if err != nil {
		return err
	}
	var againBuilder strings.Builder
	render(doc, &againBuilder)
	again := againBuilder.String()
	stats := &Stats{}
	tally(doc, stats)
	groups := map[string]int64{}
	items, ok := doc.(Arr)
	if !ok {
		return fmt.Errorf("document is not an array")
	}
	for _, item := range items {
		if fields, ok := item.(Obj); ok {
			if key, ok := groupKey(fields); ok {
				groups[key]++
			}
		}
	}
	names := make([]string, 0, len(groups))
	for k := range groups {
		names = append(names, k)
	}
	sort.Strings(names)
	bestTag := ""
	bestCount := int64(0)
	for _, k := range names {
		if groups[k] > bestCount {
			bestTag = k
			bestCount = groups[k]
		}
	}
	out := bufio.NewWriter(os.Stdout)
	defer out.Flush()
	fmt.Fprintln(out, len(text), again == text, stats.nodes, stats.numberSum, stats.keyChars, len(groups), bestTag, bestCount)
	return nil
}

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
