package main

import (
	"bytes"
	"encoding/csv"
	"fmt"
	"os"
	"strconv"
	"strings"
	"time"
)

const fields = 8
const quotedKinds = 200
const quotedShare = 50

var words = []string{"alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel", "india", "juliet", "kilo", "lima", "mike", "november", "oscar", "papa"}

func next(state int64) int64 {
	return (state*1103515245 + 12345) & 2147483647
}

func word(n int64) string {
	return words[n%int64(len(words))]
}

func plainField(state int64) string {
	v := state >> 8
	if v%2 == 0 {
		return strconv.FormatInt(v%10000000, 10)
	}
	return word(v >> 1)
}

func quotedField(state int64) string {
	v := state >> 8
	kind := v % quotedKinds
	if kind >= quotedShare {
		return plainField(state)
	}
	content := word(v >> 8)
	if kind%2 == 0 {
		content = content + ", " + word(v>>12)
	}
	if kind%3 == 0 {
		content = content + " \"\"" + word(v>>16) + "\"\""
	}
	if kind == 0 {
		content = content + "\n" + word(v>>20)
	}
	return "\"" + content + "\""
}

func generated(records int, quoted bool) string {
	state := int64(42)
	lineEnd := "\n"
	if quoted {
		lineEnd = "\r\n"
	}
	var b strings.Builder
	row := make([]string, fields)
	for i := 0; i < records; i++ {
		for j := range row {
			state = next(state)
			if quoted {
				row[j] = quotedField(state)
			} else {
				row[j] = plainField(state)
			}
		}
		b.WriteString(strings.Join(row, ","))
		b.WriteString(lineEnd)
	}
	return b.String()
}

func fieldBytes(rows [][]string) int {
	total := 0
	for _, row := range rows {
		for _, field := range row {
			total += len(field)
		}
	}
	return total
}

func measure(name string, text string) {
	started := time.Now()
	reader := csv.NewReader(strings.NewReader(text))
	reader.FieldsPerRecord = -1
	rows, err := reader.ReadAll()
	if err != nil {
		panic(err)
	}
	parseMicros := time.Since(started).Microseconds()
	fmt.Printf("parse_%s %d us (records %d, field bytes %d)\n", name, parseMicros, len(rows), fieldBytes(rows))
	started = time.Now()
	var buf bytes.Buffer
	writer := csv.NewWriter(&buf)
	if err := writer.WriteAll(rows); err != nil {
		panic(err)
	}
	writeMicros := time.Since(started).Microseconds()
	fmt.Printf("write_%s %d us (bytes %d)\n", name, writeMicros, buf.Len())
}

func main() {
	if len(os.Args) != 2 {
		panic("usage: csv <records>")
	}
	records, err := strconv.Atoi(os.Args[1])
	if err != nil {
		panic(err)
	}
	measure("plain", generated(records, false))
	measure("quoted", generated(records, true))
}
