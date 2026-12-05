package main

import (
	"fmt"
	"os"
	"strconv"
)

const modulus = 1000003
const maxDepth = 8
const rounds = 4

type rng struct {
	state int64
}

type parser struct {
	src []byte
	pos int
}

func (r *rng) next(bound int64) int64 {
	r.state = (r.state*1103515245 + 12345) % 2147483648
	return (r.state / 65536) % bound
}

func generate(depth int, r *rng, out []byte) []byte {
	kind := r.next(5)
	if depth == 0 || kind < 2 {
		return strconv.AppendInt(out, r.next(10000), 10)
	}
	if kind == 4 {
		out = append(out, '(')
		out = generate(depth-1, r, out)
		return append(out, ')')
	}
	out = generate(depth-1, r, out)
	spaced := r.next(2) == 0
	var operator byte
	switch r.next(3) {
	case 0:
		operator = '+'
	case 1:
		operator = '-'
	default:
		operator = '*'
	}
	if spaced {
		out = append(out, ' ', operator, ' ')
	} else {
		out = append(out, operator)
	}
	return generate(depth-1, r, out)
}

func source(statements int64) []byte {
	r := &rng{state: 7}
	out := []byte{}
	for i := int64(0); i < statements; i++ {
		out = generate(maxDepth, r, out)
		out = append(out, ';')
	}
	return out
}

func (p *parser) skipSpaces() {
	for p.pos < len(p.src) && p.src[p.pos] == ' ' {
		p.pos++
	}
}

func (p *parser) parseNumber() int64 {
	var value int64
	for p.pos < len(p.src) && p.src[p.pos] >= '0' && p.src[p.pos] <= '9' {
		value = value*10 + int64(p.src[p.pos]-'0')
		p.pos++
	}
	return value
}

func (p *parser) parseFactor() int64 {
	p.skipSpaces()
	if p.src[p.pos] == '(' {
		p.pos++
		value := p.parseSum()
		p.skipSpaces()
		p.pos++
		return value
	}
	return p.parseNumber()
}

func (p *parser) parseProduct() int64 {
	value := p.parseFactor()
	p.skipSpaces()
	for p.src[p.pos] == '*' {
		p.pos++
		value = value * p.parseFactor() % modulus
		p.skipSpaces()
	}
	return value
}

func (p *parser) parseSum() int64 {
	value := p.parseProduct()
	for p.src[p.pos] == '+' || p.src[p.pos] == '-' {
		plus := p.src[p.pos] == '+'
		p.pos++
		right := p.parseProduct()
		if plus {
			value = (value + right) % modulus
		} else {
			value = (value + modulus - right) % modulus
		}
	}
	return value
}

func parseAll(src []byte) (int64, int64) {
	p := &parser{src: src}
	var checksum, count int64
	for p.pos < len(p.src) {
		value := p.parseSum()
		p.pos++
		checksum = (checksum*31 + value) % modulus
		count++
	}
	return checksum, count
}

func main() {
	var n int64
	fmt.Fscan(os.Stdin, &n)
	src := source(n)
	var checksum, count int64
	for i := 0; i < rounds; i++ {
		roundChecksum, roundCount := parseAll(src)
		checksum = (checksum*31 + roundChecksum) % modulus
		count += roundCount
	}
	fmt.Printf("bytes %d\n", len(src))
	fmt.Printf("statements %d\n", count)
	fmt.Printf("checksum %d\n", checksum)
}
