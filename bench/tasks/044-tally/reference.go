package main

import (
	"fmt"
	"os"
	"strconv"
	"strings"
)

type option struct {
	name    string
	letter  string
	kind    string
	text    string
	number  int
	summary string
}

type argument struct {
	name    string
	many    bool
	summary string
}

type command struct {
	word     string
	summary  string
	argument argument
	options  []option
}

var verbose = option{"verbose", "v", "switch", "", 0, "print the command word first"}
var helpOption = option{"help", "h", "switch", "", 0, "show this help"}

var commands = []command{
	{"repeat", "print a text several times", argument{"text", false, "the text to repeat"}, []option{
		{"times", "n", "int", "", 2, "how many copies"},
		{"sep", "", "text", " ", 0, "put between the copies"},
	}},
	{"join", "join the parts into one line", argument{"part", true, "the parts to join"}, []option{
		{"sep", "", "text", ",", 0, "put between the parts"},
		{"upper", "u", "switch", "", 0, "turn ASCII letters to upper case"},
	}},
	{"sum", "add up integers", argument{"number", true, "the integers to add"}, []option{
		{"scale", "s", "int", "", 1, "multiply the total by this"},
	}},
}

func commandNames() string {
	names := []string{}
	for _, c := range commands {
		names = append(names, c.word)
	}
	return "one of " + strings.Join(names, ", ")
}

type usageError struct{ reason string }

type parsed struct {
	command    *command
	switches   map[string]bool
	texts      map[string]string
	numbers    map[string]int
	positional []string
	help       bool
}

func usageLine(c *command) string {
	if c == nil {
		return "usage: tally [options] <command>"
	}
	word := "<" + c.argument.name + ">"
	if c.argument.many {
		word = "[<" + c.argument.name + ">...]"
	}
	return "usage: tally " + c.word + " [options] " + word
}

func label(o option) string {
	text := "--" + o.name
	switch o.kind {
	case "int":
		text += " N"
	case "text":
		text += " TEXT"
	}
	if o.letter != "" {
		return "-" + o.letter + ", " + text
	}
	return text
}

func defaultNote(o option) string {
	switch {
	case o.kind == "int" && o.number != 0:
		return fmt.Sprintf(" (default %d)", o.number)
	case o.kind == "text" && o.text != "":
		return fmt.Sprintf(" (default %q)", o.text)
	}
	return ""
}

type row struct{ left, right string }

func helpText(c *command) string {
	sections := [][]row{}
	titles := []string{}
	options := []option{verbose}
	if c == nil {
		rows := []row{}
		for _, each := range commands {
			rows = append(rows, row{each.word, each.summary})
		}
		sections, titles = append(sections, rows), append(titles, "commands")
	} else {
		left := "<" + c.argument.name + ">"
		if c.argument.many {
			left += "..."
		}
		sections = append(sections, []row{{left, c.argument.summary}})
		titles = append(titles, "arguments")
		options = append(options, c.options...)
	}
	options = append(options, helpOption)
	rows := []row{}
	for _, o := range options {
		rows = append(rows, row{label(o), o.summary + defaultNote(o)})
	}
	sections, titles = append(sections, rows), append(titles, "options")
	width := 0
	for _, section := range sections {
		for _, r := range section {
			if len(r.left) > width {
				width = len(r.left)
			}
		}
	}
	var out strings.Builder
	out.WriteString(usageLine(c) + "\n")
	for i, section := range sections {
		out.WriteString("\n" + titles[i] + ":\n")
		for _, r := range section {
			out.WriteString("  " + r.left + strings.Repeat(" ", width-len(r.left)) + "  " + r.right + "\n")
		}
	}
	if c == nil {
		out.WriteString("\nrun `tally <command> --help` for the options of a command\n")
	}
	return out.String()
}

func toInt(text string) (int, bool) {
	digits := strings.TrimLeft(text, "+-")
	if len(text)-len(digits) > 1 || digits == "" || strings.Trim(digits, "0123456789") != "" {
		return 0, false
	}
	number, err := strconv.Atoi(text)
	return number, err == nil
}

func parse(argv []string) (p *parsed, reached *command, err *usageError) {
	p = &parsed{switches: map[string]bool{}, texts: map[string]string{}, numbers: map[string]int{}}
	fail := func(format string, args ...any) { err = &usageError{fmt.Sprintf(format, args...)} }
	known := func() []option {
		if p.command == nil {
			return []option{verbose}
		}
		return append([]option{verbose}, p.command.options...)
	}
	find := func(match func(option) bool) *option {
		for _, o := range known() {
			if match(o) {
				copy := o
				return &copy
			}
		}
		return nil
	}
	index := 0
	setValue := func(o *option, spelled string, given *string) bool {
		if o.kind == "switch" {
			if given != nil {
				fail("`%s` takes no value", spelled)
				return false
			}
			p.switches[o.name] = true
			return true
		}
		if given == nil {
			if index >= len(argv) {
				fail("`%s` needs a value", spelled)
				return false
			}
			given = &argv[index]
			index++
		}
		if o.kind == "int" {
			number, ok := toInt(*given)
			if !ok {
				fail("`%s` needs an integer, got `%s`", spelled, *given)
				return false
			}
			p.numbers[o.name] = number
			return true
		}
		p.texts[o.name] = *given
		return true
	}
	onlyPositional := false
	for index < len(argv) {
		word := argv[index]
		index++
		switch {
		case onlyPositional || word == "-" || word == "" || word[0] != '-':
			if p.command == nil {
				var chosen *command
				for i := range commands {
					if commands[i].word == word {
						chosen = &commands[i]
					}
				}
				if chosen == nil {
					fail("unknown command `%s`: %s", word, commandNames())
					return
				}
				p.command, reached = chosen, chosen
				for _, o := range chosen.options {
					p.texts[o.name], p.numbers[o.name] = o.text, o.number
				}
			} else {
				if len(p.positional) >= 1 && !p.command.argument.many {
					fail("unexpected argument `%s`", word)
					return
				}
				p.positional = append(p.positional, word)
			}
		case word == "--":
			onlyPositional = true
		case strings.HasPrefix(word, "--"):
			name, value, hasValue := strings.Cut(word[2:], "=")
			var given *string
			if hasValue {
				given = &value
			}
			if name == "help" {
				if given != nil {
					fail("`--help` takes no value")
					return
				}
				p.help = true
				return
			}
			o := find(func(o option) bool { return o.name == name })
			if o == nil {
				fail("unknown option `--%s`", name)
				return
			}
			if !setValue(o, "--"+name, given) {
				return
			}
		default:
			letters := word[1:]
			for position := 0; position < len(letters); position++ {
				letter := string(letters[position])
				o := find(func(o option) bool { return o.letter == letter })
				if o == nil && letter == "h" {
					p.help = true
					return
				}
				if o == nil {
					cluster, _, _ := strings.Cut(letters, "=")
					if len(cluster) > 1 && find(func(o option) bool { return o.name == cluster }) != nil {
						fail("unknown option `-%s`; long options take two dashes: `--%s`", cluster, cluster)
					} else {
						fail("unknown option `-%s`", letter)
					}
					return
				}
				if o.kind == "switch" {
					p.switches[o.name] = true
					continue
				}
				var given *string
				if rest := letters[position+1:]; rest != "" {
					given = &rest
				}
				if !setValue(o, "-"+letter, given) {
					return
				}
				break
			}
		}
	}
	if p.command == nil {
		fail("missing <command>: %s", commandNames())
	} else if !p.command.argument.many && len(p.positional) == 0 {
		fail("missing <%s>", p.command.argument.name)
	}
	return
}

func result(p *parsed) (string, *usageError) {
	switch p.command.word {
	case "repeat":
		if p.numbers["times"] < 1 {
			return "", &usageError{"`--times` must be at least 1"}
		}
		copies := make([]string, p.numbers["times"])
		for i := range copies {
			copies[i] = p.positional[0]
		}
		return strings.Join(copies, p.texts["sep"]), nil
	case "join":
		line := strings.Join(p.positional, p.texts["sep"])
		if p.switches["upper"] {
			return strings.Map(func(r rune) rune {
				if r >= 'a' && r <= 'z' {
					return r - 32
				}
				return r
			}, line), nil
		}
		return line, nil
	}
	total := 0
	for _, word := range p.positional {
		number, ok := toInt(word)
		if !ok {
			return "", &usageError{fmt.Sprintf("`%s` is not an integer", word)}
		}
		total += number
	}
	return strconv.Itoa(total * p.numbers["scale"]), nil
}

func main() {
	p, reached, problem := parse(os.Args[1:])
	if problem == nil && p.help {
		fmt.Print(helpText(p.command))
		return
	}
	line := ""
	if problem == nil {
		line, problem = result(p)
	}
	if problem != nil {
		fmt.Fprintf(os.Stderr, "error: %s\n%s\n", problem.reason, usageLine(reached))
		os.Exit(2)
	}
	if p.switches["verbose"] {
		fmt.Printf("[%s]\n", p.command.word)
	}
	fmt.Println(line)
}
