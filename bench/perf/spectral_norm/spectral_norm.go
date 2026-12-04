package main

import (
	"bufio"
	"fmt"
	"math"
	"os"
	"strconv"
	"strings"
)

func matrixAt(i, j int) float64 {
	return 1.0 / float64((i+j)*(i+j+1)/2+i+1)
}

func times(v []float64) []float64 {
	out := make([]float64, len(v))
	for i := range out {
		sum := 0.0
		for j, x := range v {
			sum += matrixAt(i, j) * x
		}
		out[i] = sum
	}
	return out
}

func timesTransposed(v []float64) []float64 {
	out := make([]float64, len(v))
	for i := range out {
		sum := 0.0
		for j, x := range v {
			sum += matrixAt(j, i) * x
		}
		out[i] = sum
	}
	return out
}

func main() {
	line, _ := bufio.NewReader(os.Stdin).ReadString('\n')
	n, err := strconv.Atoi(strings.TrimSpace(line))
	if err != nil {
		panic(err)
	}
	u := make([]float64, n)
	for i := range u {
		u[i] = 1.0
	}
	v := append([]float64(nil), u...)
	for i := 0; i < 10; i++ {
		v = timesTransposed(times(u))
		u = timesTransposed(times(v))
	}
	vbv, vv := 0.0, 0.0
	for i := range u {
		vbv += u[i] * v[i]
	}
	for _, b := range v {
		vv += b * b
	}
	fmt.Println(strconv.FormatFloat(math.Sqrt(vbv/vv), 'f', -1, 64))
}
