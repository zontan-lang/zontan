package main

import (
	"fmt"
	"strings"
	"time"
	"unicode/utf8"
)

const characters = 1000000
const passes = 20

var mixedBases = []int{0x61, 0x3B1, 0x430, 0x5D0, 0x915, 0x3042, 0x4E00, 0xAC00, 0x2010, 0x1F600}

func codeFor(kind string, i int) int {
	switch kind {
	case "ascii":
		return 0x61 + i%26
	case "latin":
		if i%4 == 3 {
			return 0xC0 + (i*7)%0x190
		}
		return 0x61 + i%26
	}
	return mixedBases[i%10] + (i*7)%20
}

func textOf(kind string) string {
	var b strings.Builder
	for i := 0; i < characters; i++ {
		b.WriteRune(rune(codeFor(kind, i)))
	}
	return b.String()
}

func decodeSum(s string) int {
	sum := 0
	for i := 0; i < len(s); {
		r, w := utf8.DecodeRuneInString(s[i:])
		sum += int(r)
		i += w
	}
	return sum
}

func main() {
	for _, kind := range []string{"ascii", "latin", "mixed"} {
		text := textOf(kind)
		var best time.Duration
		sum := 0
		for pass := 0; pass < passes; pass++ {
			start := time.Now()
			sum = decodeSum(text)
			spent := time.Since(start)
			if pass == 0 || spent < best {
				best = spent
			}
		}
		fmt.Printf("%s %.2f ms %d\n", kind, float64(best.Nanoseconds())/1e6, sum)
	}
}
