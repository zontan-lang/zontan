package main

import (
	"fmt"
	"net/url"
	"os"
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

func timed(name string, calls int, f func(int) int) {
	check := 0
	started := time.Now()
	for i := 0; i < calls; i++ {
		check += f(i % variants)
	}
	fmt.Printf("%s %d ns per call (check %d)\n", name, perCall(started, calls), check)
}

func main() {
	if len(os.Args) != 2 {
		fmt.Fprintln(os.Stderr, "usage: url <calls>")
		os.Exit(2)
	}
	calls, _ := strconv.Atoi(os.Args[1])
	longURLs := spread("https://api.example.com:8443/v1/users/42/orders?status=open&page=3&q=caf%C3%A9+au+lait#top", "users")
	shortURLs := spread("http://example.com/", "example")
	bases := spread("https://api.example.com/v1/users/42/orders/list", "users")
	texts := spread("The quick brown fox jumps over the lazy dog, café & crème = 100% / ok?", "quick")
	encoded := make([]string, variants)
	for i, text := range texts {
		encoded[i] = url.PathEscape(text)
	}
	queries := spread("status=open&page=3&q=caf%C3%A9+au+lait&x=1", "open")
	values := make([]url.Values, variants)
	for i, open := range spread("open", "open") {
		values[i] = url.Values{"status": {open}, "page": {"3"}, "q": {"café au lait"}, "x": {"1"}}
	}
	reference, _ := url.Parse("../../items/7?x=1")

	timed("parse", calls, func(i int) int {
		u, err := url.Parse(longURLs[i])
		if err != nil {
			return 0
		}
		port, _ := strconv.Atoi(u.Port())
		return len(u.EscapedPath()) + port
	})
	timed("parse_short", calls, func(i int) int {
		u, err := url.Parse(shortURLs[i])
		if err != nil {
			return 0
		}
		return len(u.Hostname())
	})
	timed("resolve", calls, func(i int) int {
		base, err := url.Parse(bases[i])
		if err != nil {
			return 0
		}
		return len(base.ResolveReference(reference).String())
	})
	timed("encode", calls, func(i int) int { return len(url.PathEscape(texts[i])) })
	timed("decode", calls, func(i int) int {
		text, _ := url.PathUnescape(encoded[i])
		return len(text)
	})
	timed("pairs", calls, func(i int) int {
		found, _ := url.ParseQuery(queries[i])
		return len(found)
	})
	timed("value", calls, func(i int) int {
		found, _ := url.ParseQuery(queries[i])
		return len(found.Get("q"))
	})
	timed("text", calls, func(i int) int { return len(values[i].Encode()) })
}
