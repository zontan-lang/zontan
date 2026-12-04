package main

import (
	"bufio"
	"fmt"
	"os"
	"slices"
	"strings"
)

type ranked struct {
	word  string
	count int
}

func main() {
	scanner := bufio.NewScanner(os.Stdin)
	scanner.Buffer(make([]byte, 1<<20), 1<<20)
	counts := map[string]int{}
	total := 0
	for scanner.Scan() {
		for _, word := range strings.Fields(scanner.Text()) {
			counts[word]++
			total++
		}
	}
	fmt.Println(total, len(counts))
	entries := make([]ranked, 0, len(counts))
	for word, count := range counts {
		entries = append(entries, ranked{word, count})
	}
	slices.SortFunc(entries, func(a, b ranked) int {
		if a.count != b.count {
			return b.count - a.count
		}
		return strings.Compare(a.word, b.word)
	})
	for _, e := range entries[:min(5, len(entries))] {
		fmt.Println(e.word, e.count)
	}
}
