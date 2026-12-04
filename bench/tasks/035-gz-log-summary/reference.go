package main

import (
	"bytes"
	"compress/gzip"
	"fmt"
	"io"
	"os"
	"sort"
	"strings"
	"unicode/utf8"
)

func fail(code int, format string, args ...any) {
	fmt.Fprintf(os.Stderr, "error: "+format+"\n", args...)
	os.Exit(code)
}

func decompressed(path string) []byte {
	packed, err := os.ReadFile(path)
	if err != nil {
		fail(1, "cannot read %s: %v", path, err)
	}
	reader, err := gzip.NewReader(bytes.NewReader(packed))
	if err != nil {
		fail(1, "%s: not valid gzip data: %v", path, err)
	}
	data, err := io.ReadAll(reader)
	if err != nil {
		fail(1, "%s: not valid gzip data: %v", path, err)
	}
	return data
}

type level struct {
	name  string
	count int
}

func main() {
	if len(os.Args) != 2 {
		fail(2, "usage: logsum <file.gz>")
	}
	data := decompressed(os.Args[1])
	if !utf8.Valid(data) {
		fail(1, "the text is not UTF-8")
	}
	counts := map[string]int{}
	lines := 0
	for _, line := range strings.Split(string(data), "\n") {
		if line == "" {
			continue
		}
		fields := strings.Split(line, " ")
		name := "-"
		if len(fields) > 1 && fields[1] != "" {
			name = fields[1]
		}
		counts[name]++
		lines++
	}
	levels := make([]level, 0, len(counts))
	for name, count := range counts {
		levels = append(levels, level{name, count})
	}
	sort.Slice(levels, func(a, b int) bool {
		if levels[a].count != levels[b].count {
			return levels[a].count > levels[b].count
		}
		return levels[a].name < levels[b].name
	})
	fmt.Printf("lines %d\nbytes %d\n", lines, len(data))
	for _, l := range levels {
		fmt.Printf("%s %d\n", l.name, l.count)
	}
}
