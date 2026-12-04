package main

import (
	"fmt"
	"os"
	"strconv"
	"strings"
)

const usage = "usage: todo [--file PATH] <command> [options] [arguments]\ncommands: add, list, done"

var options = map[string]map[string]string{
	"":     {"file": "f"},
	"add":  {"file": "f", "tag": "t"},
	"list": {"file": "f", "all": "a", "limit": "n"},
	"done": {"file": "f"},
}

var argumentCount = map[string]int{"add": 1, "list": 0, "done": 1}

type parsed struct {
	command   string
	file      string
	tags      []string
	all       bool
	limit     int
	arguments []string
	help      bool
}

func optionNamed(command, name string) string {
	for long, letter := range options[command] {
		if name == long || name == letter {
			return long
		}
	}
	return ""
}

func (p *parsed) set(name, text string) error {
	switch name {
	case "tag":
		p.tags = append(p.tags, text)
	case "limit":
		n, err := strconv.Atoi(text)
		if err != nil {
			return fmt.Errorf("`--limit` needs an integer, got `%s`", text)
		}
		if n < 1 {
			return fmt.Errorf("`--limit` must be at least 1")
		}
		p.limit = n
	default:
		p.file = text
	}
	return nil
}

func parse(argv []string) (*parsed, error) {
	p := &parsed{file: "todo.txt"}
	onlyArguments := false
	for i := 0; i < len(argv); {
		a := argv[i]
		i++
		if onlyArguments || a == "-" || !strings.HasPrefix(a, "-") {
			if p.command == "" {
				if _, ok := argumentCount[a]; !ok {
					return nil, fmt.Errorf("unknown command `%s`", a)
				}
				p.command = a
			} else {
				p.arguments = append(p.arguments, a)
			}
			continue
		}
		switch {
		case a == "--":
			onlyArguments = true
		case a == "-h" || a == "--help":
			p.help = true
			return p, nil
		case strings.HasPrefix(a, "--"):
			name, text, hasValue := strings.Cut(a[2:], "=")
			long := ""
			if len(name) > 1 {
				long = optionNamed(p.command, name)
			}
			if long == "" {
				return nil, fmt.Errorf("unknown option `--%s`", name)
			}
			if long == "all" {
				if hasValue {
					return nil, fmt.Errorf("`--%s` takes no value", name)
				}
				p.all = true
				continue
			}
			if !hasValue {
				if i == len(argv) {
					return nil, fmt.Errorf("`--%s` needs a value", name)
				}
				text = argv[i]
				i++
			}
			if err := p.set(long, text); err != nil {
				return nil, err
			}
		default:
			for j := 1; j < len(a); j++ {
				letter := string(a[j])
				if letter == "h" {
					p.help = true
					return p, nil
				}
				long := optionNamed(p.command, letter)
				if long == "" {
					return nil, fmt.Errorf("unknown option `-%s`", letter)
				}
				if long == "all" {
					p.all = true
					continue
				}
				text := a[j+1:]
				if text == "" {
					if i == len(argv) {
						return nil, fmt.Errorf("`-%s` needs a value", letter)
					}
					text = argv[i]
					i++
				}
				if err := p.set(long, text); err != nil {
					return nil, err
				}
				break
			}
		}
	}
	if p.command == "" {
		return nil, fmt.Errorf("missing <command>: one of add, list, done")
	}
	want := argumentCount[p.command]
	if len(p.arguments) < want {
		return nil, fmt.Errorf("missing argument")
	}
	if len(p.arguments) > want {
		return nil, fmt.Errorf("unexpected argument `%s`", p.arguments[want])
	}
	return p, nil
}

func readItems(path string) []string {
	data, err := os.ReadFile(path)
	if err != nil {
		return nil
	}
	return strings.Split(strings.TrimSuffix(string(data), "\n"), "\n")
}

func writeItems(path string, items []string) {
	text := ""
	for _, item := range items {
		text += item + "\n"
	}
	if err := os.WriteFile(path, []byte(text), 0o644); err != nil {
		fmt.Fprintf(os.Stderr, "error: %v\n", err)
		os.Exit(1)
	}
}

func usageFail(reason string) {
	fmt.Fprintf(os.Stderr, "error: %s\n%s\n", reason, usage)
	os.Exit(2)
}

func main() {
	p, err := parse(os.Args[1:])
	if err != nil {
		usageFail(err.Error())
	}
	if p.help {
		fmt.Println(usage)
		return
	}
	items := readItems(p.file)
	if len(items) == 1 && items[0] == "" {
		items = nil
	}
	switch p.command {
	case "add":
		line := "[ ] " + p.arguments[0]
		for _, tag := range p.tags {
			line += " #" + tag
		}
		items = append(items, line)
		writeItems(p.file, items)
		fmt.Printf("added %d: %s\n", len(items), p.arguments[0])
	case "list":
		shown := 0
		for i, item := range items {
			if strings.HasPrefix(item, "[x]") && !p.all {
				continue
			}
			if p.limit > 0 && shown == p.limit {
				break
			}
			fmt.Printf("%d %s\n", i+1, item)
			shown++
		}
	default:
		id, err := strconv.Atoi(p.arguments[0])
		if err != nil {
			usageFail(fmt.Sprintf("`<id>` needs an integer, got `%s`", p.arguments[0]))
		}
		if id < 1 || id > len(items) {
			fmt.Fprintf(os.Stderr, "error: no item %d\n", id)
			os.Exit(1)
		}
		items[id-1] = "[x]" + items[id-1][3:]
		writeItems(p.file, items)
		fmt.Printf("done %d: %s\n", id, items[id-1][4:])
	}
}
