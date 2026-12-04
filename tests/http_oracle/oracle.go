package main

import (
	"bufio"
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"os/exec"
	"strconv"
	"strings"
	"time"
)

var lengths = []int{0, 1, 4095, 4096, 4097, 65535, 65536, 65537, 64 << 20, 64<<20 + 1}

var unevenPieces = []int{1, 7, 4093, 4096, 65537, 3}

var packedPieces = []int{1, 7, 13, 3, 250}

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

func summary(data []byte) string {
	digest := sha256.Sum256(data)
	return fmt.Sprintf("%d %s", len(data), hex.EncodeToString(digest[:]))
}

func pieces(data []byte) [][]byte {
	return cut(data, unevenPieces)
}

func cut(data []byte, sizes []int) [][]byte {
	var out [][]byte
	for at, i := 0, 0; at < len(data); i++ {
		end := min(at+sizes[i%len(sizes)], len(data))
		out = append(out, data[at:end])
		at = end
	}
	return out
}

func serveSized(w http.ResponseWriter, data []byte) {
	w.Header().Set("Content-Length", strconv.Itoa(len(data)))
	w.Write(data)
}

func serveChunked(w http.ResponseWriter, data []byte) {
	flusher := w.(http.Flusher)
	for _, piece := range pieces(data) {
		w.Write(piece)
		flusher.Flush()
	}
}

func serveUntilClose(w http.ResponseWriter, data []byte) {
	conn, out, err := w.(http.Hijacker).Hijack()
	if err != nil {
		return
	}
	defer conn.Close()
	out.WriteString("HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n")
	out.Write(data)
	out.Flush()
}

func servePacked(w http.ResponseWriter, data []byte) {
	conn, out, err := w.(http.Hijacker).Hijack()
	if err != nil {
		return
	}
	defer conn.Close()
	out.WriteString("HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n\r\n")
	for _, piece := range cut(data, packedPieces) {
		fmt.Fprintf(out, "%x\r\n%s\r\n", len(piece), piece)
	}
	out.WriteString("0\r\n\r\n")
	out.Flush()
}

func handler(w http.ResponseWriter, r *http.Request) {
	parts := strings.Split(strings.Trim(r.URL.Path, "/"), "/")
	n, err := strconv.Atoi(parts[len(parts)-1])
	if len(parts) != 2 || err != nil {
		http.NotFound(w, r)
		return
	}
	data := patterned(n)
	switch parts[0] {
	case "sized":
		serveSized(w, data)
	case "chunked":
		serveChunked(w, data)
	case "close":
		serveUntilClose(w, data)
	case "packed":
		servePacked(w, data)
	default:
		http.NotFound(w, r)
	}
}

type checker struct{ cases, mismatches int }

func (c *checker) expect(label, want, got string) {
	c.cases++
	if want != got {
		c.mismatches++
		fmt.Printf("mismatch %s: want %q, got %q\n", label, want, got)
	}
}

func zontanClient(c *checker, peer string) {
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		panic(err)
	}
	go http.Serve(listener, http.HandlerFunc(handler))
	base := "http://" + listener.Addr().String()
	var urls, labels, wants []string
	for _, mode := range []string{"sized", "chunked", "close", "packed"} {
		for _, n := range lengths {
			urls = append(urls, fmt.Sprintf("%s/%s/%d", base, mode, n))
			labels = append(labels, fmt.Sprintf("zontan client %s %d", mode, n))
			wants = append(wants, "200 "+summary(patterned(n)))
		}
	}
	command := exec.Command(peer, "client")
	command.Stdin = strings.NewReader(strings.Join(urls, "\n") + "\n")
	command.Stderr = os.Stderr
	output, err := command.Output()
	if err != nil {
		fmt.Printf("zontan client failed: %v\n", err)
		c.mismatches++
	}
	lines := strings.Split(strings.TrimRight(string(output), "\n"), "\n")
	for i := range urls {
		got := ""
		if i < len(lines) {
			got = lines[i]
		}
		c.expect(labels[i], wants[i], got)
	}
}

type onlyReader struct{ io.Reader }

func unevenReader(data []byte) io.Reader {
	var readers []io.Reader
	for _, piece := range pieces(data) {
		readers = append(readers, bytes.NewReader(piece))
	}
	return onlyReader{io.MultiReader(readers...)}
}

func post(client *http.Client, url string, body io.Reader, length int64) (string, error) {
	request, err := http.NewRequest("POST", url, body)
	if err != nil {
		return "", err
	}
	request.ContentLength = length
	response, err := client.Do(request)
	if err != nil {
		return "", err
	}
	defer response.Body.Close()
	reply, err := io.ReadAll(response.Body)
	if err != nil {
		return "", err
	}
	header := response.Header.Get("X-Length") + " " + response.Header.Get("X-Sha256")
	return fmt.Sprintf("%d %s | %s", response.StatusCode, header, summary(reply)), nil
}

func lyingUpload(address string, header string) {
	conn, err := net.Dial("tcp", address)
	if err != nil {
		return
	}
	defer conn.Close()
	fmt.Fprintf(conn, "POST /sized HTTP/1.1\r\nHost: oracle\r\n%s\r\n\r\n", header)
	for range 64 {
		conn.Write([]byte{'x'})
		time.Sleep(time.Millisecond)
	}
}

func cutShortPart(failure string) string {
	const wanted = "closed before the request was complete"
	if strings.Contains(failure, wanted) {
		return wanted
	}
	return failure
}

func zontanServer(c *checker, peer string) {
	command := exec.Command(peer, "server")
	stderr, err := command.StderrPipe()
	if err != nil {
		panic(err)
	}
	if err := command.Start(); err != nil {
		panic(err)
	}
	lines := bufio.NewReader(stderr)
	first, _ := lines.ReadString('\n')
	failures := make(chan string, 16)
	go func() {
		for {
			line, err := lines.ReadString('\n')
			if err != nil {
				return
			}
			os.Stderr.WriteString(line)
			failures <- strings.TrimSpace(line)
		}
	}()
	port := strings.TrimSpace(strings.TrimPrefix(first, "port "))
	base := "http://127.0.0.1:" + port
	client := &http.Client{Transport: &http.Transport{DisableKeepAlives: true, DisableCompression: true}}
	for _, header := range []string{"Content-Length: 999999999999999999", "Transfer-Encoding: chunked\r\n\r\nfffffffffffff"} {
		lyingUpload("127.0.0.1:"+port, header)
		got := "no error reported"
		select {
		case got = <-failures:
		case <-time.After(10 * time.Second):
		}
		c.expect("zontan server lying "+strings.TrimSuffix(strings.Fields(header)[0], ":"), "closed before the request was complete", cutShortPart(got))
	}
	for _, n := range lengths {
		data := patterned(n)
		want := fmt.Sprintf("200 %s | %s", summary(data), summary(data))
		got, err := post(client, base+"/sized", bytes.NewReader(data), int64(n))
		if err != nil {
			got = "err " + err.Error()
		}
		c.expect(fmt.Sprintf("zontan server sized %d", n), want, got)
		got, err = post(client, base+"/chunked", unevenReader(data), -1)
		if err != nil {
			got = "err " + err.Error()
		}
		c.expect(fmt.Sprintf("zontan server chunked %d", n), want, got)
	}
	post(client, base+"/quit", bytes.NewReader(nil), 0)
	command.Wait()
}

func main() {
	if len(os.Args) != 2 {
		fmt.Fprintln(os.Stderr, "usage: go run oracle.go <peer binary>")
		os.Exit(2)
	}
	c := &checker{}
	zontanClient(c, os.Args[1])
	zontanServer(c, os.Args[1])
	fmt.Printf("http oracle: %d cases, %d mismatches\n", c.cases, c.mismatches)
	if c.mismatches > 0 {
		os.Exit(1)
	}
}
