package main

import (
	"encoding/csv"
	"fmt"
	"os"
	"regexp"
	"sort"
	"strconv"
)

var numberPattern = regexp.MustCompile(`^[0-9]+$`)
var pricePattern = regexp.MustCompile(`^([0-9]+)\.([0-9]{2})$`)
var columns = []string{"region", "product", "qty", "price"}

type total struct {
	region, product         string
	orders, quantity, cents int64
}

func fail(code int, format string, args ...any) {
	fmt.Fprintf(os.Stderr, "error: "+format+"\n", args...)
	os.Exit(code)
}

func readRows(path string) [][]string {
	file, err := os.Open(path)
	if err != nil {
		fail(1, "cannot read %s: %v", path, err)
	}
	defer file.Close()
	reader := csv.NewReader(file)
	reader.FieldsPerRecord = -1
	rows, err := reader.ReadAll()
	if err != nil {
		fail(1, "malformed CSV: %v", err)
	}
	return rows
}

func main() {
	if len(os.Args) != 2 {
		fail(2, "usage: rollup <file>")
	}
	rows := readRows(os.Args[1])
	if len(rows) == 0 {
		fail(1, "no records")
	}
	header := rows[0]
	index := map[string]int{}
	for position := len(header) - 1; position >= 0; position-- {
		index[header[position]] = position
	}
	for _, name := range columns {
		if _, found := index[name]; !found {
			fail(1, "missing column %s", name)
		}
	}
	groups := map[[2]string]*total{}
	for i, row := range rows[1:] {
		if len(row) != len(header) {
			fail(1, "record %d: expected %d fields, got %d", i+2, len(header), len(row))
		}
		price := pricePattern.FindStringSubmatch(row[index["price"]])
		if !numberPattern.MatchString(row[index["qty"]]) || price == nil {
			fail(1, "record %d: bad qty or price", i+2)
		}
		qty, _ := strconv.ParseInt(row[index["qty"]], 10, 64)
		whole, _ := strconv.ParseInt(price[1], 10, 64)
		fraction, _ := strconv.ParseInt(price[2], 10, 64)
		key := [2]string{row[index["region"]], row[index["product"]]}
		if groups[key] == nil {
			groups[key] = &total{region: key[0], product: key[1]}
		}
		groups[key].orders++
		groups[key].quantity += qty
		groups[key].cents += qty * (whole*100 + fraction)
	}
	totals := make([]*total, 0, len(groups))
	for _, t := range groups {
		totals = append(totals, t)
	}
	sort.Slice(totals, func(a, b int) bool {
		x, y := totals[a], totals[b]
		if x.cents != y.cents {
			return x.cents > y.cents
		}
		if x.region != y.region {
			return x.region < y.region
		}
		return x.product < y.product
	})
	writer := csv.NewWriter(os.Stdout)
	writer.Write([]string{"region", "product", "orders", "quantity", "revenue"})
	for _, t := range totals {
		writer.Write([]string{t.region, t.product, strconv.FormatInt(t.orders, 10), strconv.FormatInt(t.quantity, 10),
			fmt.Sprintf("%d.%02d", t.cents/100, t.cents%100)})
	}
	writer.Flush()
}
