package main

import (
	"bufio"
	"os"
	"path"
	"path/filepath"
)

const alphabet = "a./"

func corpus(longest int) []string {
	all := []string{""}
	layer := []string{""}
	for size := 1; size <= longest; size++ {
		var next []string
		for _, text := range layer {
			for _, c := range alphabet {
				next = append(next, text+string(c))
			}
		}
		all = append(all, next...)
		layer = next
	}
	return all
}

func line(out *bufio.Writer, fields ...string) {
	for i, field := range fields {
		if i > 0 {
			out.WriteString("\t")
		}
		out.WriteString(field)
	}
	out.WriteString("\n")
}

func flag(b bool) string {
	if b {
		return "true"
	}
	return "false"
}

func relative(from, to string) string {
	rel, err := filepath.Rel(from, to)
	if err != nil {
		return "!"
	}
	return rel
}

func under(root, name string) string {
	if !filepath.IsLocal(name) {
		return "!"
	}
	return path.Join(root, name)
}

func main() {
	out := bufio.NewWriter(os.Stdout)
	defer out.Flush()
	for _, p := range corpus(9) {
		clean := path.Clean(p)
		line(out, "o", p, clean, path.Base(clean), path.Dir(clean), path.Ext(clean), flag(path.IsAbs(p)))
	}
	short := corpus(5)
	for _, a := range short {
		for _, b := range short {
			line(out, "t", a, b, path.Join(a, b), relative(a, b), under(a, b))
		}
	}
}
