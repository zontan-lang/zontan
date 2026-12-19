package main

import (
	"fmt"
	"os"
	"path"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

const variants = 4

func perCall(started time.Time, calls int) int64 {
	return time.Since(started).Nanoseconds() / int64(calls)
}

func spread(text, marker string) []string {
	out := make([]string, variants)
	for i := range out {
		out[i] = strings.Replace(text, marker, marker+strconv.Itoa(i), -1)
	}
	return out
}

func timedText(name string, inputs []string, calls int, f func(string) string) {
	length := 0
	started := time.Now()
	for i := 0; i < calls; i++ {
		length += len(f(inputs[i%variants]))
	}
	fmt.Printf("%s %d ns per call (check %d)\n", name, perCall(started, calls), length)
}

func main() {
	if len(os.Args) != 2 {
		fmt.Fprintln(os.Stderr, "usage: path <calls>")
		os.Exit(2)
	}
	calls, _ := strconv.Atoi(os.Args[1])
	clean := spread("/srv/www/static/css/site.min.css", "site")
	messy := spread("/srv//www/./static/../static/css/site.min.css/", "site")
	bases := spread("/srv/www", "www")
	parts := spread("static/css/site.min.css", "site")
	starts := spread("/srv/www/static", "static")
	targets := spread("/srv/www/media/img/a.png", "img")
	names := spread("static/css/../css/site.css", "site")

	timedText("clean", clean, calls, path.Clean)
	timedText("clean_messy", messy, calls, path.Clean)
	timedText("base", clean, calls, func(p string) string { return path.Base(path.Clean(p)) })
	timedText("dir", clean, calls, func(p string) string { return path.Dir(path.Clean(p)) })
	timedText("ext", clean, calls, func(p string) string { return path.Ext(path.Clean(p)) })

	length := 0
	started := time.Now()
	for i := 0; i < calls; i++ {
		length += len(path.Join(bases[i%variants], parts[i%variants]))
	}
	fmt.Printf("join %d ns per call (check %d)\n", perCall(started, calls), length)

	length = 0
	started = time.Now()
	for i := 0; i < calls; i++ {
		rel, err := filepath.Rel(starts[i%variants], targets[i%variants])
		if err == nil {
			length += len(rel)
		}
	}
	fmt.Printf("relative %d ns per call (check %d)\n", perCall(started, calls), length)

	length = 0
	started = time.Now()
	for i := 0; i < calls; i++ {
		name := names[i%variants]
		if filepath.IsLocal(name) {
			length += len(path.Join(bases[i%variants], name))
		}
	}
	fmt.Printf("under %d ns per call (check %d)\n", perCall(started, calls), length)
}
