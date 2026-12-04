package main

import (
	"bufio"
	"crypto/tls"
	"crypto/x509"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"os"
	"strconv"
	"strings"
)

const uploadChunk = 65536

func fail(err error) {
	fmt.Fprintln(os.Stderr, err)
	os.Exit(1)
}

func fixtureConfig() *tls.Config {
	pem, err := os.ReadFile(os.Getenv("SSL_CERT_FILE"))
	if err != nil {
		fail(err)
	}
	roots := x509.NewCertPool()
	roots.AppendCertsFromPEM(pem)
	return &tls.Config{RootCAs: roots, CurvePreferences: []tls.CurveID{tls.X25519, tls.CurveP256}}
}

func dial(target string) (*tls.Conn, string) {
	parsed, err := url.Parse(target)
	if err != nil {
		fail(err)
	}
	config := fixtureConfig()
	config.ServerName = parsed.Hostname()
	conn, err := tls.Dial("tcp", net.JoinHostPort(parsed.Hostname(), parsed.Port()), config)
	if err != nil {
		fail(err)
	}
	return conn, parsed.Hostname()
}

func smallGets(target string, count int) string {
	client := &http.Client{Transport: &http.Transport{TLSClientConfig: fixtureConfig(), DisableKeepAlives: true}}
	received := 0
	for i := 0; i < count; i++ {
		response, err := client.Get(target)
		if err != nil {
			fail(err)
		}
		body, err := io.ReadAll(response.Body)
		response.Body.Close()
		if err != nil {
			fail(err)
		}
		received += len(body)
	}
	return fmt.Sprintf("%d gets, %d body bytes", count, received)
}

func download(target string, size int) string {
	conn, host := dial(target)
	defer conn.Close()
	fmt.Fprintf(conn, "GET /bytes/%d HTTP/1.1\r\nHost: %s\r\nConnection: close\r\n\r\n", size, host)
	buffer := make([]byte, 1<<16)
	received := 0
	for {
		n, err := conn.Read(buffer)
		received += n
		if err == io.EOF {
			break
		}
		if err != nil {
			fail(err)
		}
	}
	return fmt.Sprintf("downloaded %d bytes with the head", received)
}

func upload(target string, size int) string {
	conn, host := dial(target)
	defer conn.Close()
	block := make([]byte, uploadChunk)
	for i := range block {
		block[i] = byte(32 + i%95)
	}
	fmt.Fprintf(conn, "POST /sink HTTP/1.1\r\nHost: %s\r\nContent-Length: %d\r\nConnection: close\r\n\r\n", host, size)
	for sent := 0; sent < size; sent += uploadChunk {
		if _, err := conn.Write(block[:min(uploadChunk, size-sent)]); err != nil {
			fail(err)
		}
	}
	response, err := http.ReadResponse(bufio.NewReader(conn), nil)
	if err != nil {
		fail(err)
	}
	body, _ := io.ReadAll(response.Body)
	return "uploaded, server counted " + strings.TrimSpace(string(body))
}

func main() {
	if len(os.Args) != 4 {
		fail(fmt.Errorf("usage: https get <url> <count> | download <url> <bytes> | upload <url> <bytes>"))
	}
	amount, _ := strconv.Atoi(os.Args[3])
	switch os.Args[1] {
	case "get":
		fmt.Println(smallGets(os.Args[2], amount))
	case "download":
		fmt.Println(download(os.Args[2], amount))
	case "upload":
		fmt.Println(upload(os.Args[2], amount))
	default:
		fail(fmt.Errorf("unknown mode %s", os.Args[1]))
	}
}
