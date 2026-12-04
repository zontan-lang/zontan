package main

import (
	"context"
	"fmt"
	"net"
	"net/http"
	"os"
	"os/signal"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"
)

var namePattern = regexp.MustCompile(`^[a-z0-9_-]{1,32}$`)
var countPattern = regexp.MustCompile(`^[1-9][0-9]*$`)

type tally struct {
	mu      sync.Mutex
	allowed map[string]bool
	counts  map[string]int
}

func usage() {
	fmt.Fprintln(os.Stderr, "usage: tally <port> <config> <state>")
	os.Exit(2)
}

func fail(err error) {
	fmt.Fprintf(os.Stderr, "error: %v\n", err)
	os.Exit(1)
}

func loadConfig(path string) (map[string]bool, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	names := map[string]bool{}
	for _, line := range strings.Split(string(data), "\n") {
		name := strings.Trim(line, " \t\r")
		if name == "" {
			continue
		}
		if !namePattern.MatchString(name) {
			return nil, fmt.Errorf("%s: not a name: %q", path, name)
		}
		names[name] = true
	}
	return names, nil
}

func loadState(path string) (map[string]int, error) {
	data, err := os.ReadFile(path)
	if os.IsNotExist(err) {
		return map[string]int{}, nil
	}
	if err != nil {
		return nil, err
	}
	counts := map[string]int{}
	for _, line := range strings.Split(string(data), "\n") {
		if line == "" {
			continue
		}
		parts := strings.Split(line, " ")
		if len(parts) != 2 || !namePattern.MatchString(parts[0]) || !countPattern.MatchString(parts[1]) {
			return nil, fmt.Errorf("%s: bad line: %q", path, line)
		}
		if _, seen := counts[parts[0]]; seen {
			return nil, fmt.Errorf("%s: %s appears twice", path, parts[0])
		}
		count, err := strconv.Atoi(parts[1])
		if err != nil {
			return nil, fmt.Errorf("%s: bad count: %q", path, line)
		}
		counts[parts[0]] = count
	}
	return counts, nil
}

func (t *tally) hit(name string) (int, bool) {
	t.mu.Lock()
	defer t.mu.Unlock()
	if !t.allowed[name] {
		return 0, false
	}
	t.counts[name]++
	return t.counts[name], true
}

func (t *tally) count(name string) int {
	t.mu.Lock()
	defer t.mu.Unlock()
	return t.counts[name]
}

func (t *tally) allow(names map[string]bool) {
	t.mu.Lock()
	defer t.mu.Unlock()
	t.allowed = names
}

func (t *tally) stateText() string {
	t.mu.Lock()
	defer t.mu.Unlock()
	names := make([]string, 0, len(t.counts))
	for name, count := range t.counts {
		if count >= 1 {
			names = append(names, name)
		}
	}
	sort.Strings(names)
	var out strings.Builder
	for _, name := range names {
		fmt.Fprintf(&out, "%s %d\n", name, t.counts[name])
	}
	return out.String()
}

func reply(w http.ResponseWriter, status int, body string) {
	w.Header().Set("Content-Type", "text/plain")
	w.Header().Set("Connection", "close")
	w.WriteHeader(status)
	fmt.Fprint(w, body)
}

func (t *tally) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	path := r.URL.Path
	switch {
	case r.Method == "POST" && strings.HasPrefix(path, "/hit/"):
		name := strings.TrimPrefix(path, "/hit/")
		if !namePattern.MatchString(name) {
			reply(w, 400, "bad name")
			return
		}
		count, ok := t.hit(name)
		if !ok {
			reply(w, 403, "not allowed")
			return
		}
		reply(w, 200, strconv.Itoa(count))
	case r.Method == "GET" && strings.HasPrefix(path, "/count/"):
		name := strings.TrimPrefix(path, "/count/")
		if !namePattern.MatchString(name) {
			reply(w, 400, "bad name")
			return
		}
		reply(w, 200, strconv.Itoa(t.count(name)))
	default:
		reply(w, 404, "not found")
	}
}

func main() {
	signals := make(chan os.Signal, 4)
	signal.Notify(signals, syscall.SIGHUP, syscall.SIGTERM, syscall.SIGINT)
	if len(os.Args) != 4 {
		usage()
	}
	port, err := strconv.Atoi(os.Args[1])
	if err != nil || port < 1 || port > 65535 {
		usage()
	}
	config, state := os.Args[2], os.Args[3]
	allowed, err := loadConfig(config)
	if err != nil {
		fail(err)
	}
	counts, err := loadState(state)
	if err != nil {
		fail(err)
	}
	listener, err := net.Listen("tcp", fmt.Sprintf("127.0.0.1:%d", port))
	if err != nil {
		fail(err)
	}
	t := &tally{allowed: allowed, counts: counts}
	server := &http.Server{Handler: t, ReadTimeout: 5 * time.Second}
	go server.Serve(listener)
	for received := range signals {
		if received != syscall.SIGHUP {
			break
		}
		names, err := loadConfig(config)
		if err != nil {
			fmt.Fprintf(os.Stderr, "reload failed, keeping the old names: %v\n", err)
			continue
		}
		t.allow(names)
	}
	ctx, cancel := context.WithTimeout(context.Background(), time.Second)
	defer cancel()
	server.Shutdown(ctx)
	if err := os.WriteFile(state, []byte(t.stateText()), 0o644); err != nil {
		fail(err)
	}
}
