package main

import (
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"strings"
)

const otherGroup = "other"

func fail(message string) {
	fmt.Fprintln(os.Stderr, message)
	os.Exit(2)
}

func asciiLower(text string) string {
	return strings.Map(func(r rune) rune {
		if r >= 'A' && r <= 'Z' {
			return r + 'a' - 'A'
		}
		return r
	}, text)
}

func splitName(name string) (group, stem, suffix string) {
	dot := strings.LastIndexByte(name, '.')
	if dot <= 0 || dot == len(name)-1 {
		return otherGroup, name, ""
	}
	return asciiLower(name[dot+1:]), name[:dot], name[dot:]
}

func taken(path string) bool {
	_, err := os.Lstat(path)
	return err == nil
}

func freeName(folder, name, stem, suffix string) string {
	if !taken(filepath.Join(folder, name)) {
		return name
	}
	n := 2
	for taken(filepath.Join(folder, fmt.Sprintf("%s-%d%s", stem, n, suffix))) {
		n++
	}
	return fmt.Sprintf("%s-%d%s", stem, n, suffix)
}

func main() {
	if len(os.Args) != 2 {
		fail("usage: sortdir <dir>")
	}
	root := os.Args[1]
	if info, err := os.Stat(root); err != nil || !info.IsDir() {
		fail(fmt.Sprintf("error: %s: not a directory", root))
	}
	entries, err := os.ReadDir(root)
	if err != nil {
		fail("error: " + err.Error())
	}
	names := make([]string, len(entries))
	for i, entry := range entries {
		names[i] = entry.Name()
	}
	sort.Strings(names)
	moved, removed := 0, 0
	out := strings.Builder{}
	for _, name := range names {
		path := filepath.Join(root, name)
		info, err := os.Lstat(path)
		if err != nil {
			fail("error: " + err.Error())
		}
		if !info.Mode().IsRegular() {
			continue
		}
		if info.Size() == 0 {
			if err := os.Remove(path); err != nil {
				fail("error: " + err.Error())
			}
			fmt.Fprintf(&out, "REMOVED %s\n", name)
			removed++
			continue
		}
		group, stem, suffix := splitName(name)
		folder := filepath.Join(root, group)
		if err := os.MkdirAll(folder, 0o777); err != nil {
			fail("error: " + err.Error())
		}
		target := freeName(folder, name, stem, suffix)
		if err := os.Rename(path, filepath.Join(folder, target)); err != nil {
			fail("error: " + err.Error())
		}
		fmt.Fprintf(&out, "MOVED %s -> %s/%s\n", name, group, target)
		moved++
	}
	fmt.Fprintf(&out, "%d moved, %d removed\n", moved, removed)
	os.Stdout.WriteString(out.String())
}
