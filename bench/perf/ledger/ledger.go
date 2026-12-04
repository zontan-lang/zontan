package main

import (
	"bufio"
	"fmt"
	"os"
	"sort"
	"strconv"
	"strings"
)

const accountCount = 20000

type Rng struct {
	state int64
}

func (r *Rng) next(bound int64) int64 {
	r.state = (r.state*1103515245 + 12345) % 2147483648
	return (r.state / 65536) % bound
}

type Txn struct {
	from   string
	to     string
	kind   int64
	amount int64
}

type Account struct {
	balance     int64
	deposits    int64
	withdrawals int64
	transfers   int64
}

type Row struct {
	name     string
	balance  int64
	activity int64
}

func generate(count int) []Txn {
	rng := &Rng{state: 3}
	txns := make([]Txn, 0, count)
	for i := 0; i < count; i++ {
		kind := rng.next(3)
		from := fmt.Sprintf("acct-%d", rng.next(accountCount))
		to := fmt.Sprintf("acct-%d", rng.next(accountCount))
		amount := 1 + rng.next(500)
		txns = append(txns, Txn{from, to, kind, amount})
	}
	return txns
}

func entry(accounts map[string]*Account, name string) *Account {
	a, ok := accounts[name]
	if !ok {
		a = &Account{}
		accounts[name] = a
	}
	return a
}

func apply(accounts map[string]*Account, rejected *int64, t Txn) {
	if t.kind == 0 {
		a := entry(accounts, t.from)
		a.balance += t.amount
		a.deposits++
		return
	}
	a, ok := accounts[t.from]
	if !ok || a.balance < t.amount {
		*rejected++
		return
	}
	a.balance -= t.amount
	if t.kind == 1 {
		a.withdrawals++
		return
	}
	a.transfers++
	entry(accounts, t.to).balance += t.amount
}

func main() {
	line, err := bufio.NewReader(os.Stdin).ReadString('\n')
	if err != nil && line == "" {
		panic(err)
	}
	n, err := strconv.Atoi(strings.TrimSpace(line))
	if err != nil {
		panic(err)
	}
	txns := generate(n)
	accounts := map[string]*Account{}
	var rejected int64
	for _, t := range txns {
		apply(accounts, &rejected, t)
	}
	rows := make([]Row, 0, len(accounts))
	for name, a := range accounts {
		rows = append(rows, Row{name, a.balance, a.deposits + a.withdrawals + a.transfers})
	}
	var active []Row
	for _, r := range rows {
		if r.activity >= 40 {
			active = append(active, r)
		}
	}
	sort.Slice(active, func(i, j int) bool {
		if active[i].balance != active[j].balance {
			return active[i].balance > active[j].balance
		}
		return active[i].name < active[j].name
	})
	var total, busiest, requested int64
	for _, r := range rows {
		total += r.balance
		busiest = max(busiest, r.activity)
	}
	for _, t := range txns {
		if t.kind == 1 {
			requested += t.amount
		}
	}
	var top []string
	for i := 0; i < len(active) && i < 3; i++ {
		top = append(top, fmt.Sprintf("%s=%d", active[i].name, active[i].balance))
	}
	fmt.Println(len(accounts), rejected, total, requested, len(active), busiest, strings.Join(top, ","))
}
