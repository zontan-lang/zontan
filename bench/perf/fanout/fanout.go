package main

import (
	"bufio"
	"fmt"
	"io"
	"net/http"
	"os"
	"strconv"
	"strings"
	"sync"
)

const modulus = 1000000007

type reply struct {
	status int
	length int
}

func readNumber(reader *bufio.Reader) int {
	line, _ := reader.ReadString('\n')
	n, _ := strconv.Atoi(strings.TrimSpace(line))
	return n
}

func main() {
	reader := bufio.NewReader(os.Stdin)
	count := readNumber(reader)
	port := readNumber(reader)
	replies := make([]reply, count)
	var group sync.WaitGroup
	for i := 0; i < count; i++ {
		group.Add(1)
		go func(i int) {
			defer group.Done()
			response, err := http.Get(fmt.Sprintf("http://127.0.0.1:%d/item/%d", port, i))
			if err != nil {
				panic(err)
			}
			defer response.Body.Close()
			body, err := io.ReadAll(response.Body)
			if err != nil {
				panic(err)
			}
			replies[i] = reply{response.StatusCode, len(body)}
		}(i)
	}
	group.Wait()
	checksum := 0
	for _, r := range replies {
		checksum = (checksum*31 + r.status + r.length) % modulus
	}
	fmt.Println(count, checksum)
}
