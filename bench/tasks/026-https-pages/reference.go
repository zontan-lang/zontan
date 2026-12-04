package main

import (
	"crypto/tls"
	"crypto/x509"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"strings"
	"time"
)

const (
	certificateExit = 3
	requestTimeout  = 15 * time.Second
)

type item struct {
	ID   *int64  `json:"id"`
	Name *string `json:"name"`
	Qty  *int64  `json:"qty"`
}

type page struct {
	Items *[]item `json:"items"`
	Next  *string `json:"next"`
}

type failure struct{ message string }

func (f failure) Error() string { return f.message }

type certificateProblem struct{ message string }

func (c certificateProblem) Error() string { return c.message }

func trustOnly(path string) (*http.Client, error) {
	pem, err := os.ReadFile(path)
	if err != nil {
		return nil, failure{fmt.Sprintf("%s: %v", path, err)}
	}
	pool := x509.NewCertPool()
	if !pool.AppendCertsFromPEM(pem) {
		return nil, certificateProblem{fmt.Sprintf("%s: no certificate found", path)}
	}
	transport := &http.Transport{TLSClientConfig: &tls.Config{RootCAs: pool}}
	return &http.Client{Transport: transport, Timeout: requestTimeout}, nil
}

func certificateError(err error) (string, bool) {
	var unknown x509.UnknownAuthorityError
	var invalid x509.CertificateInvalidError
	var host x509.HostnameError
	if errors.As(err, &unknown) || errors.As(err, &invalid) || errors.As(err, &host) {
		return err.Error(), true
	}
	return "", false
}

func getPage(client *http.Client, url, token string) ([]byte, error) {
	request, err := http.NewRequest("GET", url, nil)
	if err != nil {
		return nil, failure{err.Error()}
	}
	request.Header.Set("Authorization", "Bearer "+token)
	response, err := client.Do(request)
	if err != nil {
		if text, ok := certificateError(err); ok {
			return nil, certificateProblem{fmt.Sprintf("%s: %s", url, text)}
		}
		return nil, failure{fmt.Sprintf("GET %s: %v", url, err)}
	}
	defer response.Body.Close()
	if response.StatusCode != 200 {
		return nil, failure{fmt.Sprintf("GET %s: status %d", url, response.StatusCode)}
	}
	body, err := io.ReadAll(response.Body)
	if err != nil {
		return nil, failure{fmt.Sprintf("GET %s: %v", url, err)}
	}
	return body, nil
}

func parsePage(url string, body []byte) (page, error) {
	var parsed page
	if err := json.Unmarshal(body, &parsed); err != nil || parsed.Items == nil {
		return page{}, failure{fmt.Sprintf("%s: body is not the expected JSON", url)}
	}
	for _, entry := range *parsed.Items {
		if entry.ID == nil || entry.Name == nil || entry.Qty == nil {
			return page{}, failure{fmt.Sprintf("%s: an item has a missing or wrongly typed field", url)}
		}
	}
	return parsed, nil
}

func collect(first string, client *http.Client, token string) ([]item, error) {
	var items []item
	url := first
	for {
		body, err := getPage(client, url, token)
		if err != nil {
			return nil, err
		}
		parsed, err := parsePage(url, body)
		if err != nil {
			return nil, err
		}
		items = append(items, *parsed.Items...)
		if parsed.Next == nil {
			return items, nil
		}
		url = *parsed.Next
	}
}

func fail(err error) {
	var problem certificateProblem
	if errors.As(err, &problem) {
		fmt.Fprintln(os.Stderr, "certificate: "+problem.message)
		os.Exit(certificateExit)
	}
	fmt.Fprintln(os.Stderr, "error: "+err.Error())
	os.Exit(1)
}

func main() {
	if len(os.Args) != 4 || os.Args[1] != "--ca" {
		fmt.Fprintln(os.Stderr, "usage: pages --ca <pem_file> <url>")
		os.Exit(2)
	}
	token := os.Getenv("API_TOKEN")
	if token == "" {
		fail(failure{"set API_TOKEN to the bearer token"})
	}
	client, err := trustOnly(os.Args[2])
	if err != nil {
		fail(err)
	}
	items, err := collect(os.Args[3], client, token)
	if err != nil {
		fail(err)
	}
	var out strings.Builder
	var units int64
	for _, entry := range items {
		fmt.Fprintf(&out, "%d %s %d\n", *entry.ID, *entry.Name, *entry.Qty)
		units += *entry.Qty
	}
	fmt.Fprintf(&out, "total: %d items, %d units\n", len(items), units)
	fmt.Print(out.String())
}
