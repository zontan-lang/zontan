package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"sort"
	"strconv"
	"strings"
	"unicode/utf8"
)

func usage() {
	fmt.Fprintln(os.Stderr, "usage: orders <dir> [--top N]")
	os.Exit(2)
}

func parseArguments(arguments []string) (string, int) {
	directory := ""
	haveDirectory := false
	top := 0
	for index := 0; index < len(arguments); index++ {
		argument := arguments[index]
		switch {
		case argument == "--top":
			if top != 0 || index+1 >= len(arguments) {
				usage()
			}
			value := arguments[index+1]
			parsed, err := strconv.Atoi(value)
			if err != nil || parsed < 1 || strings.Trim(value, "0123456789") != "" {
				usage()
			}
			top = parsed
			index++
		case strings.HasPrefix(argument, "-"):
			usage()
		default:
			if haveDirectory {
				usage()
			}
			directory = argument
			haveDirectory = true
		}
	}
	if !haveDirectory {
		usage()
	}
	if top == 0 {
		top = 3
	}
	return directory, top
}

type item struct {
	sku   string
	qty   int64
	price int64
}

type order struct {
	id       string
	customer string
	items    []item
}

func name(value any) (string, bool) {
	text, ok := value.(string)
	return text, ok && text != ""
}

func integer(value any) (int64, bool) {
	number, ok := value.(json.Number)
	if !ok {
		return 0, false
	}
	parsed, err := strconv.ParseInt(number.String(), 10, 64)
	return parsed, err == nil
}

func parseOrder(path string) (order, bool) {
	data, err := os.ReadFile(path)
	if err != nil || !utf8.Valid(data) {
		return order{}, false
	}
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.UseNumber()
	var root any
	if decoder.Decode(&root) != nil || decoder.Decode(&struct{}{}) != io.EOF {
		return order{}, false
	}
	fields, ok := root.(map[string]any)
	if !ok {
		return order{}, false
	}
	id, idOk := name(fields["id"])
	customer, customerOk := name(fields["customer"])
	list, listOk := fields["items"].([]any)
	if !idOk || !customerOk || !listOk || len(list) == 0 {
		return order{}, false
	}
	parsed := order{id: id, customer: customer}
	for _, raw := range list {
		entry, ok := raw.(map[string]any)
		if !ok {
			return order{}, false
		}
		sku, skuOk := name(entry["sku"])
		qty, qtyOk := integer(entry["qty"])
		price, priceOk := integer(entry["price"])
		if !skuOk || !qtyOk || qty < 1 || !priceOk || price < 0 {
			return order{}, false
		}
		parsed.items = append(parsed.items, item{sku, qty, price})
	}
	return parsed, true
}

type customerTotals struct {
	Orders  int   `json:"orders"`
	Revenue int64 `json:"revenue"`
}

type skuTotal struct {
	Sku string `json:"sku"`
	Qty int64  `json:"qty"`
}

type report struct {
	Orders    int                        `json:"orders"`
	Revenue   int64                      `json:"revenue"`
	Customers map[string]*customerTotals `json:"customers"`
	TopSkus   []skuTotal                 `json:"top_skus"`
	Invalid   []string                   `json:"invalid"`
}

func main() {
	directory, top := parseArguments(os.Args[1:])
	entries, err := os.ReadDir(directory)
	if err != nil {
		fmt.Fprintf(os.Stderr, "error: %s: %v\n", directory, err)
		os.Exit(1)
	}
	result := report{Customers: map[string]*customerTotals{}, TopSkus: []skuTotal{}, Invalid: []string{}}
	seen := map[string]bool{}
	skuTotals := map[string]int64{}
	for _, entry := range entries {
		fileName := entry.Name()
		if !strings.HasSuffix(fileName, ".json") || !entry.Type().IsRegular() {
			continue
		}
		parsed, ok := parseOrder(directory + "/" + fileName)
		if !ok || seen[parsed.id] {
			result.Invalid = append(result.Invalid, fileName)
			continue
		}
		seen[parsed.id] = true
		var total int64
		for _, line := range parsed.items {
			total += line.qty * line.price
			skuTotals[line.sku] += line.qty
		}
		totals := result.Customers[parsed.customer]
		if totals == nil {
			totals = &customerTotals{}
			result.Customers[parsed.customer] = totals
		}
		totals.Orders++
		totals.Revenue += total
		result.Orders++
		result.Revenue += total
	}
	for sku, qty := range skuTotals {
		result.TopSkus = append(result.TopSkus, skuTotal{sku, qty})
	}
	sort.Slice(result.TopSkus, func(a, b int) bool {
		left, right := result.TopSkus[a], result.TopSkus[b]
		if left.Qty != right.Qty {
			return left.Qty > right.Qty
		}
		return left.Sku < right.Sku
	})
	if len(result.TopSkus) > top {
		result.TopSkus = result.TopSkus[:top]
	}
	text, _ := json.Marshal(result)
	fmt.Println(string(text))
	if len(result.Invalid) > 0 {
		os.Exit(1)
	}
}
