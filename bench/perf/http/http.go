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
)

const modulus = 1000000007

func reply(request *http.Request, received int, i int64) *http.Response {
	body := fmt.Sprintf("{\"ok\": true, \"method\": \"%s\", \"path\": \"%s\", \"received\": %d}", request.Method, request.URL.Path, received)
	response := &http.Response{
		StatusCode:    201,
		ProtoMajor:    1,
		ProtoMinor:    1,
		Header:        http.Header{"Content-Type": {"application/json"}},
		Body:          io.NopCloser(strings.NewReader(body)),
		ContentLength: int64(len(body)),
	}
	if i%3 == 0 {
		response.StatusCode = 200
		response.ContentLength = -1
		response.TransferEncoding = []string{"chunked"}
	}
	return response
}

func run(n int64) (int64, error) {
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		return 0, err
	}
	defer listener.Close()
	url := "http://" + listener.Addr().String() + "/items"
	client, err := net.Dial("tcp", listener.Addr().String())
	if err != nil {
		return 0, err
	}
	defer client.Close()
	server, err := listener.Accept()
	if err != nil {
		return 0, err
	}
	defer server.Close()
	clientReader := bufio.NewReader(client)
	serverReader := bufio.NewReader(server)
	checksum := int64(0)
	for i := int64(0); i < n; i++ {
		body := fmt.Sprintf("{\"id\": %d, \"name\": \"item %d\", \"tags\": [\"a\", \"b\"]}", i, i)
		request, err := http.NewRequest("POST", url+"/"+strconv.FormatInt(i%100, 10), strings.NewReader(body))
		if err != nil {
			return 0, err
		}
		request.Header.Set("Content-Type", "application/json")
		request.Header.Set("Accept", "application/json")
		if err := request.Write(client); err != nil {
			return 0, err
		}
		incoming, err := http.ReadRequest(serverReader)
		if err != nil {
			return 0, err
		}
		received, err := io.ReadAll(incoming.Body)
		if err != nil {
			return 0, err
		}
		if err := reply(incoming, len(received), i).Write(server); err != nil {
			return 0, err
		}
		response, err := http.ReadResponse(clientReader, request)
		if err != nil {
			return 0, err
		}
		payload, err := io.ReadAll(response.Body)
		if err != nil {
			return 0, err
		}
		response.Body.Close()
		kind := int64(len(response.Header.Get("Content-Type")))
		checksum = (checksum*31 + int64(response.StatusCode) + int64(len(payload)) + kind) % modulus
	}
	return checksum, nil
}

func main() {
	line, _ := bufio.NewReader(os.Stdin).ReadString('\n')
	n, _ := strconv.ParseInt(strings.TrimSpace(line), 10, 64)
	checksum, err := run(n)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	fmt.Println(checksum)
}
