package main

import (
	"fmt"
	"os"
	"strconv"
	"time"
)

func check(err error) {
	if err != nil {
		panic(err)
	}
}

func perCall(started time.Time, calls int) int64 {
	return time.Since(started).Nanoseconds() / int64(calls)
}

func main() {
	if len(os.Args) != 3 {
		panic("usage: stat_rename <directory> <calls>")
	}
	calls, err := strconv.Atoi(os.Args[2])
	check(err)
	first := os.Args[1] + "/first.txt"
	second := os.Args[1] + "/second.txt"
	check(os.WriteFile(first, []byte("stat and rename bench\n"), 0o644))

	sizes := int64(0)
	started := time.Now()
	for i := 0; i < calls; i++ {
		info, err := os.Stat(first)
		check(err)
		sizes += info.Size()
	}
	fmt.Printf("stat %d ns per call (check %d)\n", perCall(started, calls), sizes)

	links := 0
	started = time.Now()
	for i := 0; i < calls; i++ {
		info, err := os.Lstat(first)
		check(err)
		if info.Mode().IsRegular() {
			links++
		}
	}
	fmt.Printf("lstat %d ns per call (check %d)\n", perCall(started, calls), links)

	started = time.Now()
	for i := 0; i < calls/2; i++ {
		check(os.Rename(first, second))
		check(os.Rename(second, first))
	}
	fmt.Printf("rename %d ns per call\n", perCall(started, calls/2*2))
	check(os.Remove(first))
}
