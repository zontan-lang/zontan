package main

import (
	"bufio"
	"crypto"
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/rsa"
	"crypto/tls"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/pem"
	"fmt"
	"io"
	"math/big"
	"net"
	"os"
	"strconv"
	"strings"
	"time"
)

const (
	domain       = ".localhost"
	bigBodySize  = 64 << 20
	bigChainSANs = 500
)

var (
	validFrom    = time.Now().Add(-24 * time.Hour)
	validUntil   = time.Now().Add(365 * 24 * time.Hour)
	expiredFrom  = time.Date(2020, 1, 1, 0, 0, 0, 0, time.UTC)
	expiredUntil = time.Date(2021, 1, 1, 0, 0, 0, 0, time.UTC)
	serial       int64
)

type authority struct {
	cert *x509.Certificate
	key  crypto.Signer
}

func check(err error) {
	if err != nil {
		fmt.Fprintln(os.Stderr, "fixture:", err)
		os.Exit(1)
	}
}

func ecKey(curve elliptic.Curve) crypto.Signer {
	key, err := ecdsa.GenerateKey(curve, rand.Reader)
	check(err)
	return key
}

func rsaKey(bits int) crypto.Signer {
	key, err := rsa.GenerateKey(rand.Reader, bits)
	check(err)
	return key
}

func nextSerial() *big.Int {
	serial++
	return big.NewInt(serial)
}

func sign(template *x509.Certificate, key crypto.Signer, issuer authority) []byte {
	parent, signer := issuer.cert, issuer.key
	if parent == nil {
		parent, signer = template, key
	}
	der, err := x509.CreateCertificate(rand.Reader, template, parent, key.Public(), signer)
	check(err)
	return der
}

func parsed(der []byte) *x509.Certificate {
	cert, err := x509.ParseCertificate(der)
	check(err)
	return cert
}

func newAuthority(name string, key crypto.Signer, issuer authority) (authority, []byte) {
	template := &x509.Certificate{
		SerialNumber:          nextSerial(),
		Subject:               pkix.Name{CommonName: name},
		NotBefore:             validFrom,
		NotAfter:              validUntil,
		KeyUsage:              x509.KeyUsageCertSign | x509.KeyUsageCRLSign,
		BasicConstraintsValid: true,
		IsCA:                  true,
	}
	der := sign(template, key, issuer)
	return authority{parsed(der), key}, der
}

func leaf(names []string, key crypto.Signer, issuer authority, from, until time.Time) []byte {
	template := &x509.Certificate{
		SerialNumber: nextSerial(),
		Subject:      pkix.Name{CommonName: names[0]},
		DNSNames:     names,
		NotBefore:    from,
		NotAfter:     until,
		KeyUsage:     x509.KeyUsageDigitalSignature,
		ExtKeyUsage:  []x509.ExtKeyUsage{x509.ExtKeyUsageServerAuth},
	}
	if names[0] == "good"+domain {
		template.IPAddresses = []net.IP{net.IPv4(127, 0, 0, 1)}
	}
	return sign(template, key, issuer)
}

func bigChainNames() []string {
	names := []string{"big-chain" + domain}
	for i := 0; i < bigChainSANs; i++ {
		names = append(names, "name-"+strconv.Itoa(i)+".padding-to-span-records.big-chain"+domain)
	}
	return names
}

func siteConfig(names []string, key crypto.Signer, issuer authority, from, until time.Time, intermediates ...[]byte) *tls.Config {
	chain := append([][]byte{leaf(names, key, issuer, from, until)}, intermediates...)
	return &tls.Config{
		MinVersion:   tls.VersionTLS13,
		Certificates: []tls.Certificate{{Certificate: chain, PrivateKey: key}},
	}
}

func siteConfigs(root authority) map[string]*tls.Config {
	other, _ := newAuthority("Zontan Fixture Other CA", ecKey(elliptic.P256()), authority{})
	middle, middleDER := newAuthority("Zontan Fixture Intermediate 1", ecKey(elliptic.P256()), root)
	lower, lowerDER := newAuthority("Zontan Fixture Intermediate 2", ecKey(elliptic.P256()), middle)
	valid := func(name string, key crypto.Signer) *tls.Config {
		return siteConfig([]string{name + domain}, key, root, validFrom, validUntil)
	}
	configs := map[string]*tls.Config{}
	for _, name := range []string{"good", "echo", "big", "http10", "close-no-notify", "client-auth", "smtp"} {
		configs[name] = valid(name, ecKey(elliptic.P256()))
	}
	configs["client-auth"].ClientAuth = tls.RequireAnyClientCert
	configs["rsa"] = valid("rsa", rsaKey(2048))
	configs["p384"] = valid("p384", ecKey(elliptic.P384()))
	configs["expired"] = siteConfig([]string{"expired" + domain}, ecKey(elliptic.P256()), root, expiredFrom, expiredUntil)
	configs["wrong"] = siteConfig([]string{"other" + domain}, ecKey(elliptic.P256()), root, validFrom, validUntil)
	configs["untrusted"] = siteConfig([]string{"untrusted" + domain}, ecKey(elliptic.P256()), other, validFrom, validUntil)
	configs["chain-reversed"] = siteConfig([]string{"chain-reversed" + domain}, ecKey(elliptic.P256()), lower, validFrom, validUntil, middleDER, lowerDER)
	configs["big-chain"] = siteConfig(bigChainNames(), rsaKey(2048), lower, validFrom, validUntil, lowerDER, middleDER)
	p384Middle, p384MiddleDER := newAuthority("Zontan Fixture P-384 Intermediate", ecKey(elliptic.P384()), root)
	configs["ecdsa-chain"] = siteConfig([]string{"ecdsa-chain" + domain}, ecKey(elliptic.P256()), p384Middle, validFrom, validUntil, p384MiddleDER)
	rsaMiddle, rsaMiddleDER := newAuthority("Zontan Fixture RSA Intermediate", rsaKey(2048), root)
	configs["rsa-chain"] = siteConfig([]string{"rsa-chain" + domain}, rsaKey(2048), rsaMiddle, validFrom, validUntil, rsaMiddleDER)
	tls12 := func(name string, key crypto.Signer, issuer authority, issuerDER []byte) *tls.Config {
		return onlyVersions(siteConfig([]string{name + domain}, key, issuer, validFrom, validUntil, issuerDER), tls.VersionTLS12, tls.VersionTLS12)
	}
	ecdsaTLS12 := func(name string) *tls.Config { return tls12(name, ecKey(elliptic.P256()), p384Middle, p384MiddleDER) }
	configs["tls12"] = ecdsaTLS12("tls12")
	configs["tls12-rsa"] = tls12("tls12-rsa", rsaKey(2048), rsaMiddle, rsaMiddleDER)
	configs["tls12-p256"] = ecdsaTLS12("tls12-p256")
	configs["tls12-p256"].CurvePreferences = []tls.CurveID{tls.CurveP256}
	configs["tls12-aes256"] = ecdsaTLS12("tls12-aes256")
	configs["tls12-aes256"].CipherSuites = []uint16{tls.TLS_ECDHE_ECDSA_WITH_AES_256_GCM_SHA384}
	configs["tls12-chacha"] = ecdsaTLS12("tls12-chacha")
	configs["tls12-chacha"].CipherSuites = []uint16{tls.TLS_ECDHE_ECDSA_WITH_CHACHA20_POLY1305_SHA256}
	configs["p256"] = valid("p256", ecKey(elliptic.P256()))
	configs["p256"].CurvePreferences = []tls.CurveID{tls.CurveP256}
	configs["tls11"] = onlyVersions(valid("tls11", ecKey(elliptic.P256())), tls.VersionTLS10, tls.VersionTLS11)
	return configs
}

func onlyVersions(config *tls.Config, min, max uint16) *tls.Config {
	config.MinVersion, config.MaxVersion = min, max
	return config
}

func serverConfig(configs map[string]*tls.Config) *tls.Config {
	return &tls.Config{
		MinVersion: tls.VersionTLS13,
		GetConfigForClient: func(hello *tls.ClientHelloInfo) (*tls.Config, error) {
			if config, ok := configs[strings.TrimSuffix(hello.ServerName, domain)]; ok {
				return config, nil
			}
			return configs["good"], nil
		},
	}
}

func serve(raw net.Conn, config *tls.Config) {
	conn := tls.Server(raw, config)
	defer conn.Close()
	conn.SetDeadline(time.Now().Add(5 * time.Minute))
	if conn.Handshake() != nil {
		return
	}
	name := strings.TrimSuffix(conn.ConnectionState().ServerName, domain)
	switch name {
	case "echo":
		io.Copy(conn, conn)
	case "close-no-notify":
		readRequest(bufio.NewReader(conn))
		io.WriteString(conn, "HTTP/1.1 200 OK\r\nConnection: close\r\n\r\nclosed without close_notify\n")
		raw.Close()
	case "http10":
		readRequest(bufio.NewReader(conn))
		io.WriteString(conn, "HTTP/1.0 200 OK\r\nContent-Type: text/plain\r\n\r\nhello over HTTP/1.0\n")
	default:
		serveHTTP(conn, name)
	}
}

type request struct {
	method, path string
	body         []byte
	close        bool
}

func readRequest(reader *bufio.Reader) (request, bool) {
	line, err := reader.ReadString('\n')
	if err != nil {
		return request{}, false
	}
	parts := strings.Fields(line)
	if len(parts) < 2 {
		return request{}, false
	}
	req := request{method: parts[0], path: parts[1]}
	length := 0
	for {
		header, err := reader.ReadString('\n')
		if err != nil {
			return request{}, false
		}
		header = strings.TrimRight(header, "\r\n")
		if header == "" {
			break
		}
		key, value, _ := strings.Cut(header, ":")
		value = strings.TrimSpace(value)
		switch strings.ToLower(key) {
		case "content-length":
			length, _ = strconv.Atoi(value)
		case "connection":
			req.close = strings.EqualFold(value, "close")
		}
	}
	if req.path == "/sink" {
		discarded, err := io.CopyN(io.Discard, reader, int64(length))
		req.body = []byte(strconv.FormatInt(discarded, 10) + "\n")
		return req, err == nil
	}
	req.body = make([]byte, length)
	if _, err := io.ReadFull(reader, req.body); err != nil {
		return request{}, false
	}
	return req, true
}

func patternBody(w io.Writer, size int) {
	chunk := make([]byte, 1<<16)
	for sent := 0; sent < size; sent += len(chunk) {
		for i := range chunk {
			chunk[i] = byte(' ' + (sent+i)%95)
		}
		if _, err := w.Write(chunk[:min(len(chunk), size-sent)]); err != nil {
			return
		}
	}
}

func requestedSize(name, path string) (int, bool) {
	if name == "big" {
		return bigBodySize, true
	}
	if digits, ok := strings.CutPrefix(path, "/bytes/"); ok {
		size, err := strconv.Atoi(digits)
		return size, err == nil && size >= 0
	}
	return 0, false
}

func serveHTTP(conn *tls.Conn, name string) {
	reader := bufio.NewReader(conn)
	writer := bufio.NewWriterSize(conn, 1<<16)
	for {
		req, ok := readRequest(reader)
		if !ok {
			return
		}
		connection := "keep-alive"
		if req.close {
			connection = "close"
		}
		if size, sized := requestedSize(name, req.path); sized {
			fmt.Fprintf(writer, "HTTP/1.1 200 OK\r\nContent-Length: %d\r\nConnection: %s\r\n\r\n", size, connection)
			patternBody(writer, size)
		} else if target, ok := strings.CutPrefix(req.path, "/redirect/"); ok {
			fmt.Fprintf(writer, "HTTP/1.1 302 Found\r\nLocation: %s\r\nContent-Length: 0\r\nConnection: %s\r\n\r\n", target, connection)
		} else {
			body := []byte(req.method + " " + req.path + " on " + name + "\n")
			if req.method == "POST" || req.method == "PUT" {
				body = req.body
			}
			fmt.Fprintf(writer, "HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nContent-Length: %d\r\nConnection: %s\r\n\r\n", len(body), connection)
			writer.Write(body)
		}
		if writer.Flush() != nil || req.close {
			return
		}
	}
}

func smtpReply(conn net.Conn, reply string) bool {
	_, err := io.WriteString(conn, reply+"\r\n")
	return err == nil
}

func smtpCommand(reader *bufio.Reader) (string, bool) {
	line, err := reader.ReadString('\n')
	return strings.TrimRight(line, "\r\n"), err == nil
}

func smtpUpgrade(raw net.Conn, config *tls.Config) (net.Conn, *bufio.Reader, bool) {
	reader := bufio.NewReader(raw)
	if !smtpReply(raw, "220 smtp.localhost ESMTP fixture") {
		return nil, nil, false
	}
	hello, ok := smtpCommand(reader)
	if !ok || !strings.HasPrefix(hello, "EHLO ") {
		return nil, nil, false
	}
	if !smtpReply(raw, "250-smtp.localhost\r\n250 STARTTLS") {
		return nil, nil, false
	}
	command, ok := smtpCommand(reader)
	if !ok || command != "STARTTLS" || !smtpReply(raw, "220 ready to start TLS") {
		return nil, nil, false
	}
	if strings.TrimPrefix(hello, "EHLO ") == "plaintext.client" {
		if _, err := reader.ReadByte(); err == nil {
			smtpReply(raw, "500 this reply is not TLS")
		}
		return nil, nil, false
	}
	conn := tls.Server(raw, config)
	if conn.Handshake() != nil {
		return nil, nil, false
	}
	return conn, bufio.NewReader(conn), true
}

func serveSMTP(raw net.Conn, config *tls.Config) {
	defer raw.Close()
	raw.SetDeadline(time.Now().Add(5 * time.Minute))
	conn, reader, ok := smtpUpgrade(raw, config)
	if !ok {
		return
	}
	defer conn.Close()
	for {
		command, ok := smtpCommand(reader)
		if !ok {
			return
		}
		verb, _, _ := strings.Cut(command, " ")
		reply := "250 ok"
		switch verb {
		case "EHLO":
			reply = "250 smtp.localhost over TLS"
		case "DATA":
			if !smtpReply(conn, "354 end with a dot") {
				return
			}
			size := 0
			for {
				line, ok := smtpCommand(reader)
				if !ok {
					return
				}
				if line == "." {
					break
				}
				size += len(line) + 2
			}
			reply = "250 queued " + strconv.Itoa(size) + " bytes"
		case "QUIT":
			smtpReply(conn, "221 bye")
			return
		}
		if !smtpReply(conn, reply) {
			return
		}
	}
}

func listenAndServe(serveOne func(net.Conn, *tls.Config), config *tls.Config) int {
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	check(err)
	go func() {
		for {
			raw, err := listener.Accept()
			check(err)
			go serveOne(raw, config)
		}
	}()
	return listener.Addr().(*net.TCPAddr).Port
}

func main() {
	if len(os.Args) != 2 {
		fmt.Fprintln(os.Stderr, "usage: server <ca-pem-path>")
		os.Exit(2)
	}
	root, rootDER := newAuthority("Zontan Fixture CA", ecKey(elliptic.P256()), authority{})
	config := serverConfig(siteConfigs(root))
	check(os.WriteFile(os.Args[1], pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: rootDER}), 0o644))
	tlsPort := listenAndServe(serve, config)
	smtpPort := listenAndServe(serveSMTP, config)
	fmt.Println(tlsPort, smtpPort)
	select {}
}
