package main

import (
	"bufio"
	"fmt"
	"os"
	"os/exec"
	"strconv"
	"strings"
)

const itemsPerMegabyte = 8000

func main() {
	reader := bufio.NewReader(os.Stdin)
	next := func() int {
		line, _ := reader.ReadString('\n')
		n, _ := strconv.Atoi(strings.TrimSpace(line))
		return n
	}
	megabytes, count := next(), next()
	padding := strings.Repeat(".", 80)
	heap := make([]string, megabytes*itemsPerMegabyte)
	for i := range heap {
		heap[i] = "record-" + strconv.Itoa(i) + "-" + padding
	}
	succeeded := 0
	for k := 0; k < count; k++ {
		if _, err := exec.Command("true").Output(); err == nil {
			succeeded++
		}
	}
	fmt.Println(len(heap), succeeded)
}
