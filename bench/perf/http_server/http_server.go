package main

import (
	"bufio"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"strconv"
	"strings"
	"sync"
)

const modulus = 1000000007
const clients = 4

func handle(w http.ResponseWriter, r *http.Request) {
	received, _ := io.Copy(io.Discard, r.Body)
	body := fmt.Sprintf("{\"ok\": true, \"path\": \"%s\", \"received\": %d}", r.URL.Path, received)
	w.Header().Set("Content-Type", "application/json")
	io.WriteString(w, body)
}

func client(httpClient *http.Client, address string, id int, count int) (int64, error) {
	checksum := int64(0)
	for i := 0; i < count; i++ {
		body := fmt.Sprintf("{\"id\": %d, \"client\": %d}", i, id)
		url := fmt.Sprintf("http://%s/items/%d", address, i%100)
		response, err := httpClient.Post(url, "application/json", strings.NewReader(body))
		if err != nil {
			return 0, err
		}
		payload, err := io.ReadAll(response.Body)
		response.Body.Close()
		if err != nil {
			return 0, err
		}
		kind := int64(len(response.Header.Get("Content-Type")))
		checksum = (checksum*31 + int64(response.StatusCode) + int64(len(payload)) + kind) % modulus
	}
	return checksum, nil
}

func main() {
	line, _ := bufio.NewReader(os.Stdin).ReadString('\n')
	n, _ := strconv.Atoi(strings.TrimSpace(line))
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	go http.Serve(listener, http.HandlerFunc(handle))
	address := listener.Addr().String()
	httpClient := &http.Client{Transport: &http.Transport{MaxIdleConnsPerHost: clients}}
	sums := make([]int64, clients)
	errs := make([]error, clients)
	var group sync.WaitGroup
	for id := 0; id < clients; id++ {
		group.Add(1)
		go func() {
			defer group.Done()
			sums[id], errs[id] = client(httpClient, address, id, n/clients)
		}()
	}
	group.Wait()
	total := int64(0)
	for id := 0; id < clients; id++ {
		if errs[id] != nil {
			fmt.Fprintln(os.Stderr, errs[id])
			os.Exit(1)
		}
		total = (total + sums[id]) % modulus
	}
	fmt.Println(total)
}
