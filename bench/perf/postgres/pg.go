package main

import (
	"context"
	"fmt"
	"math"
	"os"
	"strconv"
	"time"

	"github.com/jackc/pgx/v5"
)

const pointQueries = 20000
const accounts = 10000
const inserts = 20000
const connects = 200

func must(err error) {
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func elapsed(name string, start time.Time) {
	fmt.Printf("%s %d us\n", name, time.Since(start).Microseconds())
}

func point(ctx context.Context, conn *pgx.Conn) {
	start := time.Now()
	var sum int64
	for i := 0; i < pointQueries; i++ {
		var id, balance int64
		var name string
		must(conn.QueryRow(ctx, "select id, name, balance from accounts where id = $1", int64(i%accounts+1)).Scan(&id, &name, &balance))
		sum += id + int64(len(name)) + balance
	}
	elapsed("point", start)
	fmt.Printf("point check %d\n", sum)
}

func scan(ctx context.Context, conn *pgx.Conn) {
	start := time.Now()
	rows, err := conn.Query(ctx, "select id, name, score, active, created_at, amount from items order by id")
	must(err)
	var ids, names, active, seconds, count int64
	var score, amount float64
	for rows.Next() {
		var id int64
		var name string
		var s, a float64
		var on bool
		var created time.Time
		must(rows.Scan(&id, &name, &s, &on, &created, &a))
		ids += id
		names += int64(len(name))
		score += s
		if on {
			active++
		}
		seconds += created.Unix()
		amount += a
		count++
	}
	must(rows.Err())
	elapsed("scan", start)
	fmt.Printf("scan check %d %d %d %d %d %d %d\n", count, ids, names, int64(math.Round(score*100)), active, seconds, int64(math.Round(amount*100)))
}

func insert(ctx context.Context, conn *pgx.Conn) {
	_, err := conn.Exec(ctx, "truncate ledger")
	must(err)
	start := time.Now()
	tx, err := conn.Begin(ctx)
	must(err)
	for i := 0; i < inserts; i++ {
		_, err := tx.Exec(ctx, "insert into ledger (account, amount, note) values ($1, $2, $3)", int64(i%1000), int64(i*7), "note "+strconv.Itoa(i))
		must(err)
	}
	must(tx.Commit(ctx))
	elapsed("insert", start)
	var count, total int64
	must(conn.QueryRow(ctx, "select count(*), sum(amount) from ledger").Scan(&count, &total))
	fmt.Printf("insert check %d %d\n", count, total)
}

func connect(ctx context.Context, url string) {
	start := time.Now()
	var sum int64
	for i := 0; i < connects; i++ {
		conn, err := pgx.Connect(ctx, url)
		must(err)
		var one int64
		must(conn.QueryRow(ctx, "select 1").Scan(&one))
		sum += one
		must(conn.Close(ctx))
	}
	elapsed("connect", start)
	fmt.Printf("connect check %d\n", sum)
}

func main() {
	url := os.Getenv("DATABASE_URL")
	ctx := context.Background()
	conn, err := pgx.Connect(ctx, url)
	must(err)
	point(ctx, conn)
	scan(ctx, conn)
	insert(ctx, conn)
	must(conn.Close(ctx))
	connect(ctx, url)
}
