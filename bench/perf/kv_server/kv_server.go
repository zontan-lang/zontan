package main

import (
	"bufio"
	"fmt"
	"net/http"
	"os"
	"strconv"
	"strings"
	"sync"
)

func main() {
	reader := bufio.NewReader(os.Stdin)
	line, _ := reader.ReadString('\n')
	port, _ := strconv.Atoi(strings.TrimSpace(line))
	var lock sync.Mutex
	table := map[string]int{}
	http.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		path := r.URL.Path
		var value int
		lock.Lock()
		if strings.HasPrefix(path, "/get/") {
			value = table[path[5:]]
		} else {
			table[path]++
			value = table[path]
		}
		lock.Unlock()
		w.Header().Set("Content-Type", "application/json")
		fmt.Fprintf(w, "{\"ok\": true, \"value\": %d}", value)
	})
	if err := http.ListenAndServe(fmt.Sprintf("127.0.0.1:%d", port), nil); err != nil {
		panic(err)
	}
}
