package main

import (
	"bufio"
	"fmt"
	"os"
	"slices"
	"strconv"
	"strings"
)

func countFlips(start, perm []int) int64 {
	copy(perm, start)
	var flips int64
	k := perm[0]
	for k != 0 {
		slices.Reverse(perm[:k+1])
		flips++
		k = perm[0]
	}
	return flips
}

func rotateLeft(items []int) {
	first := items[0]
	copy(items, items[1:])
	items[len(items)-1] = first
}

func fannkuch(n int) (int64, int64) {
	perm1 := make([]int, n)
	for i := range perm1 {
		perm1[i] = i
	}
	perm := make([]int, n)
	count := make([]int, n)
	var maxFlips, checksum, permCount int64
	r := n
	for {
		for r != 1 {
			count[r-1] = r
			r--
		}
		flips := countFlips(perm1, perm)
		maxFlips = max(maxFlips, flips)
		if permCount%2 == 0 {
			checksum += flips
		} else {
			checksum -= flips
		}
		for {
			if r == n {
				return checksum, maxFlips
			}
			rotateLeft(perm1[:r+1])
			count[r]--
			if count[r] > 0 {
				break
			}
			r++
		}
		permCount++
	}
}

func main() {
	line, _ := bufio.NewReader(os.Stdin).ReadString('\n')
	n, err := strconv.Atoi(strings.TrimSpace(line))
	if err != nil {
		panic(err)
	}
	checksum, maxFlips := fannkuch(n)
	fmt.Println(checksum)
	fmt.Printf("Pfannkuchen(%d) = %d\n", n, maxFlips)
}
