package main

import (
	"bufio"
	"fmt"
	"os"
	"strconv"
	"strings"
)

func sequence(length int, seed int64) []int64 {
	state := seed
	out := make([]int64, length)
	for i := range out {
		state = (state*1103515245 + 12345) % 2147483648
		out[i] = (state / 65536) % 4
	}
	return out
}

func lcsTable(a, b []int64) [][]int64 {
	table := make([][]int64, len(a)+1)
	for i := range table {
		table[i] = make([]int64, len(b)+1)
	}
	for i := 1; i <= len(a); i++ {
		for j := 1; j <= len(b); j++ {
			if a[i-1] == b[j-1] {
				table[i][j] = table[i-1][j-1] + 1
			} else {
				table[i][j] = max(table[i-1][j], table[i][j-1])
			}
		}
	}
	return table
}

func editDistance(a, b []int64) int64 {
	previous := make([]int64, len(b)+1)
	for j := range previous {
		previous[j] = int64(j)
	}
	for i := 1; i <= len(a); i++ {
		current := []int64{int64(i)}
		for j := 1; j <= len(b); j++ {
			substitute := previous[j-1]
			if a[i-1] != b[j-1] {
				substitute++
			}
			current = append(current, min(substitute, previous[j]+1, current[j-1]+1))
		}
		previous = current
	}
	return previous[len(b)]
}

func main() {
	line, _ := bufio.NewReader(os.Stdin).ReadString('\n')
	n, err := strconv.Atoi(strings.TrimSpace(line))
	if err != nil {
		panic(err)
	}
	a := sequence(n, 3)
	b := sequence(n+n/10, 5)
	table := lcsTable(a, b)
	var diagonal int64
	for k := 0; k <= len(a); k++ {
		diagonal = (diagonal + table[k][k*len(b)/len(a)]) % 1000000007
	}
	fmt.Println(table[len(a)][len(b)], diagonal, editDistance(a, b))
}
