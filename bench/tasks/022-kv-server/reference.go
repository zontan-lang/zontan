package main

import (
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"sync"
)

var keyPattern = regexp.MustCompile(`^[a-z0-9_-]{1,64}$`)

type store struct {
	mu   sync.Mutex
	data map[string]string
}

func reply(w http.ResponseWriter, status int, contentType string, body string) {
	w.Header().Set("Content-Type", contentType)
	w.WriteHeader(status)
	if status != http.StatusNoContent {
		io.WriteString(w, body)
	}
}

func text(w http.ResponseWriter, status int, body string) {
	reply(w, status, "text/plain; charset=utf-8", body)
}

func (s *store) list(w http.ResponseWriter, r *http.Request) {
	prefix := r.URL.Query().Get("prefix")
	s.mu.Lock()
	keys := []string{}
	for key := range s.data {
		if strings.HasPrefix(key, prefix) {
			keys = append(keys, key)
		}
	}
	s.mu.Unlock()
	sort.Strings(keys)
	quoted := make([]string, len(keys))
	for i, key := range keys {
		quoted[i] = strconv.Quote(key)
	}
	reply(w, 200, "application/json", fmt.Sprintf(`{"count":%d,"keys":[%s]}`, len(keys), strings.Join(quoted, ",")))
}

func (s *store) put(w http.ResponseWriter, r *http.Request, key string) {
	body, _ := io.ReadAll(r.Body)
	if len(body) == 0 {
		text(w, 400, "empty value")
		return
	}
	s.mu.Lock()
	_, existed := s.data[key]
	s.data[key] = string(body)
	s.mu.Unlock()
	if existed {
		text(w, 200, "replaced")
		return
	}
	text(w, 201, "created")
}

func (s *store) key(w http.ResponseWriter, r *http.Request, key string) {
	switch r.Method {
	case "GET", "PUT", "DELETE":
	default:
		text(w, 405, "method not allowed")
		return
	}
	if !keyPattern.MatchString(key) {
		text(w, 400, "bad key")
		return
	}
	if r.Method == "PUT" {
		s.put(w, r, key)
		return
	}
	s.mu.Lock()
	value, found := s.data[key]
	if r.Method == "DELETE" && found {
		delete(s.data, key)
	}
	s.mu.Unlock()
	switch {
	case !found:
		text(w, 404, "not found")
	case r.Method == "DELETE":
		text(w, 204, "")
	default:
		text(w, 200, value)
	}
}

func (s *store) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	path := r.URL.Path
	switch {
	case path == "/health":
		text(w, 200, "ok")
	case path == "/kv" && r.Method == "GET":
		s.list(w, r)
	case path == "/kv":
		text(w, 405, "method not allowed")
	case strings.HasPrefix(path, "/kv/"):
		s.key(w, r, path[4:])
	default:
		text(w, 404, "not found")
	}
}

func main() {
	port, err := strconv.Atoi(strings.Join(os.Args[1:], " "))
	if len(os.Args) != 2 || err != nil || port < 1 || port > 65535 {
		fmt.Fprintln(os.Stderr, "usage: kv <port>")
		os.Exit(2)
	}
	listener, err := net.Listen("tcp", fmt.Sprintf("127.0.0.1:%d", port))
	if err != nil {
		fmt.Fprintf(os.Stderr, "error: cannot listen on port %d: %v\n", port, err)
		os.Exit(1)
	}
	http.Serve(listener, &store{data: map[string]string{}})
}
