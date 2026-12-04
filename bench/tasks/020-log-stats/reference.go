package main

import (
	"bufio"
	"fmt"
	"os"
	"sort"
	"strings"
)

type group struct {
	millis []int
	errors int
}

func isNumber(text string) bool {
	if text == "" {
		return false
	}
	for i := 0; i < len(text); i++ {
		if text[i] < '0' || text[i] > '9' {
			return false
		}
	}
	return true
}

func parseNumber(text string) (int, bool) {
	if !isNumber(text) || len(text) > 18 {
		return 0, false
	}
	value := 0
	for i := 0; i < len(text); i++ {
		value = value*10 + int(text[i]-'0')
	}
	return value, true
}

func normalize(path string) string {
	if cut := strings.IndexByte(path, '?'); cut >= 0 {
		path = path[:cut]
	}
	segments := strings.Split(path, "/")
	for i, segment := range segments {
		if isNumber(segment) {
			segments[i] = ":id"
		}
	}
	return strings.Join(segments, "/")
}

func nearestRank(sorted []int, percent int) int {
	return sorted[(percent*len(sorted)+99)/100-1]
}

func usage() {
	fmt.Fprintln(os.Stderr, "usage: logstats [--since TIMESTAMP]")
	os.Exit(2)
}

func main() {
	args := os.Args[1:]
	since := ""
	if len(args) == 2 && args[0] == "--since" {
		since = args[1]
	} else if len(args) != 0 {
		usage()
	}
	groups := map[string]*group{}
	counted, malformed := 0, 0
	reader := bufio.NewReaderSize(os.Stdin, 1<<20)
	for {
		line, err := reader.ReadString('\n')
		if err != nil && line == "" {
			break
		}
		line = strings.TrimSuffix(line, "\n")
		if line == "" {
			continue
		}
		fields := strings.Split(line, " ")
		if len(fields) != 5 {
			malformed++
			continue
		}
		status, okStatus := parseNumber(fields[3])
		millis, okMillis := parseNumber(fields[4])
		if !okStatus || !okMillis || status < 100 || status > 599 {
			malformed++
			continue
		}
		if fields[0] < since {
			continue
		}
		counted++
		path := normalize(fields[2])
		g := groups[path]
		if g == nil {
			g = &group{}
			groups[path] = g
		}
		g.millis = append(g.millis, millis)
		if status >= 500 {
			g.errors++
		}
	}
	paths := make([]string, 0, len(groups))
	for path := range groups {
		paths = append(paths, path)
	}
	sort.Slice(paths, func(i, j int) bool {
		a, b := groups[paths[i]], groups[paths[j]]
		if len(a.millis) != len(b.millis) {
			return len(a.millis) > len(b.millis)
		}
		return paths[i] < paths[j]
	})
	out := bufio.NewWriter(os.Stdout)
	defer out.Flush()
	for _, path := range paths {
		g := groups[path]
		sort.Ints(g.millis)
		fmt.Fprintf(out, "%s count=%d errors=%d p50=%d p95=%d max=%d\n", path, len(g.millis), g.errors,
			nearestRank(g.millis, 50), nearestRank(g.millis, 95), g.millis[len(g.millis)-1])
	}
	fmt.Fprintf(out, "total=%d malformed=%d\n", counted, malformed)
}
