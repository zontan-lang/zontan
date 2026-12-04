package main

import (
	"bufio"
	"fmt"
	"os"
	"strconv"
	"strings"
)

const regionCount = 8

type Rng struct {
	state int64
}

func (r *Rng) next(bound int64) int64 {
	r.state = (r.state*1103515245 + 12345) % 2147483648
	return (r.state / 65536) % bound
}

type Order struct {
	id, region, status, qty, price int64
}

func generate(count int) []Order {
	rng := &Rng{state: 7}
	orders := make([]Order, 0, count)
	for id := int64(0); id < int64(count); id++ {
		region := rng.next(regionCount)
		status := rng.next(3)
		qty := 1 + rng.next(100)
		price := 1 + rng.next(10000)
		orders = append(orders, Order{id, region, status, qty, price})
	}
	return orders
}

func main() {
	line, _ := bufio.NewReader(os.Stdin).ReadString('\n')
	n, err := strconv.Atoi(strings.TrimSpace(line))
	if err != nil {
		panic(err)
	}
	orders := generate(n)
	var revenue int64
	for _, o := range orders {
		if o.status == 1 {
			revenue += o.qty * o.price
		}
	}
	byRegion := make([]string, regionCount)
	for r := int64(0); r < regionCount; r++ {
		var total int64
		for _, o := range orders {
			if o.region == r {
				total += o.qty
			}
		}
		byRegion[r] = strconv.FormatInt(total, 10)
	}
	bulk := 0
	for _, o := range orders {
		if o.qty >= 50 && o.price >= 5000 {
			bulk++
		}
	}
	var peak int64
	for _, o := range orders {
		p := o.price * 9 / 10
		if p%7 == 3 {
			peak = max(peak, p)
		}
	}
	var dollars float64
	for _, o := range orders {
		x := float64(o.price) / 100.0
		if x > 50.0 {
			dollars += x
		}
	}
	var last int64
	for _, o := range orders {
		if o.status == 2 {
			last = max(last, o.id)
		}
	}
	fmt.Println(revenue, bulk, peak, strconv.FormatFloat(dollars, 'f', -1, 64), last, strings.Join(byRegion, ","))
}
