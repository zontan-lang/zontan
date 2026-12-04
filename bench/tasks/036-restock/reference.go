package main

import (
	"context"
	"fmt"
	"os"
	"regexp"
	"strconv"
	"strings"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgconn"
)

type line struct {
	sku    string
	qty    int
	soldAt string
}

type order struct {
	id    int64
	lines []line
}

var digits = regexp.MustCompile(`^[0-9]+$`)

func fail(code int, format string, args ...any) {
	fmt.Fprintf(os.Stderr, "error: "+format+"\n", args...)
	os.Exit(code)
}

func parseOrders(text string) ([]*order, error) {
	var orders []*order
	byID := map[int64]*order{}
	for i, raw := range strings.Split(text, "\n") {
		if raw == "" {
			continue
		}
		fields := strings.Split(raw, ",")
		if len(fields) != 4 || !digits.MatchString(fields[0]) || !digits.MatchString(fields[2]) {
			return nil, fmt.Errorf("line %d: expected order id, sku, quantity, time", i+1)
		}
		id, err := strconv.ParseInt(fields[0], 10, 64)
		if err != nil {
			return nil, fmt.Errorf("line %d: %v", i+1, err)
		}
		qty, err := strconv.Atoi(fields[2])
		if err != nil || qty < 1 {
			return nil, fmt.Errorf("line %d: quantity is at least 1", i+1)
		}
		if _, err := time.Parse(time.RFC3339, fields[3]); err != nil {
			return nil, fmt.Errorf("line %d: %v", i+1, err)
		}
		found := byID[id]
		if found == nil {
			found = &order{id: id}
			byID[id] = found
			orders = append(orders, found)
		}
		found.lines = append(found.lines, line{fields[1], qty, fields[3]})
	}
	return orders, nil
}

func money(cents int64) string {
	return fmt.Sprintf("%d.%02d", cents/100, cents%100)
}

func centsOf(price string) int64 {
	parts := strings.Split(price, ".")
	whole, _ := strconv.ParseInt(parts[0], 10, 64)
	fraction, _ := strconv.ParseInt(parts[1], 10, 64)
	return whole*100 + fraction
}

var errRejected = fmt.Errorf("rejected")

func ship(ctx context.Context, db *pgx.Conn, o *order) (int64, error) {
	tx, err := db.Begin(ctx)
	if err != nil {
		return 0, err
	}
	defer tx.Rollback(ctx)
	var cents int64
	for _, l := range o.lines {
		var price string
		err := tx.QueryRow(ctx, "update products set stock = stock - $2, last_sale = greatest(last_sale, $3::timestamptz) where sku = $1 and stock >= $2 returning price::text", l.sku, l.qty, l.soldAt).Scan(&price)
		if err == pgx.ErrNoRows {
			return 0, errRejected
		}
		if err != nil {
			return 0, err
		}
		cents += centsOf(price) * int64(l.qty)
	}
	if _, err := tx.Exec(ctx, "insert into orders (id, total, placed_at) values ($1, $2::numeric, $3::timestamptz)", o.id, money(cents), o.lines[0].soldAt); err != nil {
		return 0, err
	}
	return cents, tx.Commit(ctx)
}

func isRejection(err error) bool {
	if err == errRejected {
		return true
	}
	var server *pgconn.PgError
	return asServerError(err, &server)
}

func asServerError(err error, target **pgconn.PgError) bool {
	for err != nil {
		if e, ok := err.(*pgconn.PgError); ok {
			*target = e
			return true
		}
		unwrapped, ok := err.(interface{ Unwrap() error })
		if !ok {
			return false
		}
		err = unwrapped.Unwrap()
	}
	return false
}

func csvField(text string) string {
	if strings.ContainsAny(text, ",\"\r\n") {
		return `"` + strings.ReplaceAll(text, `"`, `""`) + `"`
	}
	return text
}

func lowStock(ctx context.Context, db *pgx.Conn, warehouses []string) (string, error) {
	rows, err := db.Query(ctx, "select sku, name, stock::text, reorder_level::text, coalesce(to_char(last_sale at time zone 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS\"Z\"'), '') from products where stock < reorder_level and warehouse = any($1) order by sku collate \"C\"", warehouses)
	if err != nil {
		return "", err
	}
	defer rows.Close()
	var out strings.Builder
	out.WriteString("sku,name,stock,reorder_level,last_sale\n")
	for rows.Next() {
		fields := make([]string, 5)
		if err := rows.Scan(&fields[0], &fields[1], &fields[2], &fields[3], &fields[4]); err != nil {
			return "", err
		}
		for i := range fields {
			fields[i] = csvField(fields[i])
		}
		out.WriteString(strings.Join(fields, ",") + "\n")
	}
	return out.String(), rows.Err()
}

func main() {
	if len(os.Args) < 3 {
		fail(2, "usage: restock <orders-file> <warehouse>...")
	}
	url := os.Getenv("DATABASE_URL")
	if url == "" {
		fail(1, "DATABASE_URL is not set")
	}
	text, err := os.ReadFile(os.Args[1])
	if err != nil {
		fail(1, "cannot read %s: %v", os.Args[1], err)
	}
	orders, err := parseOrders(string(text))
	if err != nil {
		fail(1, "%v", err)
	}
	ctx := context.Background()
	db, err := pgx.Connect(ctx, url)
	if err != nil {
		fail(1, "%v", err)
	}
	defer db.Close(ctx)
	for _, o := range orders {
		cents, err := ship(ctx, db, o)
		if err == nil {
			fmt.Printf("order %d shipped %s\n", o.id, money(cents))
		} else if isRejection(err) {
			fmt.Printf("order %d rejected\n", o.id)
		} else {
			fail(1, "%v", err)
		}
	}
	report, err := lowStock(ctx, db, os.Args[2:])
	if err != nil {
		fail(1, "%v", err)
	}
	fmt.Print("\n" + report)
}
