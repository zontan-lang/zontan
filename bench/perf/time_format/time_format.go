package main

import (
	"fmt"
	"os"
	"strconv"
	"time"
)

const base = int64(1_700_000_000_000_000_000)
const stride = int64(1_000_003_007)
const texts = 1000

func perCall(started time.Time, calls int) int64 {
	return time.Since(started).Nanoseconds() / int64(calls)
}

func main() {
	if len(os.Args) != 2 {
		panic("usage: time_format <calls>")
	}
	calls, err := strconv.Atoi(os.Args[1])
	if err != nil {
		panic(err)
	}

	length := 0
	started := time.Now()
	for i := 0; i < calls; i++ {
		length += len(time.Unix(0, base+int64(i)*stride).UTC().Format(time.RFC3339Nano))
	}
	fmt.Printf("format %d ns per call (check %d)\n", perCall(started, calls), length)

	formatted := make([]string, texts)
	for i := range formatted {
		formatted[i] = time.Unix(0, base+int64(i)*stride).UTC().Format(time.RFC3339Nano)
	}
	total := int64(0)
	started = time.Now()
	for i := 0; i < calls; i++ {
		parsed, err := time.Parse(time.RFC3339Nano, formatted[i%texts])
		if err != nil {
			panic(err)
		}
		total += parsed.UnixNano() % 1000
	}
	fmt.Printf("parse %d ns per call (check %d)\n", perCall(started, calls), total)

	fields := 0
	started = time.Now()
	for i := 0; i < calls; i++ {
		t := time.Unix(0, base+int64(i)*stride).UTC()
		year, month, day := t.Date()
		hour, minute, second := t.Clock()
		fields += year + int(month) + day + hour + minute + second + t.Nanosecond()%1000
	}
	fmt.Printf("utc %d ns per call (check %d)\n", perCall(started, calls), fields)
}
