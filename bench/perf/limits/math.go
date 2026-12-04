package main

import (
	"bufio"
	"fmt"
	"math"
	"os"
	"strconv"
	"strings"
)

func main() {
	r := bufio.NewReader(os.Stdin)
	line, _ := r.ReadString('\n')
	n, _ := strconv.Atoi(strings.TrimSpace(line))
	line, _ = r.ReadString('\n')
	which, _ := strconv.Atoi(strings.TrimSpace(line))
	acc := 0.0
	for i := 0; i < n; i++ {
		x := float64(i%10000)*0.00123 + 0.001
		switch which {
		case 0:
			acc = acc + math.Exp(x)
		case 1:
			acc = acc + math.Sin(x)
		case 2:
			acc = acc + math.Cos(x)
		case 3:
			acc = acc + math.Log(x)
		case 4:
			acc = acc + math.Atan2(x, 1.5)
		default:
			acc = acc + math.Exp(x) + math.Sin(x) + math.Cos(x) + math.Log(x) + math.Atan2(x, 1.5)
		}
	}
	fmt.Println(acc)
}
