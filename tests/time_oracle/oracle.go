package main

import (
	"bufio"
	"fmt"
	"math"
	"os"
	"time"
)

const nanosPerDay = int64(86_400_000_000_000)

func fraction(day int64) int64 {
	raw := ((day*7919)%1_000_000_000 + 1_000_000_000) % 1_000_000_000
	scale := int64(1)
	for i := int64(0); i < ((day%10)+10)%10; i++ {
		scale *= 10
	}
	return raw / scale * scale
}

func offsetMinutes(day int64) int64 {
	return ((day%2879)+2879)%2879 - 1439
}

func fields(out *bufio.Writer, n int64) {
	t := time.Unix(0, n).UTC()
	text := t.Format(time.RFC3339Nano)
	fmt.Fprintf(out, "f %d %d %d %d %d %d %d %d %s %s\n", n, t.Year(), int(t.Month()), t.Day(), t.Hour(), t.Minute(), t.Second(), t.Nanosecond(), t.Weekday(), text)
}

func withOffset(out *bufio.Writer, n int64, day int64) {
	minutes := offsetMinutes(day)
	zone := time.FixedZone("", int(minutes*60))
	fmt.Fprintf(out, "p %d %s\n", n, time.Unix(0, n).In(zone).Format(time.RFC3339Nano))
}

func parseCase(out *bufio.Writer, text string) {
	t, err := time.Parse(time.RFC3339Nano, text)
	if err != nil {
		fmt.Fprintf(out, "e err %s\n", text)
		return
	}
	fmt.Fprintf(out, "e %d %s\n", t.UnixNano(), text)
}

func main() {
	out := bufio.NewWriter(os.Stdout)
	defer out.Flush()
	fields(out, math.MinInt64)
	fields(out, math.MaxInt64)
	first := math.MinInt64/nanosPerDay
	last := math.MaxInt64/nanosPerDay - 1
	for day := first; day <= last; day++ {
		start := day * nanosPerDay
		fields(out, start+fraction(day))
		fields(out, start+nanosPerDay-1)
		withOffset(out, start+fraction(day), day)
	}
	for _, text := range []string{
		"1985-04-12T23:20:50.52Z",
		"1996-12-19T16:39:57-08:00",
		"1937-01-01T12:00:27.87+00:20",
		"2024-02-29T00:00:00Z",
		"2023-02-29T00:00:00Z",
		"2100-02-29T00:00:00Z",
		"2000-02-29T00:00:00Z",
		"2024-04-31T00:00:00Z",
		"2024-00-01T00:00:00Z",
		"2024-13-01T00:00:00Z",
		"2024-01-01T24:00:00Z",
		"2024-01-01T23:60:00Z",
		"2024-01-01T23:59:61Z",
		"2024-01-01T23:59:59",
		"2024-01-01T23:59:59.Z",
		"2024-01-01T23:59:59.1234567891Z",
		"2024-01-01T23:59:59+7:00",
		"2024-01-01T23:59:59+0700",
		"2024-01-01T23:59:59+23:59",
		"2024-01-01T23:59:59-23:59",
		"2024-01-01T23:59:59+07:60",
		"2024-01-01T23:59:59+24:00",
		"1990-12-31T23:59:60Z",
		"2024-01-01T23:59:59Zx",
		"2024-1-01T23:59:59Z",
		"24-01-01T23:59:59Z",
		"2024-01-01X23:59:59Z",
		"",
	} {
		parseCase(out, text)
	}
}
