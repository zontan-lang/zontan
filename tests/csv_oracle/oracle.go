package main

import (
	"bufio"
	"encoding/csv"
	"errors"
	"fmt"
	"os"
	"strings"
)

const alphabet = "aé,\"\n\r \ufeff"
const bomSymbol = 7
const generatedCount = 100000

type generator struct{ state uint64 }

func (g *generator) next(n int) int {
	g.state = g.state*6364136223846793005 + 1442695040888963407
	return int((g.state >> 33) % uint64(n))
}

func (g *generator) symbols(count int, allowBom bool) []int {
	out := make([]int, count)
	for i := range out {
		limit := bomSymbol
		out[i] = g.next(limit)
	}
	if allowBom && count > 0 && g.next(8) == 0 {
		out[0] = bomSymbol
	}
	return out
}

func decode(symbols string) string {
	runes := []rune(alphabet)
	var b strings.Builder
	for _, s := range symbols {
		b.WriteRune(runes[s-'0'])
	}
	return b.String()
}

func encode(text string) string {
	runes := []rune(alphabet)
	var b strings.Builder
	for _, r := range text {
		for i, a := range runes {
			if a == r {
				b.WriteByte(byte('0' + i))
			}
		}
	}
	return b.String()
}

func digits(symbols []int) string {
	var b strings.Builder
	for _, s := range symbols {
		b.WriteByte(byte('0' + s))
	}
	return b.String()
}

func recordsToken(rows [][]string) string {
	var tokens []string
	for _, row := range rows {
		fields := make([]string, len(row))
		for i, f := range row {
			fields[i] = encode(f)
		}
		tokens = append(tokens, "_"+strings.Join(fields, ","))
	}
	return strings.Join(tokens, " ")
}

func readAll(text string) ([][]string, error) {
	r := csv.NewReader(strings.NewReader(text))
	r.FieldsPerRecord = -1
	return r.ReadAll()
}

func textCase(out *bufio.Writer, g *generator) {
	symbols := g.symbols(g.next(14), true)
	text := decode(digits(symbols))
	rows, err := readAll(strings.TrimPrefix(text, "\ufeff"))
	if err != nil {
		var parse *csv.ParseError
		errors.As(err, &parse)
		if errors.Is(err, csv.ErrBareQuote) {
			fmt.Fprintf(out, "t %s bare %d\n", digits(symbols), parse.Line)
		} else {
			fmt.Fprintf(out, "t %s err 0\n", digits(symbols))
		}
		return
	}
	fmt.Fprintf(out, "t %s ok %s\n", digits(symbols), recordsToken(rows))
}

func rowsCase(out *bufio.Writer, g *generator) {
	count := g.next(5)
	rows := make([][]string, count)
	for i := range rows {
		fields := make([]string, 1+g.next(4))
		for j := range fields {
			allowBom := i == 0 && j == 0
			fields[j] = decode(digits(g.symbols(g.next(7), allowBom)))
		}
		rows[i] = fields
	}
	fmt.Fprintf(out, "r %s\n", recordsToken(rows))
}

func generate(out *bufio.Writer) {
	g := &generator{state: 20261129}
	for i := 0; i < generatedCount; i++ {
		textCase(out, g)
	}
	for i := 0; i < generatedCount; i++ {
		rowsCase(out, g)
	}
}

func parseToken(token string) [][]string {
	if token == "" {
		return nil
	}
	var rows [][]string
	for _, record := range strings.Split(token, " ") {
		var fields []string
		for _, f := range strings.Split(record[1:], ",") {
			fields = append(fields, decode(f))
		}
		rows = append(rows, fields)
	}
	return rows
}

func normalized(rows [][]string) [][]string {
	out := make([][]string, len(rows))
	for i, row := range rows {
		out[i] = make([]string, len(row))
		for j, f := range row {
			out[i][j] = strings.ReplaceAll(f, "\r\n", "\n")
		}
	}
	return out
}

func verify(path string) int {
	file, err := os.Open(path)
	if err != nil {
		fmt.Println(err)
		return 2
	}
	defer file.Close()
	scanner := bufio.NewScanner(file)
	scanner.Buffer(make([]byte, 1<<20), 1<<20)
	checked, mismatches := 0, 0
	for scanner.Scan() {
		parts := strings.SplitN(scanner.Text(), " ", 3)
		text := decode(parts[1])
		want := normalized(parseToken(strings.TrimPrefix(strings.Join(parts[2:], ""), "")))
		got, err := readAll(text)
		checked++
		if err != nil || fmt.Sprint(normalized(got)) != fmt.Sprint(want) {
			mismatches++
			if mismatches <= 20 {
				fmt.Printf("rows -> text: %q read back as %q (err %v), want %q\n", text, got, err, want)
			}
		}
	}
	fmt.Printf("csv oracle (rows -> text -> Go): %d row lists, %d mismatches\n", checked, mismatches)
	if mismatches > 0 {
		return 1
	}
	return 0
}

func main() {
	if len(os.Args) == 3 && os.Args[1] == "verify" {
		os.Exit(verify(os.Args[2]))
	}
	out := bufio.NewWriter(os.Stdout)
	defer out.Flush()
	generate(out)
}
