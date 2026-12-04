package main

import (
	"fmt"
	"io"
	"net/http"
	"os"
	"strconv"
)

func patterned(n int) []byte {
	out := make([]byte, n)
	state := uint32(n) | 1
	for i := range out {
		state ^= state << 13
		state ^= state >> 17
		state ^= state << 5
		out[i] = byte(state)
	}
	return out
}

func serve(port string, size int) {
	body := patterned(size)
	http.HandleFunc("/sized", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Length", strconv.Itoa(len(body)))
		w.Write(body)
	})
	http.HandleFunc("/chunked", func(w http.ResponseWriter, r *http.Request) {
		flusher := w.(http.Flusher)
		for at := 0; at < len(body); at += 1 << 20 {
			w.Write(body[at:min(at+1<<20, len(body))])
			flusher.Flush()
		}
	})
	panic(http.ListenAndServe("127.0.0.1:"+port, nil))
}

func get(url string, count int) {
	total, last := 0, byte(0)
	for i := 0; i < count; i++ {
		response, err := http.Get(url)
		if err != nil {
			panic(err)
		}
		body, err := io.ReadAll(response.Body)
		response.Body.Close()
		if err != nil || response.StatusCode != 200 {
			panic(fmt.Sprintf("GET %s: status %d, %v", url, response.StatusCode, err))
		}
		total += len(body)
		last = body[len(body)-1]
	}
	fmt.Printf("%d gets, %d bytes, last byte %d\n", count, total, last)
}

func main() {
	if len(os.Args) != 4 {
		panic("usage: download serve <port> <bytes> | download get <url> <count>")
	}
	n, err := strconv.Atoi(os.Args[3])
	if err != nil {
		panic(err)
	}
	if os.Args[1] == "serve" {
		serve(os.Args[2], n)
	} else {
		get(os.Args[2], n)
	}
}
