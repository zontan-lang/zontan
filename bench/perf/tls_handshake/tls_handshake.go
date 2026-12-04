package main

import (
	"crypto/tls"
	"crypto/x509"
	"fmt"
	"net"
	"os"
	"strconv"
)

func fixtureConfig(host string) *tls.Config {
	pem, err := os.ReadFile(os.Getenv("SSL_CERT_FILE"))
	if err != nil {
		fail(err)
	}
	roots := x509.NewCertPool()
	roots.AppendCertsFromPEM(pem)
	return &tls.Config{ServerName: host, RootCAs: roots, CurvePreferences: []tls.CurveID{tls.X25519, tls.CurveP256}}
}

func fail(err error) {
	fmt.Fprintln(os.Stderr, err)
	os.Exit(1)
}

func main() {
	if len(os.Args) != 4 {
		fail(fmt.Errorf("usage: tls_handshake <host> <port> <count>   (SSL_CERT_FILE names the fixture CA)"))
	}
	host := os.Args[1]
	count, _ := strconv.Atoi(os.Args[3])
	config := fixtureConfig(host)
	address := net.JoinHostPort(host, os.Args[2])
	for i := 0; i < count; i++ {
		conn, err := tls.Dial("tcp", address, config)
		if err != nil {
			fail(err)
		}
		conn.Close()
	}
	fmt.Printf("%d handshakes with %s\n", count, host)
}
