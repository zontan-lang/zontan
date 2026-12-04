package main

import "fmt"

const rounds = 100

func main() {
	var n int64
	fmt.Scan(&n)
	xs := make([]int64, n)
	state := int64(12345)
	for i := range xs {
		state = (state*1103515245 + 12345) % 2147483648
		xs[i] = state % 100000
	}
	fs := make([]float64, n)
	for i, x := range xs {
		fs[i] = float64(x) * 0.001
	}
	gs := make([]float64, n)
	for i := range gs {
		gs[i] = fs[n-1-int64(i)]
	}
	total, ftotal := int64(0), 0.0
	for r := int64(0); r < rounds; r++ {
		sum := int64(0)
		for _, x := range xs {
			sum += x
		}
		total += sum
		squares := int64(0)
		for _, x := range xs {
			squares += x * x
		}
		total += squares
		best := xs[0]
		for _, x := range xs {
			best = max(best, x)
		}
		total += best + r
		evens := int64(0)
		for _, x := range xs {
			if x%2 == 0 {
				evens++
			}
		}
		total += evens
		limit := r * 997 % 90000
		var picked []int64
		for _, x := range xs {
			if x > limit {
				picked = append(picked, x)
			}
		}
		total += int64(len(picked)) + picked[r%int64(len(picked))]
		dot := 0.0
		for i := range fs {
			dot += fs[i] * gs[i]
		}
		ftotal += dot
		a := float64(r) * 0.5
		zs := make([]float64, n)
		for i := range fs {
			zs[i] = fs[i]*a + gs[i]
		}
		ftotal += zs[r%n]
		scaled := make([]float64, n)
		for i, f := range fs {
			scaled[i] = f*a + 1.0
		}
		ftotal += scaled[(r*7)%n]
	}
	fmt.Printf("%d %.17g\n", total, ftotal)
}
