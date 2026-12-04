package main

import (
	"bufio"
	"fmt"
	"os"
	"strconv"
	"strings"
)

const modulus = 1000000007

func roundChecksum(n, round int) int {
	names := make([]string, n)
	for i := range names {
		names[i] = "customer-" + strconv.Itoa(i) + "-" + strconv.Itoa(round) + "-account"
	}
	index := map[string]int{}
	for i, name := range names {
		index[name] = i
	}
	checksum := len(index)
	for _, name := range names {
		checksum = (checksum + len(name) + index[name]) % modulus
	}
	return checksum
}

func pieceOf(i, round, piece int) string {
	label := strconv.Itoa(i) + "-" + strconv.Itoa(round)
	var text strings.Builder
	text.Grow(max(piece, len(label)))
	for j := len(label); j < piece; j++ {
		text.WriteByte('x')
	}
	text.WriteString(label)
	return text.String()
}

func main() {
	reader := bufio.NewReader(os.Stdin)
	next := func() int {
		line, _ := reader.ReadString('\n')
		n, _ := strconv.Atoi(strings.TrimSpace(line))
		return n
	}
	n, rounds, piece, keepOneIn := next(), next(), next(), next()
	checksum := 0
	var kept []string
	for round := 0; round < rounds; round++ {
		if piece == 0 {
			checksum = (checksum + roundChecksum(n, round)) % modulus
			continue
		}
		pieces := make([]string, n)
		for i := range pieces {
			pieces[i] = pieceOf(i, round, piece)
		}
		for i, text := range pieces {
			checksum = (checksum + len(text) + int(text[piece-1])) % modulus
			if keepOneIn > 0 && i%keepOneIn == 0 {
				kept = append(kept, text)
			}
		}
	}
	fmt.Fprintln(os.Stderr, "ready")
	_, err := reader.ReadString('\n')
	fmt.Println((checksum+len(kept))%modulus, err == nil)
}
