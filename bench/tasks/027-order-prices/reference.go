package main

import (
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"regexp"
	"sort"
	"strconv"
	"strings"
)

var linePattern = regexp.MustCompile(`^([A-Za-z0-9_-]+) ([0-9]+)$`)

const maxQty = 1000000

func fail(code int, format string, args ...any) {
	fmt.Fprintf(os.Stderr, format+"\n", args...)
	os.Exit(code)
}

func readOrders() map[string]int64 {
	entries, err := os.ReadDir("in")
	if err != nil {
		fail(1, "error: in: %v", err)
	}
	totals := map[string]int64{}
	for _, entry := range entries {
		if !strings.HasSuffix(entry.Name(), ".txt") || !entry.Type().IsRegular() {
			continue
		}
		data, err := os.ReadFile("in/" + entry.Name())
		if err != nil {
			fail(1, "error: %v", err)
		}
		for index, line := range strings.Split(string(data), "\n") {
			if line == "" {
				continue
			}
			found := linePattern.FindStringSubmatch(line)
			if found == nil {
				fail(1, "error: %s:%d: malformed line", entry.Name(), index+1)
			}
			qty, err := strconv.ParseInt(found[2], 10, 64)
			if err != nil || qty < 1 || qty > maxQty {
				fail(1, "error: %s:%d: malformed line", entry.Name(), index+1)
			}
			totals[found[1]] += qty
		}
	}
	return totals
}

func price(base, sku string) (int64, bool) {
	response, err := http.Get(base + "/price/" + sku)
	if err != nil {
		fail(1, "error: GET /price/%s: %v", sku, err)
	}
	defer response.Body.Close()
	if response.StatusCode == 404 {
		return 0, false
	}
	if response.StatusCode != 200 {
		fail(1, "error: GET /price/%s: status %d", sku, response.StatusCode)
	}
	body, err := io.ReadAll(response.Body)
	if err != nil {
		fail(1, "error: GET /price/%s: %v", sku, err)
	}
	var parsed struct {
		Cents *int64 `json:"cents"`
	}
	if err := json.Unmarshal(body, &parsed); err != nil || parsed.Cents == nil {
		fail(1, "error: GET /price/%s: bad body", sku)
	}
	return *parsed.Cents, true
}

func main() {
	if len(os.Args) != 2 {
		fail(2, "usage: orders <base_url>")
	}
	info, err := os.Stat("in")
	if err != nil || !info.IsDir() {
		fail(1, "error: in is not a directory")
	}
	totals := readOrders()
	skus := make([]string, 0, len(totals))
	for sku := range totals {
		skus = append(skus, sku)
	}
	sort.Strings(skus)
	prices := map[string]int64{}
	var unknown []string
	for _, sku := range skus {
		if cents, ok := price(os.Args[1], sku); ok {
			prices[sku] = cents
		} else {
			unknown = append(unknown, sku)
		}
	}
	if err := os.MkdirAll("out", 0o755); err != nil {
		fail(1, "error: %v", err)
	}
	var report strings.Builder
	report.WriteString("sku,qty,unit_cents,total_cents\n")
	var total int64
	for _, sku := range skus {
		if cents, ok := prices[sku]; ok {
			fmt.Fprintf(&report, "%s,%d,%d,%d\n", sku, totals[sku], cents, totals[sku]*cents)
			total += totals[sku] * cents
		}
	}
	if err := os.WriteFile("out/report.csv", []byte(report.String()), 0o644); err != nil {
		fail(1, "error: %v", err)
	}
	if len(unknown) > 0 {
		if err := os.WriteFile("out/unknown.txt", []byte(strings.Join(unknown, "\n")+"\n"), 0o644); err != nil {
			fail(1, "error: %v", err)
		}
	}
	fmt.Printf("%d skus, %d unknown, total %d\n", len(skus), len(unknown), total)
	if len(unknown) > 0 {
		os.Exit(3)
	}
}
