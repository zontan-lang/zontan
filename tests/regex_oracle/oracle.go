package main

import (
	"bufio"
	"encoding/hex"
	"fmt"
	"os"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"unicode/utf8"
)

func hexOf(s string) string {
	return hex.EncodeToString([]byte(s))
}

func groupTexts(text string, spans []int) []string {
	out := make([]string, len(spans)/2)
	for g := range out {
		if spans[2*g] >= 0 {
			out[g] = hexOf(text[spans[2*g]:spans[2*g+1]])
		}
	}
	return out
}

func matchField(text string, spans []int) string {
	return fmt.Sprintf("%d,%d,%s", spans[0], spans[1], strings.Join(groupTexts(text, spans), ":"))
}

func isDigit(c byte) bool {
	return c >= '0' && c <= '9'
}

func goTemplate(re *regexp.Regexp, template string) string {
	groups := re.NumSubexp()
	names := re.SubexpNames()
	var out strings.Builder
	i := 0
	for i < len(template) {
		c := template[i]
		if c != '$' {
			out.WriteByte(c)
			i++
			continue
		}
		if i+1 < len(template) && template[i+1] == '$' {
			out.WriteString("$$")
			i += 2
			continue
		}
		if i+1 < len(template) && isDigit(template[i+1]) {
			found, end, value := -1, 0, 0
			for j := i + 1; j < len(template) && isDigit(template[j]) && value <= groups; j++ {
				value = value*10 + int(template[j]-'0')
				if value <= groups {
					found, end = value, j+1
				}
			}
			if found >= 0 {
				out.WriteString("${" + strconv.Itoa(found) + "}")
				i = end
				continue
			}
		}
		if i+1 < len(template) && template[i+1] == '<' {
			close := strings.IndexByte(template[i+2:], '>')
			if close > 0 {
				name := template[i+2 : i+2+close]
				reference := ""
				if number, err := strconv.Atoi(name); err == nil && isDigit(name[0]) {
					if number <= groups {
						reference = strconv.Itoa(number)
					}
				} else {
					for g := 1; g <= groups; g++ {
						if names[g] == name {
							reference = name
						}
					}
				}
				if reference != "" {
					out.WriteString("${" + reference + "}")
					i += 3 + close
					continue
				}
			}
		}
		out.WriteString("$$")
		i++
	}
	return out.String()
}

func replaceFirst(re *regexp.Regexp, text, template string) string {
	spans := re.FindStringSubmatchIndex(text)
	if spans == nil {
		return text
	}
	expanded := re.ExpandString(nil, template, text, spans)
	return text[:spans[0]] + string(expanded) + text[spans[1]:]
}

func result(pattern, text, template string) string {
	re, err := regexp.Compile(pattern)
	if err != nil {
		return "reject"
	}
	goForm := goTemplate(re, template)
	fields := []string{}
	if re.MatchString(text) {
		fields = append(fields, "m=1")
	} else {
		fields = append(fields, "m=0")
	}
	first := re.FindStringSubmatchIndex(text)
	named := []string{}
	if first == nil {
		fields = append(fields, "f=none")
	} else {
		fields = append(fields, "f="+matchField(text, first))
		texts := groupTexts(text, first)
		for g, name := range re.SubexpNames() {
			if name != "" {
				named = append(named, name+"="+texts[g])
			}
		}
		sort.Strings(named)
	}
	fields = append(fields, "n="+strings.Join(named, ","))
	all := re.FindAllStringSubmatchIndex(text, -1)
	items := []string{strconv.Itoa(len(all))}
	for _, spans := range all {
		items = append(items, matchField(text, spans))
	}
	fields = append(fields, "a="+strings.Join(items, ";"))
	fields = append(fields, "r1="+hexOf(replaceFirst(re, text, goForm)))
	fields = append(fields, "ra="+hexOf(re.ReplaceAllString(text, goForm)))
	fields = append(fields, "rf="+hexOf(re.ReplaceAllStringFunc(text, func(m string) string { return "<" + m + ">" })))
	pieces := re.Split(text, -1)
	items = []string{strconv.Itoa(len(pieces))}
	for _, piece := range pieces {
		items = append(items, hexOf(piece))
	}
	fields = append(fields, "sp="+strings.Join(items, ":"))
	return strings.Join(fields, " ")
}

func decoded(field string) string {
	raw, err := hex.DecodeString(field)
	if err != nil {
		fmt.Fprintln(os.Stderr, "bad hex field:", field)
		os.Exit(2)
	}
	return string(raw)
}

func run(path string) {
	file, err := os.Open(path)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}
	in := bufio.NewScanner(file)
	in.Buffer(make([]byte, 1<<20), 1<<20)
	out := bufio.NewWriter(os.Stdout)
	defer out.Flush()
	for in.Scan() {
		line := in.Text()
		parts := strings.Split(line, "\t")
		if len(parts) != 3 {
			fmt.Fprintln(os.Stderr, "bad case:", line)
			os.Exit(2)
		}
		fmt.Fprintf(out, "%s\t%s\n", line, result(decoded(parts[0]), decoded(parts[1]), decoded(parts[2])))
	}
}

func corpusTemplates() []string {
	return []string{"<$0>", "$1-$2", "$$", "[$<1>]"}
}

func corpus(path string) {
	file, err := os.Open(path)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}
	in := bufio.NewScanner(file)
	out := bufio.NewWriter(os.Stdout)
	defer out.Flush()
	section := ""
	texts := []string{}
	skipped := 0
	cases := 0
	for in.Scan() {
		line := in.Text()
		if line == "strings" {
			section = "strings"
			texts = texts[:0]
			continue
		}
		if line == "regexps" {
			section = "regexps"
			continue
		}
		if !strings.HasPrefix(line, "\"") {
			continue
		}
		value, err := strconv.Unquote(line)
		if err != nil || !utf8.ValidString(value) {
			skipped++
			continue
		}
		if section == "strings" {
			texts = append(texts, value)
			continue
		}
		for _, text := range texts {
			for _, template := range corpusTemplates() {
				fmt.Fprintf(out, "%s\t%s\t%s\n", hexOf(value), hexOf(text), hexOf(template))
				cases++
			}
		}
	}
	fmt.Fprintf(os.Stderr, "corpus: %d cases, %d inputs skipped (not valid UTF-8 or not a Go string)\n", cases, skipped)
}

func main() {
	if len(os.Args) == 3 && os.Args[1] == "run" {
		run(os.Args[2])
		return
	}
	if len(os.Args) == 3 && os.Args[1] == "corpus" {
		corpus(os.Args[2])
		return
	}
	fmt.Fprintln(os.Stderr, "usage: oracle run <cases> | oracle corpus <re2-search.txt>")
	os.Exit(2)
}
