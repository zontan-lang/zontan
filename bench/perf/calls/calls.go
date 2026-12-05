package main

import (
	"fmt"
	"os"
)

const takRounds = 30
const ackRounds = 10

func fib(n int64) int64 {
	if n < 2 {
		return n
	}
	return fib(n-1) + fib(n-2)
}

func tak(x, y, z int64) int64 {
	if y >= x {
		return z
	}
	return tak(tak(x-1, y, z), tak(y-1, z, x), tak(z-1, x, y))
}

func ack(m, n int64) int64 {
	if m == 0 {
		return n + 1
	}
	if n == 0 {
		return ack(m-1, 1)
	}
	return ack(m-1, ack(m, n-1))
}

func main() {
	var n int64
	fmt.Fscan(os.Stdin, &n)
	var takTotal int64
	for r := int64(0); r < takRounds; r++ {
		takTotal += tak(24+r%3, 16, 8)
	}
	var ackTotal int64
	for r := int64(0); r < ackRounds; r++ {
		ackTotal += ack(2, 300+r) + ack(3, 6)
	}
	fmt.Printf("fib %d\n", fib(n))
	fmt.Printf("tak %d\n", takTotal)
	fmt.Printf("ack %d\n", ackTotal)
}
