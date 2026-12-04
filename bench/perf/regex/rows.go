package main

import (
	"bufio"
	"fmt"
	"os"
	"regexp"
	"strings"
)

const checksumModulus = 2147483647
const linearRepeats = 200

func eachLine(path string, visit func(string)) {
	file, err := os.Open(path)
	if err != nil {
		fmt.Fprintln(os.Stderr, "cannot read the corpus:", err)
		os.Exit(1)
	}
	defer file.Close()
	scanner := bufio.NewScanner(file)
	scanner.Buffer(make([]byte, 64*1024), 1024*1024)
	for scanner.Scan() {
		visit(scanner.Text())
	}
}

func countMatches(pattern, path string) string {
	re := regexp.MustCompile(pattern)
	count := 0
	eachLine(path, func(line string) {
		if re.MatchString(line) {
			count++
		}
	})
	return fmt.Sprint(count)
}

func words(path string) string {
	word := regexp.MustCompile(`\w+`)
	count, length := 0, 0
	eachLine(path, func(line string) {
		for _, span := range word.FindAllStringIndex(line, -1) {
			count++
			length += span[1] - span[0]
		}
	})
	return fmt.Sprint(count, " ", length)
}

func captures(path string) string {
	pair := regexp.MustCompile(`(\w+)=("[^"]*"|\S+)`)
	count, length := 0, 0
	eachLine(path, func(line string) {
		for _, groups := range pair.FindAllStringSubmatch(line, -1) {
			count++
			length += len(groups[1]) + len(groups[2])
		}
	})
	return fmt.Sprint(count, " ", length)
}

func replace(path string) string {
	address := regexp.MustCompile(`(\w+)@(\w+)\.com`)
	checksum := 0
	eachLine(path, func(line string) {
		checksum = (checksum*31 + len(address.ReplaceAllString(line, "${2} at ${1}"))) % checksumModulus
	})
	return fmt.Sprint(checksum)
}

func split(path string) string {
	separator := regexp.MustCompile(`\s*[,;]\s*`)
	pieces := 0
	eachLine(path, func(line string) {
		pieces += len(separator.Split(line, -1))
	})
	return fmt.Sprint(pieces)
}

func linear(kilobytes int) string {
	nested := regexp.MustCompile(`(x+x+)+y`)
	text := strings.Repeat("x", kilobytes*1024)
	found := 0
	for i := 0; i < linearRepeats; i++ {
		if nested.MatchString(text) {
			found++
		}
	}
	return fmt.Sprint(found)
}

func run(row, dir string) string {
	log := dir + "/log.txt"
	switch row {
	case "filter_prefix":
		return countMatches(`ERROR [a-z]+: timeout`, log)
	case "filter_inner":
		return countMatches(`[a-z0-9.]+@[a-z]+\.com`, log)
	case "filter_classes":
		return countMatches(`\b[A-Z][a-z]+ [A-Z][a-z]+\b`, log)
	case "filter_alternation":
		return countMatches(`(GET|POST|PUT|DELETE) /api/v[0-9]+/`, log)
	case "filter_case":
		return countMatches(`(?i)fatal|panic`, log)
	case "words":
		return words(dir + "/prose.txt")
	case "captures":
		return captures(log)
	case "replace":
		return replace(log)
	case "split":
		return split(log)
	case "validate":
		return countMatches(`^[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}$`, dir+"/emails.txt")
	case "linear10":
		return linear(10)
	case "linear20":
		return linear(20)
	case "linear40":
		return linear(40)
	}
	fmt.Fprintf(os.Stderr, "unknown row `%s`\n", row)
	os.Exit(1)
	return ""
}

func main() {
	if len(os.Args) != 3 {
		fmt.Fprintln(os.Stderr, "usage: regex ROW DIR")
		os.Exit(1)
	}
	fmt.Println(os.Args[1], run(os.Args[1], os.Args[2]))
}
