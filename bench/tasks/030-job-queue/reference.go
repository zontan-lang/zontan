package main

import (
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"strconv"
	"strings"
	"sync"
	"time"
)

type job struct {
	n     int
	state string
	done  chan struct{}
}

type queue struct {
	lock    sync.Mutex
	jobs    map[int]*job
	waiting chan int
}

func parseInt(text string, low, high int) (int, bool) {
	if text == "" {
		return 0, false
	}
	for _, c := range text {
		if c < '0' || c > '9' {
			return 0, false
		}
	}
	value, err := strconv.Atoi(text)
	if err != nil || value < low || value > high {
		return 0, false
	}
	return value, true
}

func (q *queue) worker() {
	for id := range q.waiting {
		q.lock.Lock()
		j := q.jobs[id]
		j.state = "running"
		q.lock.Unlock()
		time.Sleep(time.Duration(j.n) * time.Millisecond)
		q.lock.Lock()
		j.state = "done"
		q.lock.Unlock()
		close(j.done)
	}
}

func (q *queue) view(id int, j *job) map[string]any {
	q.lock.Lock()
	defer q.lock.Unlock()
	var result any
	if j.state == "done" {
		result = j.n * j.n
	}
	return map[string]any{"id": id, "state": j.state, "result": result}
}

func reply(w http.ResponseWriter, status int, body string) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	io.WriteString(w, body)
}

func (q *queue) submit(w http.ResponseWriter, r *http.Request) {
	body, _ := io.ReadAll(r.Body)
	n, ok := parseInt(string(body), 1, 2000)
	if !ok {
		reply(w, 400, "bad duration")
		return
	}
	q.lock.Lock()
	id := len(q.jobs) + 1
	q.jobs[id] = &job{n: n, state: "queued", done: make(chan struct{})}
	q.lock.Unlock()
	q.waiting <- id
	reply(w, 202, fmt.Sprintf("{\"id\":%d}", id))
}

func (q *queue) show(w http.ResponseWriter, r *http.Request) {
	id, ok := parseInt(strings.TrimPrefix(r.URL.Path, "/jobs/"), 1, 1<<62)
	wait, hasWait := 0, r.URL.Query().Has("wait")
	if hasWait {
		wait, ok = parseInt(r.URL.Query().Get("wait"), 0, 10000)
		if !ok {
			reply(w, 400, "bad wait")
			return
		}
		_, idOk := parseInt(strings.TrimPrefix(r.URL.Path, "/jobs/"), 1, 1<<62)
		ok = idOk
	}
	q.lock.Lock()
	j := q.jobs[id]
	q.lock.Unlock()
	if !ok || j == nil {
		reply(w, 404, "no such job")
		return
	}
	if wait > 0 {
		select {
		case <-j.done:
		case <-time.After(time.Duration(wait) * time.Millisecond):
		}
	}
	encoded, _ := json.Marshal(q.view(id, j))
	reply(w, 200, string(encoded))
}

func usage() {
	fmt.Fprintln(os.Stderr, "usage: jobs <port> <workers>")
	os.Exit(2)
}

func main() {
	if len(os.Args) != 3 {
		usage()
	}
	port, portOk := parseInt(os.Args[1], 1, 65535)
	workers, workersOk := parseInt(os.Args[2], 1, 64)
	if !portOk || !workersOk {
		usage()
	}
	q := &queue{jobs: map[int]*job{}, waiting: make(chan int, 1<<20)}
	for i := 0; i < workers; i++ {
		go q.worker()
	}
	mux := http.NewServeMux()
	mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		path := r.URL.Path
		switch {
		case path == "/health":
			reply(w, 200, "ok")
		case path == "/jobs":
			if r.Method != "POST" {
				reply(w, 405, "method not allowed")
				return
			}
			q.submit(w, r)
		case strings.HasPrefix(path, "/jobs/"):
			if r.Method != "GET" {
				reply(w, 405, "method not allowed")
				return
			}
			q.show(w, r)
		default:
			reply(w, 404, "not found")
		}
	})
	listener, err := net.Listen("tcp", fmt.Sprintf("127.0.0.1:%d", port))
	if err != nil {
		fmt.Fprintf(os.Stderr, "error: cannot listen on port %d: %v\n", port, err)
		os.Exit(1)
	}
	http.Serve(listener, mux)
}
