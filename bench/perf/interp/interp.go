package main

import (
	"bufio"
	"fmt"
	"os"
	"strconv"
	"strings"
)

const modulus = 1000003

type Expr interface{}

type Num struct{ value int64 }
type Var struct{ index int }
type Add struct{ left, right Expr }
type Sub struct{ left, right Expr }
type Mul struct{ left, right Expr }
type Neg struct{ operand Expr }
type Cond struct{ test, yes, no Expr }

type Rng struct {
	state int64
}

func (r *Rng) next(bound int64) int64 {
	r.state = (r.state*1103515245 + 12345) % 2147483648
	return (r.state / 65536) % bound
}

func build(depth int, rng *Rng) Expr {
	if depth == 0 {
		if rng.next(2) == 0 {
			return Num{rng.next(100)}
		}
		return Var{int(rng.next(3))}
	}
	op := rng.next(6)
	if op >= 5 {
		return Num{rng.next(100)}
	}
	switch op {
	case 0:
		l := build(depth-1, rng)
		r := build(depth-1, rng)
		return Add{l, r}
	case 1:
		l := build(depth-1, rng)
		r := build(depth-1, rng)
		return Sub{l, r}
	case 2:
		l := build(depth-1, rng)
		r := build(depth-1, rng)
		return Mul{l, r}
	case 3:
		return Neg{build(depth-1, rng)}
	}
	test := build(depth-1, rng)
	yes := build(depth-1, rng)
	no := build(depth-1, rng)
	return Cond{test, yes, no}
}

func eval(e Expr, vars []int64) int64 {
	switch e := e.(type) {
	case Num:
		return e.value
	case Var:
		return vars[e.index]
	case Add:
		return (eval(e.left, vars) + eval(e.right, vars)) % modulus
	case Sub:
		return (eval(e.left, vars) - eval(e.right, vars)) % modulus
	case Mul:
		return (eval(e.left, vars) * eval(e.right, vars)) % modulus
	case Neg:
		return -eval(e.operand, vars)
	case Cond:
		if eval(e.test, vars) > 0 {
			return eval(e.yes, vars)
		}
		return eval(e.no, vars)
	}
	panic("unknown expression")
}

func simplify(e Expr) Expr {
	switch e := e.(type) {
	case Add:
		l, r := simplify(e.left), simplify(e.right)
		if n, ok := l.(Num); ok {
			if n.value == 0 {
				return r
			}
			if m, ok := r.(Num); ok {
				return Num{(n.value + m.value) % modulus}
			}
		}
		return Add{l, r}
	case Sub:
		l, r := simplify(e.left), simplify(e.right)
		return Sub{l, r}
	case Mul:
		l, r := simplify(e.left), simplify(e.right)
		if n, ok := l.(Num); ok {
			if n.value == 1 {
				return r
			}
			if m, ok := r.(Num); ok {
				return Num{(n.value * m.value) % modulus}
			}
		}
		return Mul{l, r}
	case Neg:
		inner := simplify(e.operand)
		if n, ok := inner.(Num); ok {
			return Num{-n.value}
		}
		return Neg{inner}
	case Cond:
		test := simplify(e.test)
		yes := simplify(e.yes)
		no := simplify(e.no)
		return Cond{test, yes, no}
	}
	return e
}

func size(e Expr) int64 {
	switch e := e.(type) {
	case Add:
		return 1 + size(e.left) + size(e.right)
	case Sub:
		return 1 + size(e.left) + size(e.right)
	case Mul:
		return 1 + size(e.left) + size(e.right)
	case Neg:
		return 1 + size(e.operand)
	case Cond:
		return 1 + size(e.test) + size(e.yes) + size(e.no)
	}
	return 1
}

func main() {
	line, err := bufio.NewReader(os.Stdin).ReadString('\n')
	if err != nil && line == "" {
		panic(err)
	}
	trees, err := strconv.ParseInt(strings.TrimSpace(line), 10, 64)
	if err != nil {
		panic(err)
	}
	rng := &Rng{state: 42}
	var total, nodes int64
	for k := int64(0); k < trees; k++ {
		tree := simplify(build(10, rng))
		nodes += size(tree)
		for x := int64(0); x < 20; x++ {
			total = (total + eval(tree, []int64{x, x*7 - 50, k % 13})) % modulus
		}
	}
	fmt.Println(nodes, total)
}
