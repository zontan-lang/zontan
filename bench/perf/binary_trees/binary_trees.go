package main

import (
	"bufio"
	"fmt"
	"os"
	"strconv"
	"strings"
)

type Tree struct {
	left, right *Tree
}

func makeTree(depth int) *Tree {
	if depth == 0 {
		return &Tree{&Tree{}, &Tree{}}
	}
	return &Tree{makeTree(depth - 1), makeTree(depth - 1)}
}

func count(tree *Tree) uint64 {
	if tree.left == nil {
		return 0
	}
	return 1 + count(tree.left) + count(tree.right)
}

func main() {
	line, _ := bufio.NewReader(os.Stdin).ReadString('\n')
	parsed, err := strconv.Atoi(strings.TrimSpace(line))
	if err != nil {
		panic(err)
	}
	maxDepth := max(parsed, 6)
	fmt.Printf("stretch %d %d\n", maxDepth+1, count(makeTree(maxDepth+1)))
	longLived := makeTree(maxDepth)
	for depth := 4; depth <= maxDepth; depth += 2 {
		iterations := uint64(1) << (maxDepth - depth + 4)
		var total uint64
		for i := uint64(0); i < iterations; i++ {
			total += count(makeTree(depth))
		}
		fmt.Printf("%d trees of depth %d: %d\n", iterations, depth, total)
	}
	fmt.Printf("long lived %d %d\n", maxDepth, count(longLived))
}
