package main

import (
	"bufio"
	"cmp"
	"fmt"
	"os"
	"slices"
	"strconv"
	"strings"
)

type Rng struct {
	state int64
}

func (r *Rng) next(bound int64) int64 {
	r.state = (r.state*1103515245 + 12345) % 2147483648
	return (r.state / 65536) % bound
}

type Person struct {
	name  string
	age   int64
	score int64
}

func people(count int) []Person {
	rng := &Rng{state: 11}
	out := make([]Person, 0, count)
	for i := 0; i < count; i++ {
		name := fmt.Sprintf("p%d", rng.next(5000))
		age := 18 + rng.next(60)
		score := rng.next(1000)
		out = append(out, Person{name, age, score})
	}
	return out
}

func checksum(xs []int64) int64 {
	var acc int64
	for i, x := range xs {
		acc = (acc + int64(i+1)*x) % 1000000007
	}
	return acc
}

func main() {
	line, _ := bufio.NewReader(os.Stdin).ReadString('\n')
	n, err := strconv.Atoi(strings.TrimSpace(line))
	if err != nil {
		panic(err)
	}
	everyone := people(n)
	ranked := slices.Clone(everyone)
	slices.SortStableFunc(ranked, func(a, b Person) int {
		return cmp.Or(cmp.Compare(a.age, b.age), cmp.Compare(b.score, a.score))
	})
	byName := everyone
	slices.SortStableFunc(byName, func(a, b Person) int {
		return cmp.Or(cmp.Compare(a.name, b.name), cmp.Compare(a.age, b.age))
	})
	var adults int
	var bonus []int64
	for _, p := range ranked {
		if p.age >= 30 && p.age < 65 {
			adults++
			bonus = append(bonus, p.score*2+p.age)
		}
	}
	var top []int64
	for _, p := range byName {
		if p.score > 900 {
			top = append(top, int64(len(p.name)))
		}
	}
	scores := make([]int64, 0, len(ranked))
	for _, p := range ranked {
		scores = append(scores, p.score)
	}
	fmt.Println(adults, checksum(bonus), checksum(scores))
	fmt.Println(len(top), checksum(top), byName[0].name, byName[n-1].name)
}
