package main

import "fmt"

func main() {
	var n, rounds, mode int64
	fmt.Scan(&n, &rounds, &mode)
	xs := make([]int64, n)
	fs := make([]float64, n)
	gs := make([]float64, n)
	state := int64(12345)
	for i := range xs {
		state = (state*1103515245 + 12345) % 2147483648
		xs[i] = state % 100000
	}
	for i := range fs {
		fs[i] = float64(xs[i]) * 0.001
	}
	for i := range gs {
		gs[i] = fs[n-1-int64(i)]
	}
	total, ftotal := int64(0), 0.0
	for r := int64(0); r < rounds; r++ {
		switch mode {
		case 0:
			s := int64(0)
			for _, x := range xs {
				s += x
			}
			total += s
		case 1:
			s := int64(0)
			for _, x := range xs {
				s += x * x
			}
			total += s
		case 2:
			b := xs[0]
			for _, x := range xs {
				b = max(b, x)
			}
			total += b + r
		case 3:
			c := int64(0)
			for _, x := range xs {
				if x%2 == 0 {
					c++
				}
			}
			total += c
		case 4:
			d := 0.0
			for i := range fs {
				d += fs[i] * gs[i]
			}
			ftotal += d
		default:
			a := float64(r) * 0.5
			zs := make([]float64, n)
			for i := range fs {
				zs[i] = fs[i]*a + gs[i]
			}
			ftotal += zs[r%n]
		}
	}
	fmt.Printf("%d %.17g\n", total, ftotal)
}
