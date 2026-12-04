package main

import (
	"bufio"
	"fmt"
	"os"
	"strconv"
	"strings"
)

func main() {
	line, _ := bufio.NewReader(os.Stdin).ReadString('\n')
	n, err := strconv.ParseInt(strings.TrimSpace(line), 10, 64)
	if err != nil {
		panic(err)
	}
	var total int64
	for i := int64(0); i < n; i++ {
		result := make(chan int64)
		go func() { result <- i * 2 }()
		total += <-result
	}
	fmt.Println(total)
}
