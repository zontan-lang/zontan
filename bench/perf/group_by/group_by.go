package main

import (
	"bufio"
	"fmt"
	"os"
	"sort"
	"strconv"
	"strings"
)

const services = 50

type Rng struct {
	state int64
}

func (r *Rng) next(bound int64) int64 {
	r.state = (r.state*1103515245 + 12345) % 2147483648
	return (r.state / 65536) % bound
}

type Stats struct {
	millis []int64
	errors int64
}

func generate(count int) []string {
	rng := Rng{state: 7}
	lines := make([]string, 0, count)
	for i := 0; i < count; i++ {
		service := fmt.Sprintf("svc-%d", rng.next(services))
		level := "INFO"
		if rng.next(10) == 0 {
			level = "ERROR"
		}
		millis := 1 + rng.next(1000)
		lines = append(lines, fmt.Sprintf("%s %s %d", service, level, millis))
	}
	return lines
}

func main() {
	line, _ := bufio.NewReader(os.Stdin).ReadString('\n')
	n, _ := strconv.Atoi(strings.TrimSpace(line))
	lines := generate(n)
	groups := map[string]*Stats{}
	for _, line := range lines {
		parts := strings.Split(line, " ")
		millis, _ := strconv.ParseInt(parts[2], 10, 64)
		s, ok := groups[parts[0]]
		if !ok {
			s = &Stats{}
			groups[parts[0]] = s
		}
		if parts[1] == "ERROR" {
			s.errors++
		}
		s.millis = append(s.millis, millis)
	}
	names := make([]string, 0, len(groups))
	for name := range groups {
		names = append(names, name)
	}
	sort.Strings(names)
	var checksum int64
	for _, name := range names {
		s := groups[name]
		sorted := append([]int64(nil), s.millis...)
		sort.Slice(sorted, func(i, j int) bool { return sorted[i] < sorted[j] })
		count := len(sorted)
		p50 := sorted[count/2]
		p95 := sorted[min(count-1, count*95/100)]
		checksum += p50*7 + p95*3 + s.errors
		if name == "svc-0" || name == "svc-49" {
			fmt.Printf("%s %d %d %d %d\n", name, count, s.errors, p50, p95)
		}
	}
	fmt.Printf("%d %d\n", len(groups), checksum)
}
