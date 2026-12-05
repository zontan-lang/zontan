package main

import (
	"fmt"
	"math/rand"
	"os"
	"regexp"
	"strconv"
	"strings"
)

var numberPattern = regexp.MustCompile(`^[0-9]+$`)

func fail(code int, message string) {
	fmt.Fprintln(os.Stderr, "error: "+message)
	os.Exit(code)
}

func options(rest []string) map[string]int64 {
	values := map[string]int64{}
	for at := 0; at < len(rest); at += 2 {
		name := rest[at]
		_, seen := values[name]
		if (name != "--count" && name != "--seed") || seen || at+1 >= len(rest) || !numberPattern.MatchString(rest[at+1]) {
			fail(2, "bad option")
		}
		value, err := strconv.ParseInt(rest[at+1], 10, 64)
		if err != nil {
			fail(2, "number too large")
		}
		values[name] = value
	}
	return values
}

func escaped(text string) string {
	var out strings.Builder
	for _, c := range text {
		if c < 128 {
			out.WriteRune(c)
		} else {
			fmt.Fprintf(&out, "<U+%04X>", c)
		}
	}
	return out.String()
}

func excerpts(line string, number int, word string) []string {
	var found []string
	from := 0
	for {
		offset := strings.Index(line[from:], word)
		if offset < 0 {
			return found
		}
		at := from + offset
		before := []rune(line[:at])
		after := []rune(line[at+len(word):])
		context := string(before[max(len(before)-20, 0):]) + word + string(after[:min(len(after), 20)])
		found = append(found, fmt.Sprintf("%d:%d: %s", number, len(before)+1, escaped(context)))
		from = at + len(word)
	}
}

func picked(lines []string, count int, random *rand.Rand) []string {
	var kept []string
	wanted := min(count, len(lines))
	for index, line := range lines {
		if random.Intn(len(lines)-index) < wanted {
			kept = append(kept, line)
			wanted--
		}
	}
	return kept
}

func main() {
	argv := os.Args[1:]
	if len(argv) < 2 || argv[1] == "" {
		fail(2, "usage: excerpt <file> <word> [--count K] [--seed N]")
	}
	values := options(argv[2:])
	text, err := os.ReadFile(argv[0])
	if err != nil {
		fail(1, "cannot read "+argv[0])
	}
	var found []string
	for index, line := range strings.Split(strings.ReplaceAll(string(text), "\r\n", "\n"), "\n") {
		found = append(found, excerpts(line, index+1, argv[1])...)
	}
	if count, wanted := values["--count"]; wanted {
		seed, seeded := values["--seed"]
		if !seeded {
			seed = rand.Int63()
		}
		found = picked(found, int(count), rand.New(rand.NewSource(seed)))
	}
	for _, line := range found {
		fmt.Println(line)
	}
}
