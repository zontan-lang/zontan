package main

import (
	"bufio"
	"fmt"
	"net"
	"os"
	"strconv"
	"strings"
	"sync"
)

const outboxLimit = 256

type hub struct {
	lock     sync.Mutex
	nextID   int
	outboxes map[int]chan string
}

func (h *hub) enter() (int, chan string) {
	h.lock.Lock()
	defer h.lock.Unlock()
	h.nextID++
	box := make(chan string, outboxLimit)
	h.outboxes[h.nextID] = box
	return h.nextID, box
}

func (h *hub) leave(id int) {
	h.lock.Lock()
	delete(h.outboxes, id)
	h.lock.Unlock()
}

func (h *hub) say(from int, text string) {
	h.lock.Lock()
	for id, box := range h.outboxes {
		if id == from {
			continue
		}
		select {
		case box <- text:
		default:
		}
	}
	h.lock.Unlock()
}

func deliver(conn net.Conn, box chan string, done chan struct{}) {
	for {
		select {
		case text := <-box:
			if _, err := conn.Write([]byte(text)); err != nil {
				return
			}
		case <-done:
			return
		}
	}
}

func handle(conn net.Conn, h *hub) {
	defer conn.Close()
	id, box := h.enter()
	done := make(chan struct{})
	go deliver(conn, box, done)
	buffer := make([]byte, 4096)
	for {
		n, err := conn.Read(buffer)
		if err != nil || n == 0 {
			break
		}
		h.say(id, string(buffer[:n]))
	}
	h.leave(id)
	close(done)
}

func main() {
	reader := bufio.NewReader(os.Stdin)
	line, _ := reader.ReadString('\n')
	port, _ := strconv.Atoi(strings.TrimSpace(line))
	listener, err := net.Listen("tcp", fmt.Sprintf("127.0.0.1:%d", port))
	if err != nil {
		panic(err)
	}
	h := &hub{outboxes: map[int]chan string{}}
	for {
		conn, err := listener.Accept()
		if err != nil {
			return
		}
		go handle(conn, h)
	}
}
