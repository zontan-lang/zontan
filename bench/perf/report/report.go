package main

import (
	"bufio"
	"fmt"
	"os"
	"sort"
	"strconv"
	"strings"
	"unicode/utf8"
)

const modulus = 1000000007
const letters = "abcdefghijklmnopqrstuvwxyz"

var categories = [8]string{"tools", "garden", "kitchen", "toys", "books", "audio", "office", "sports"}

type Rng struct {
	state int64
}

func (r *Rng) next(bound int64) int64 {
	r.state = (r.state*1103515245 + 12345) % 2147483648
	return (r.state / 65536) % bound
}

type Item struct {
	name     string
	category string
	qty      int64
	cents    int64
}

func word(k int64) string {
	var text strings.Builder
	for {
		text.WriteByte(letters[k%26])
		k /= 26
		if k == 0 {
			return text.String()
		}
	}
}

func generate(count int) []Item {
	rng := &Rng{state: 5}
	items := make([]Item, 0, count)
	for i := 0; i < count; i++ {
		name := word(rng.next(50000))
		category := categories[rng.next(int64(len(categories)))]
		qty := 1 + rng.next(1000)
		cents := 100 + rng.next(100000)
		items = append(items, Item{name, category, qty, cents})
	}
	return items
}

func money(cents int64) string {
	return fmt.Sprintf("%d.%02d", cents/100, cents%100)
}

func debugFloat(x float64) string {
	text := strconv.FormatFloat(x, 'f', -1, 64)
	if !strings.Contains(text, ".") {
		text += ".0"
	}
	return text
}

func formatLine(item Item) string {
	share := float64(item.qty) / 8.0
	return fmt.Sprintf("%-6s %-8s%6d%10s%12s %s",
		item.name,
		item.category,
		item.qty,
		money(item.cents),
		money(item.qty*item.cents),
		debugFloat(share))
}

type Totals struct {
	rows  int64
	qty   int64
	cents int64
}

func parseCSV(csv string) (map[string]*Totals, error) {
	totals := map[string]*Totals{}
	for _, line := range strings.Split(csv, "\n") {
		fields := strings.Split(line, ",")
		if len(fields) != 4 {
			return nil, fmt.Errorf("bad line: %s", line)
		}
		qty, err := strconv.ParseInt(fields[2], 10, 64)
		if err != nil {
			return nil, fmt.Errorf("bad qty: %s", line)
		}
		cents, err := strconv.ParseInt(fields[3], 10, 64)
		if err != nil {
			return nil, fmt.Errorf("bad cents: %s", line)
		}
		t, ok := totals[fields[1]]
		if !ok {
			t = &Totals{}
			totals[fields[1]] = t
		}
		t.rows++
		t.qty += qty
		t.cents += qty * cents
	}
	return totals, nil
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
	items := generate(n)
	lines := make([]string, 0, len(items))
	for _, item := range items {
		lines = append(lines, formatLine(item))
	}
	text := strings.Join(lines, "\n")
	var checksum int64
	for _, l := range lines {
		checksum = (checksum*31 + int64(utf8.RuneCountInString(l))) % modulus
	}
	csvLines := make([]string, 0, len(items))
	for _, i := range items {
		csvLines = append(csvLines, fmt.Sprintf("%s,%s,%d,%d", i.name, i.category, i.qty, i.cents))
	}
	csv := strings.Join(csvLines, "\n")
	totals, err := parseCSV(csv)
	if err != nil {
		fmt.Fprintln(os.Stderr, "Error:", err)
		os.Exit(1)
	}
	keys := make([]string, 0, len(totals))
	for k := range totals {
		keys = append(keys, k)
	}
	sort.Strings(keys)
	summary := make([]string, 0, len(keys))
	for _, k := range keys {
		t := totals[k]
		summary = append(summary, fmt.Sprintf("%s:%d:%d:%s", k, t.rows, t.qty, money(t.cents)))
	}
	fmt.Println(len(text), checksum, lines[0])
	fmt.Println(strings.Join(summary, " "))
}
