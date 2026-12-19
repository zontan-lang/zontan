package main

import (
	"fmt"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"unicode/utf8"
)

var types = map[string]string{
	"html": "text/html; charset=utf-8", "htm": "text/html; charset=utf-8", "css": "text/css",
	"js": "text/javascript", "json": "application/json", "txt": "text/plain; charset=utf-8",
	"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "svg": "image/svg+xml",
}

func usage() {
	fmt.Fprintln(os.Stderr, "usage: files <port> <root>")
	os.Exit(2)
}

func fail(err error) {
	fmt.Fprintln(os.Stderr, "error:", err)
	os.Exit(1)
}

func hexValue(b byte) int {
	switch {
	case b >= '0' && b <= '9':
		return int(b - '0')
	case b >= 'a' && b <= 'f':
		return int(b-'a') + 10
	case b >= 'A' && b <= 'F':
		return int(b-'A') + 10
	}
	return -1
}

func decode(text string) (string, bool) {
	out := make([]byte, 0, len(text))
	for i := 0; i < len(text); i++ {
		if text[i] != '%' {
			out = append(out, text[i])
			continue
		}
		if i+2 >= len(text) {
			return "", false
		}
		high, low := hexValue(text[i+1]), hexValue(text[i+2])
		if high < 0 || low < 0 {
			return "", false
		}
		out = append(out, byte(high*16+low))
		i += 2
	}
	return string(out), utf8.Valid(out)
}

func contentType(name string) string {
	dot := strings.LastIndex(name, ".")
	if dot <= 0 {
		return "application/octet-stream"
	}
	if kind, ok := types[strings.ToLower(name[dot+1:])]; ok {
		return kind
	}
	return "application/octet-stream"
}

func locate(root, target string) (int, string) {
	path, _, _ := strings.Cut(target, "?")
	decoded, ok := decode(path)
	if !ok {
		return 400, ""
	}
	if strings.Contains(decoded, "\x00") {
		return 404, ""
	}
	var parts []string
	for _, part := range strings.Split(decoded, "/") {
		switch part {
		case "", ".":
		case "..":
			if len(parts) == 0 {
				return 404, ""
			}
			parts = parts[:len(parts)-1]
		default:
			parts = append(parts, part)
		}
	}
	file := filepath.Join(append([]string{root}, parts...)...)
	if info, err := os.Stat(file); err == nil && info.IsDir() {
		file = filepath.Join(file, "index.html")
	}
	if info, err := os.Stat(file); err != nil || !info.Mode().IsRegular() {
		return 404, ""
	}
	return 200, file
}

func handler(root string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Connection", "close")
		if r.Method != http.MethodGet {
			w.Header().Set("Allow", "GET")
			w.WriteHeader(405)
			return
		}
		status, file := locate(root, r.RequestURI)
		if status != 200 {
			w.WriteHeader(status)
			return
		}
		body, err := os.ReadFile(file)
		if err != nil {
			w.WriteHeader(404)
			return
		}
		w.Header().Set("Content-Type", contentType(file))
		w.Header().Set("Content-Length", strconv.Itoa(len(body)))
		w.Write(body)
	}
}

func main() {
	if len(os.Args) != 3 {
		usage()
	}
	port, err := strconv.Atoi(os.Args[1])
	if err != nil || port < 1 || port > 65535 || strings.HasPrefix(os.Args[1], "+") {
		usage()
	}
	root := os.Args[2]
	if info, err := os.Stat(root); err != nil || !info.IsDir() {
		fail(fmt.Errorf("%s: not a directory", root))
	}
	listener, err := net.Listen("tcp", fmt.Sprintf("127.0.0.1:%d", port))
	if err != nil {
		fail(err)
	}
	fail(http.Serve(listener, handler(root)))
}
