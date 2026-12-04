package main

import (
	"bufio"
	"fmt"
	"io"
	"os"
	"regexp"
	"strconv"
	"strings"
	"unicode/utf8"
)

type options struct {
	ignoreCase, invert, count, onlyMatching, numbered bool
	template                                          *string
	pattern                                           string
	files                                             []string
}

func fail(format string, args ...any) {
	fmt.Fprintf(os.Stderr, "error: "+format+"\n", args...)
	os.Exit(2)
}

func parse(argv []string) options {
	var opts options
	at := 0
	for at < len(argv) && strings.HasPrefix(argv[at], "-") {
		switch argv[at] {
		case "-i":
			opts.ignoreCase = true
		case "-v":
			opts.invert = true
		case "-c":
			opts.count = true
		case "-o":
			opts.onlyMatching = true
		case "-n":
			opts.numbered = true
		case "--replace":
			at++
			if at == len(argv) {
				fail("--replace needs a template")
			}
			opts.template = &argv[at]
		default:
			fail("unknown option %s", argv[at])
		}
		at++
	}
	if at == len(argv) {
		fail("usage: rgrep [options] PATTERN [file ...]")
	}
	opts.pattern = argv[at]
	opts.files = argv[at+1:]
	return opts
}

func expand(template string, groups []string) string {
	var out strings.Builder
	for i := 0; i < len(template); i++ {
		next := byte(0)
		if i+1 < len(template) {
			next = template[i+1]
		}
		switch {
		case template[i] == '$' && next == '$':
			out.WriteByte('$')
			i++
		case template[i] == '$' && next >= '1' && next <= '9':
			if n, _ := strconv.Atoi(string(next)); n < len(groups) {
				out.WriteString(groups[n])
			}
			i++
		default:
			out.WriteByte(template[i])
		}
	}
	return out.String()
}

func replaceAll(re *regexp.Regexp, line, template string) string {
	var out strings.Builder
	last := 0
	for _, loc := range re.FindAllStringSubmatchIndex(line, -1) {
		groups := make([]string, len(loc)/2)
		for g := range groups {
			if loc[2*g] >= 0 {
				groups[g] = line[loc[2*g]:loc[2*g+1]]
			}
		}
		out.WriteString(line[last:loc[0]])
		out.WriteString(expand(template, groups))
		last = loc[1]
	}
	out.WriteString(line[last:])
	return out.String()
}

func readLines(path string) []string {
	var data []byte
	var err error
	if path == "" {
		data, err = io.ReadAll(bufio.NewReader(os.Stdin))
	} else {
		data, err = os.ReadFile(path)
	}
	if err == nil && !utf8.Valid(data) {
		err = fmt.Errorf("not UTF-8")
	}
	if err != nil {
		name := path
		if name == "" {
			name = "standard input"
		}
		fail("cannot read %s: %v", name, err)
	}
	lines := strings.Split(string(data), "\n")
	if lines[len(lines)-1] == "" {
		lines = lines[:len(lines)-1]
	}
	return lines
}

func main() {
	opts := parse(os.Args[1:])
	pattern := opts.pattern
	if opts.ignoreCase {
		pattern = "(?i)" + pattern
	}
	re, err := regexp.Compile(pattern)
	if err != nil {
		fail("invalid pattern: %v", err)
	}
	sources := opts.files
	if len(sources) == 0 {
		sources = []string{""}
	}
	texts := make([][]string, len(sources))
	for i, path := range sources {
		texts[i] = readLines(path)
	}
	named := len(opts.files) > 1
	var out strings.Builder
	selected := 0
	for i, path := range sources {
		prefix := ""
		if named {
			prefix = path + ":"
		}
		count := 0
		for index, line := range texts[i] {
			if re.MatchString(line) == opts.invert {
				continue
			}
			count++
			if opts.count {
				continue
			}
			label := prefix
			if opts.numbered {
				label += strconv.Itoa(index+1) + ":"
			}
			switch {
			case opts.onlyMatching:
				for _, m := range re.FindAllString(line, -1) {
					if m != "" {
						out.WriteString(label + m + "\n")
					}
				}
			case opts.template != nil:
				out.WriteString(label + replaceAll(re, line, *opts.template) + "\n")
			default:
				out.WriteString(label + line + "\n")
			}
		}
		selected += count
		if opts.count {
			out.WriteString(prefix + strconv.Itoa(count) + "\n")
		}
	}
	fmt.Print(out.String())
	if selected == 0 {
		os.Exit(1)
	}
}
