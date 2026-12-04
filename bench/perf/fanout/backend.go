package main

import (
	"fmt"
	"net/http"
	"os"
	"strconv"
	"strings"
	"time"
)

func main() {
	port := os.Args[1]
	delay, _ := strconv.Atoi(os.Args[2])
	pad := strings.Repeat("x", 200)
	http.HandleFunc("/item/", func(w http.ResponseWriter, r *http.Request) {
		time.Sleep(time.Duration(delay) * time.Millisecond)
		id := strings.TrimPrefix(r.URL.Path, "/item/")
		w.Header().Set("Content-Type", "application/json")
		fmt.Fprintf(w, "{\"id\": %s, \"name\": \"item %s\", \"pad\": \"%s\"}", id, id, pad)
	})
	if err := http.ListenAndServe("127.0.0.1:"+port, nil); err != nil {
		panic(err)
	}
}
