package main

import (
	"bytes"
	"compress/flate"
	"compress/gzip"
	"fmt"
	"math/rand"
	"os"
	"path/filepath"
	"runtime"
	"sort"
	"strings"
	"time"
)

const runs = 5

var levels = []int{1, 6, 9}

func fail(err error) {
	fmt.Fprintln(os.Stderr, err)
	os.Exit(1)
}

func gzipOf(data []byte, level int) []byte {
	var out bytes.Buffer
	out.Grow(len(data)/2 + 1024)
	w, err := gzip.NewWriterLevel(&out, level)
	if err != nil {
		fail(err)
	}
	w.Write(data)
	w.Close()
	return out.Bytes()
}

func gunzipOf(packed []byte, size int) []byte {
	r, err := gzip.NewReader(bytes.NewReader(packed))
	if err != nil {
		fail(err)
	}
	var out bytes.Buffer
	out.Grow(size)
	if _, err := out.ReadFrom(r); err != nil {
		fail(err)
	}
	return out.Bytes()
}

func deflateOf(data []byte, level int) []byte {
	var out bytes.Buffer
	out.Grow(len(data)/2 + 1024)
	w, err := flate.NewWriter(&out, level)
	if err != nil {
		fail(err)
	}
	w.Write(data)
	w.Close()
	return out.Bytes()
}

func inflateOf(packed []byte, size int) []byte {
	r := flate.NewReader(bytes.NewReader(packed))
	var out bytes.Buffer
	out.Grow(size)
	if _, err := out.ReadFrom(r); err != nil {
		fail(err)
	}
	return out.Bytes()
}

func best(work func()) float64 {
	fastest := 1e18
	for i := 0; i < runs; i++ {
		started := time.Now()
		work()
		fastest = min(fastest, time.Since(started).Seconds())
	}
	return fastest
}

func measureFile(path string) {
	data, err := os.ReadFile(path)
	if err != nil {
		fail(err)
	}
	name := filepath.Base(path)
	for _, level := range levels {
		packed := gzipOf(data, level)
		if !bytes.Equal(gunzipOf(packed, len(data)), data) {
			fail(fmt.Errorf("%s level %d: round trip differs", name, level))
		}
		raw := deflateOf(data, level)
		gz := best(func() { gzipOf(data, level) })
		ungz := best(func() { gunzipOf(packed, len(data)) })
		fl := best(func() { deflateOf(data, level) })
		infl := best(func() { inflateOf(raw, len(data)) })
		mb := float64(len(data)) / 1e6
		fmt.Printf("%s\t%d\t%d\t%d\t%.4f\t%.4f\t%.4f\t%.4f\t%.0f\t%.0f\n", name, level, len(data), len(packed), gz, ungz, fl, infl, mb/gz, mb/ungz)
	}
}

func measureSmall(path string, size int, calls int) {
	data, err := os.ReadFile(path)
	if err != nil {
		fail(err)
	}
	piece := data[:size]
	packed := gzipOf(piece, 6)
	gz := best(func() {
		for i := 0; i < calls; i++ {
			gzipOf(piece, 6)
		}
	})
	ungz := best(func() {
		for i := 0; i < calls; i++ {
			gunzipOf(packed, size)
		}
	})
	fmt.Printf("%s[:%d]\t6\t%d\t%d\tgzip %.0f ns\tgunzip %.0f ns\n", filepath.Base(path), size, size, len(packed), gz/float64(calls)*1e9, ungz/float64(calls)*1e9)
}

func jsonLog(size int) []byte {
	rng := rand.New(rand.NewSource(42))
	words := []string{"alpha", "beta", "gamma", "delta", "error", "warn", "info", "debug", "user", "order", "payment", "cache", "timeout", "retry", "GET", "POST", "/api/v1/items", "/api/v1/users", "/health", "ok", "failed"}
	var out bytes.Buffer
	for out.Len() < size {
		fmt.Fprintf(&out, "{\"ts\":%d,\"level\":\"%s\",\"route\":\"%s\",\"user\":%d,\"ms\":%.3f,\"msg\":\"%s %s %s\"}\n",
			1764300000000+rng.Int63n(1_000_000_000), words[4+rng.Intn(4)], words[16+rng.Intn(3)], rng.Intn(100000), rng.Float64()*900,
			words[rng.Intn(len(words))], words[rng.Intn(len(words))], words[rng.Intn(len(words))])
	}
	return out.Bytes()[:size]
}

func goSource(size int) []byte {
	var files []string
	filepath.Walk(filepath.Join(runtime.GOROOT(), "src"), func(path string, info os.FileInfo, err error) error {
		if err == nil && strings.HasSuffix(path, ".go") && !strings.Contains(path, "testdata") {
			files = append(files, path)
		}
		return nil
	})
	sort.Strings(files)
	var out bytes.Buffer
	for _, f := range files {
		if out.Len() >= size {
			break
		}
		b, _ := os.ReadFile(f)
		out.Write(b)
	}
	return out.Bytes()[:size]
}

func prefix(path string, size int) []byte {
	b, err := os.ReadFile(path)
	if err != nil {
		fail(err)
	}
	return b[:min(size, len(b))]
}

func zontanSource(repo string) []byte {
	files, _ := filepath.Glob(filepath.Join(repo, "compiler", "*.zt"))
	sort.Strings(files)
	var out bytes.Buffer
	for _, f := range files {
		b, _ := os.ReadFile(f)
		out.Write(b)
	}
	return out.Bytes()
}

func writeCorpus(dir string, repo string) {
	os.MkdirAll(dir, 0o755)
	random := make([]byte, 8<<20)
	rand.New(rand.NewSource(7)).Read(random)
	files := map[string][]byte{
		"zt_source": zontanSource(repo),
		"go_source": goSource(16 << 20),
		"json_log":  jsonLog(16 << 20),
		"go_binary": prefix(filepath.Join(runtime.GOROOT(), "bin", "go"), 16<<20),
		"random":    random,
	}
	for name, data := range files {
		if err := os.WriteFile(filepath.Join(dir, name), data, 0o644); err != nil {
			fail(err)
		}
	}
}

func writePacked(path string) {
	data, err := os.ReadFile(path)
	if err != nil {
		fail(err)
	}
	for _, level := range levels {
		os.WriteFile(fmt.Sprintf("%s.%d.gz", path, level), gzipOf(data, level), 0o644)
		os.WriteFile(fmt.Sprintf("%s.%d.raw", path, level), deflateOf(data, level), 0o644)
	}
}

func writeSmallPacked(path string) {
	data, err := os.ReadFile(path)
	if err != nil {
		fail(err)
	}
	for _, size := range []int{1024, 65536} {
		os.WriteFile(fmt.Sprintf("%s.%d.small.gz", path, size), gzipOf(data[:size], 6), 0o644)
	}
}

func main() {
	args := os.Args[1:]
	if len(args) >= 2 && args[0] == "pack" {
		for _, path := range args[1:] {
			writePacked(path)
		}
		writeSmallPacked(args[1])
		return
	}
	if len(args) == 3 && args[0] == "corpus" {
		writeCorpus(args[1], args[2])
		return
	}
	if len(args) < 2 || args[0] != "measure" {
		fmt.Fprintln(os.Stderr, "usage: deflate corpus <dir> <repo> | deflate measure <file>... ")
		os.Exit(1)
	}
	fmt.Println("file\tlevel\tbytes\tgzip bytes\tgzip s\tgunzip s\tdeflate s\tinflate s\tgzip MB/s\tgunzip MB/s")
	for _, path := range args[1:] {
		measureFile(path)
	}
	measureSmall(args[1], 1024, 20000)
	measureSmall(args[1], 65536, 500)
}
