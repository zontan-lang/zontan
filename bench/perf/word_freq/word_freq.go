package main

import (
	"bufio"
	"fmt"
	"os"
	"slices"
	"strconv"
	"strings"
)

const letters = "abcdefghijklmnopqrstuvwxyz"

func wordFor(k uint64) string {
	var word []byte
	for {
		word = append(word, letters[k%26])
		k /= 26
		if k == 0 {
			return string(word)
		}
	}
}

type Ranked struct {
	word  string
	count uint64
}

func main() {
	line, _ := bufio.NewReader(os.Stdin).ReadString('\n')
	n, err := strconv.Atoi(strings.TrimSpace(line))
	if err != nil {
		panic(err)
	}
	var seed uint64 = 42
	words := make([]string, 0, n)
	for i := 0; i < n; i++ {
		seed = (seed*1103515245 + 12345) % 2147483648
		words = append(words, wordFor(seed%20000))
	}
	text := strings.Join(words, " ")
	counts := map[string]uint64{}
	for _, word := range strings.Split(text, " ") {
		counts[word]++
	}
	fmt.Println(len(counts))
	ranked := make([]Ranked, 0, len(counts))
	for word, count := range counts {
		ranked = append(ranked, Ranked{word, count})
	}
	slices.SortFunc(ranked, func(a, b Ranked) int {
		if a.count != b.count {
			if a.count > b.count {
				return -1
			}
			return 1
		}
		return strings.Compare(a.word, b.word)
	})
	for _, r := range ranked[:min(5, len(ranked))] {
		fmt.Println(r.word, r.count)
	}
}
