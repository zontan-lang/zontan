package main

import (
	"bufio"
	"os"
	"strconv"
)

const letters = "abcdefghijklmnopqrstuvwxyz"
const vocabulary = 20000
const wordsPerLine = 10

func wordFor(k uint64) []byte {
	var word []byte
	for {
		word = append(word, letters[k%26])
		k /= 26
		if k == 0 {
			return word
		}
	}
}

func main() {
	target, _ := strconv.ParseInt(os.Args[1], 10, 64)
	words := make([][]byte, vocabulary)
	for k := range words {
		words[k] = wordFor(uint64(k))
	}
	out := bufio.NewWriterSize(os.Stdout, 1<<20)
	var seed uint64 = 42
	next := func() uint64 {
		seed = (seed*1103515245 + 12345) % 2147483648
		return seed
	}
	var written int64
	for written < target {
		for w := 0; w < wordsPerLine; w++ {
			index := (next() % vocabulary) * (next() % vocabulary) / vocabulary
			if w > 0 {
				out.WriteByte(' ')
				written++
			}
			out.Write(words[index])
			written += int64(len(words[index]))
		}
		out.WriteByte('\n')
		written++
	}
	out.Flush()
}
