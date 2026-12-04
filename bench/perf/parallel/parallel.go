package main

import (
	"bufio"
	"fmt"
	"os"
	"strconv"
	"strings"
	"sync"
)

const modulus = 1000000007

func steps(start int) int {
	x, count := start, 0
	for x != 1 {
		if x%2 == 0 {
			x /= 2
		} else {
			x = 3*x + 1
		}
		count++
	}
	return count
}

func main() {
	reader := bufio.NewReader(os.Stdin)
	next := func() string {
		line, _ := reader.ReadString('\n')
		return strings.TrimSpace(line)
	}
	n, _ := strconv.Atoi(next())
	workers, _ := strconv.Atoi(next())
	mode := next()
	totals := make([]int, workers)
	lists := make([][]int, workers)
	var group sync.WaitGroup
	for k := 0; k < workers; k++ {
		group.Add(1)
		go func(k int) {
			defer group.Done()
			low, high := k*n/workers, (k+1)*n/workers
			if mode == "sum" {
				for i := low; i < high; i++ {
					totals[k] += steps(i + 1)
				}
				return
			}
			list := make([]int, 0, high-low)
			for i := low; i < high; i++ {
				list = append(list, steps(i+1))
			}
			lists[k] = list
		}(k)
	}
	group.Wait()
	if mode == "sum" {
		total := 0
		for _, t := range totals {
			total += t
		}
		fmt.Println(total)
		return
	}
	var all []int
	for _, list := range lists {
		all = append(all, list...)
	}
	checksum, longest := 0, 0
	for i, c := range all {
		checksum = (checksum + c*(i%1000+1)) % modulus
		longest = max(longest, c)
	}
	fmt.Println(len(all), checksum, longest)
}
