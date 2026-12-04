package main

import (
	"bufio"
	"crypto/tls"
	"crypto/x509"
	"fmt"
	"net"
	"os"
	"strconv"
)

func fail(err error) {
	fmt.Fprintln(os.Stderr, err)
	os.Exit(1)
}

func main() {
	if len(os.Args) != 4 {
		fail(fmt.Errorf("usage: tls_conns <host> <port> <count>   (prints ready on stderr, closes after a line on stdin)"))
	}
	pem, err := os.ReadFile(os.Getenv("SSL_CERT_FILE"))
	if err != nil {
		fail(err)
	}
	roots := x509.NewCertPool()
	roots.AppendCertsFromPEM(pem)
	host := os.Args[1]
	config := &tls.Config{ServerName: host, RootCAs: roots, CurvePreferences: []tls.CurveID{tls.X25519, tls.CurveP256}}
	count, _ := strconv.Atoi(os.Args[3])
	var conns []*tls.Conn
	for i := 0; i < count; i++ {
		conn, err := tls.Dial("tcp", net.JoinHostPort(host, os.Args[2]), config)
		if err != nil {
			fail(err)
		}
		conns = append(conns, conn)
	}
	fmt.Fprintln(os.Stderr, "ready")
	_, readErr := bufio.NewReader(os.Stdin).ReadString('\n')
	for _, conn := range conns {
		conn.Close()
	}
	fmt.Printf("%d connections held %v\n", len(conns), readErr == nil)
}
