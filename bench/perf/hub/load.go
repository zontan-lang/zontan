package main

import (
	"fmt"
	"net"
	"os"
	"sort"
	"strconv"
	"strings"
	"sync/atomic"
	"time"
)

const probeEvery = 50

func main() {
	port, _ := strconv.Atoi(os.Args[1])
	clients, _ := strconv.Atoi(os.Args[2])
	seconds, _ := strconv.Atoi(os.Args[3])
	conns := make([]net.Conn, clients)
	for i := range conns {
		conn, err := net.Dial("tcp", fmt.Sprintf("127.0.0.1:%d", port))
		if err != nil {
			fmt.Println("connect failed:", err)
			os.Exit(1)
		}
		conns[i] = conn
	}
	var delivered atomic.Int64
	latencies := make(chan int64, 1<<20)
	for i, conn := range conns {
		go func(i int, conn net.Conn) {
			buffer := make([]byte, 65536)
			pending := ""
			for {
				n, err := conn.Read(buffer)
				if err != nil {
					return
				}
				pending += string(buffer[:n])
				lines := strings.Split(pending, "\n")
				pending = lines[len(lines)-1]
				lines = lines[:len(lines)-1]
				delivered.Add(int64(len(lines)))
				if i%probeEvery != 0 {
					continue
				}
				now := time.Now().UnixNano()
				for _, line := range lines {
					if sent, err := strconv.ParseInt(line, 10, 64); err == nil {
						select {
						case latencies <- now - sent:
						default:
						}
					}
				}
			}
		}(i, conn)
	}
	time.Sleep(time.Second)
	ticker := time.NewTicker(time.Millisecond)
	deadline := time.Now().Add(time.Duration(seconds) * time.Second)
	sent := 0
	for time.Now().Before(deadline) {
		<-ticker.C
		line := fmt.Sprintf("%d\n", time.Now().UnixNano())
		if _, err := conns[sent%clients].Write([]byte(line)); err != nil {
			fmt.Println("write failed:", err)
			os.Exit(1)
		}
		sent++
	}
	time.Sleep(2 * time.Second)
	close(latencies)
	var samples []int64
	for value := range latencies {
		samples = append(samples, value)
	}
	sort.Slice(samples, func(a, b int) bool { return samples[a] < samples[b] })
	percentile := func(p float64) float64 {
		if len(samples) == 0 {
			return -1
		}
		return float64(samples[int(float64(len(samples)-1)*p)]) / 1e6
	}
	fmt.Printf("sent=%d expected=%d delivered=%d p50_ms=%.2f p99_ms=%.2f\n", sent, sent*(clients-1), delivered.Load(),
		percentile(0.5), percentile(0.99))
}
