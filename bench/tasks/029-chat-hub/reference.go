package main

import (
	"fmt"
	"net"
	"os"
	"strconv"
	"strings"
	"sync"
)

const outboxLimit = 4096

type member struct {
	conn   net.Conn
	lock   sync.Mutex
	ready  *sync.Cond
	outbox []string
	open   bool
}

func newMember(conn net.Conn) *member {
	m := &member{conn: conn, open: true}
	m.ready = sync.NewCond(&m.lock)
	return m
}

func (m *member) offer(line string) {
	m.lock.Lock()
	if len(m.outbox) < outboxLimit {
		m.outbox = append(m.outbox, line)
		m.ready.Signal()
	}
	m.lock.Unlock()
}

func (m *member) deliver() {
	for {
		m.lock.Lock()
		for m.open && len(m.outbox) == 0 {
			m.ready.Wait()
		}
		if !m.open {
			m.lock.Unlock()
			return
		}
		lines := m.outbox
		m.outbox = nil
		m.lock.Unlock()
		if _, err := m.conn.Write([]byte(strings.Join(lines, "\n") + "\n")); err != nil {
			return
		}
	}
}

func (m *member) close() {
	m.lock.Lock()
	m.open = false
	m.ready.Signal()
	m.lock.Unlock()
}

var (
	roomLock sync.Mutex
	room     = map[*member]bool{}
)

func say(sender *member, line string) {
	roomLock.Lock()
	others := make([]*member, 0, len(room))
	for m := range room {
		if m != sender {
			others = append(others, m)
		}
	}
	roomLock.Unlock()
	for _, m := range others {
		m.offer(line)
	}
}

func handle(conn net.Conn) {
	defer conn.Close()
	m := newMember(conn)
	roomLock.Lock()
	room[m] = true
	roomLock.Unlock()
	go m.deliver()
	buffer := make([]byte, 65536)
	pending := ""
	for {
		n, err := conn.Read(buffer)
		if n > 0 {
			parts := strings.Split(pending+string(buffer[:n]), "\n")
			pending = parts[len(parts)-1]
			for _, line := range parts[:len(parts)-1] {
				say(m, line)
			}
		}
		if err != nil {
			break
		}
	}
	roomLock.Lock()
	delete(room, m)
	roomLock.Unlock()
	m.close()
}

func usage() {
	fmt.Fprintln(os.Stderr, "usage: chat <port>")
	os.Exit(2)
}

func main() {
	if len(os.Args) != 2 {
		usage()
	}
	port, err := strconv.Atoi(os.Args[1])
	if err != nil || port < 1 || port > 65535 {
		usage()
	}
	listener, err := net.Listen("tcp", fmt.Sprintf("127.0.0.1:%d", port))
	if err != nil {
		fmt.Fprintf(os.Stderr, "error: cannot listen on port %d: %v\n", port, err)
		os.Exit(1)
	}
	for {
		conn, err := listener.Accept()
		if err != nil {
			continue
		}
		go handle(conn)
	}
}
