package main

import (
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"strings"
)

const maxAttempts = 3

type item struct {
	Price *int64 `json:"price"`
	Stock *int64 `json:"stock"`
}

type manifest struct {
	Items []string `json:"items"`
}

func get(base, path string) (int, []byte, error) {
	response, err := http.Get(base + path)
	if err != nil {
		return 0, nil, fmt.Errorf("GET %s: %w", path, err)
	}
	defer response.Body.Close()
	body, err := io.ReadAll(response.Body)
	if err != nil {
		return 0, nil, fmt.Errorf("GET %s: %w", path, err)
	}
	return response.StatusCode, body, nil
}

func getWithRetry(base, path string) (int, []byte, error) {
	for attempt := 1; ; attempt++ {
		status, body, err := get(base, path)
		if err != nil || status != 503 {
			return status, body, err
		}
		if attempt == maxAttempts {
			return 0, nil, fmt.Errorf("GET %s: unavailable after %d attempts", path, maxAttempts)
		}
	}
}

func fetchManifest(base string) ([]string, error) {
	status, body, err := get(base, "/manifest")
	if err != nil {
		return nil, err
	}
	if status != 200 {
		return nil, fmt.Errorf("GET /manifest: status %d", status)
	}
	var parsed manifest
	if err := json.Unmarshal(body, &parsed); err != nil || parsed.Items == nil {
		return nil, fmt.Errorf("manifest: bad JSON")
	}
	return parsed.Items, nil
}

func fetchItem(base, id string) (*item, error) {
	path := "/items/" + id
	status, body, err := getWithRetry(base, path)
	if err != nil {
		return nil, err
	}
	if status == 404 {
		return nil, nil
	}
	if status != 200 {
		return nil, fmt.Errorf("GET %s: status %d", path, status)
	}
	var parsed item
	if err := json.Unmarshal(body, &parsed); err != nil || parsed.Price == nil || parsed.Stock == nil {
		return nil, fmt.Errorf("%s: bad item", path)
	}
	return &parsed, nil
}

func run(base string) ([]string, int, error) {
	ids, err := fetchManifest(base)
	if err != nil {
		return nil, 0, err
	}
	var lines, missing []string
	var total int64
	for _, id := range ids {
		found, err := fetchItem(base, id)
		if err != nil {
			return nil, 0, err
		}
		if found == nil {
			missing = append(missing, id)
			continue
		}
		value := *found.Price * *found.Stock
		lines = append(lines, fmt.Sprintf("%s %d %d", id, *found.Stock, value))
		total += value
	}
	code := 0
	if len(missing) > 0 {
		lines = append(lines, "missing: "+strings.Join(missing, ","))
		code = 3
	}
	lines = append(lines, fmt.Sprintf("total: %d", total))
	return lines, code, nil
}

func main() {
	if len(os.Args) != 2 {
		fmt.Fprintln(os.Stderr, "usage: fetch <base_url>")
		os.Exit(2)
	}
	lines, code, err := run(os.Args[1])
	if err != nil {
		fmt.Fprintf(os.Stderr, "error: %v\n", err)
		os.Exit(1)
	}
	fmt.Println(strings.Join(lines, "\n"))
	os.Exit(code)
}
