package main

import (
	"bufio"
	"fmt"
	"os"
	"strconv"
	"strings"
)

const letters = "abcdefghijklmnopqrstuvwxyz"
const operators = "+-*/=();"

type Rng struct {
	state int64
}

func (r *Rng) next(bound int64) int64 {
	r.state = (r.state*1103515245 + 12345) % 2147483648
	return (r.state / 65536) % bound
}

func pushWord(text *strings.Builder, k int64) {
	for {
		text.WriteByte(letters[k%26])
		k /= 26
		if k == 0 {
			return
		}
	}
}

func generate(count int) string {
	rng := &Rng{state: 7}
	var text strings.Builder
	for i := 0; i < count; i++ {
		kind := rng.next(4)
		if kind < 2 {
			pushWord(&text, rng.next(3000))
		} else if kind == 2 {
			text.WriteString(strconv.FormatInt(rng.next(100000), 10))
		} else {
			text.WriteByte(operators[rng.next(8)])
		}
		if kind == 2 || rng.next(3) == 0 {
			text.WriteByte(' ')
		}
	}
	return text.String()
}

type Summary struct {
	tokens    []string
	idents    map[string]int64
	numberSum int64
}

func isSpace(c byte) bool {
	return c == ' ' || c == '\t' || c == '\n' || c == '\f' || c == '\r'
}

func isAlpha(c byte) bool {
	return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z')
}

func isDigit(c byte) bool {
	return c >= '0' && c <= '9'
}

func scan(text string) Summary {
	summary := Summary{idents: map[string]int64{}}
	i := 0
	for i < len(text) {
		c := text[i]
		start := i
		if isSpace(c) {
			i++
			continue
		} else if isAlpha(c) {
			for i < len(text) && isAlpha(text[i]) {
				i++
			}
			summary.idents[text[start:i]]++
		} else if isDigit(c) {
			for i < len(text) && isDigit(text[i]) {
				i++
			}
			value, err := strconv.ParseInt(text[start:i], 10, 64)
			if err != nil {
				panic(err)
			}
			summary.numberSum = (summary.numberSum + value) % 1000000007
		} else {
			i++
		}
		summary.tokens = append(summary.tokens, text[start:i])
	}
	return summary
}

func main() {
	line, err := bufio.NewReader(os.Stdin).ReadString('\n')
	if err != nil && line == "" {
		panic(err)
	}
	n, err := strconv.Atoi(strings.TrimSpace(line))
	if err != nil {
		panic(err)
	}
	text := generate(n)
	summary := scan(text)
	var weighted int64
	for k, v := range summary.idents {
		weighted = (weighted + v*int64(len(k))) % 1000000007
	}
	longest := 0
	for _, t := range summary.tokens {
		longest = max(longest, len(t))
	}
	fmt.Println(len(summary.tokens), len(summary.idents), summary.numberSum, weighted, longest)
}
