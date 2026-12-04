package main

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"strconv"
	"strings"
	"syscall"
	"time"
)

const defaultTimeoutMs = 1000

func isDecimal(text string) bool {
	if text == "" {
		return false
	}
	for _, c := range text {
		if c < '0' || c > '9' {
			return false
		}
	}
	return true
}

func parseArgs(args []string) (string, int, error) {
	path, havePath, timeout := "", false, 0
	for i := 0; i < len(args); i++ {
		arg := args[i]
		if arg == "--timeout-ms" {
			if timeout != 0 || i+1 >= len(args) {
				return "", 0, errors.New("--timeout-ms needs exactly one value")
			}
			value, err := strconv.Atoi(args[i+1])
			if !isDecimal(args[i+1]) || err != nil || value < 1 {
				return "", 0, errors.New("--timeout-ms needs a positive integer")
			}
			timeout = value
			i++
			continue
		}
		if strings.HasPrefix(arg, "-") {
			return "", 0, fmt.Errorf("unknown option %s", arg)
		}
		if havePath {
			return "", 0, errors.New("only one jobs file is allowed")
		}
		path, havePath = arg, true
	}
	if !havePath {
		return "", 0, errors.New("missing jobs file")
	}
	if timeout == 0 {
		timeout = defaultTimeoutMs
	}
	return path, timeout, nil
}

type job struct {
	name    string
	command []string
}

func readJobs(path string) ([]job, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, fmt.Errorf("cannot read %s: %v", path, err)
	}
	var jobs []job
	for i, line := range strings.Split(string(data), "\n") {
		if line == "" {
			continue
		}
		fields := strings.Split(line, " ")
		if len(fields) < 2 {
			return nil, fmt.Errorf("line %d: expected <name> <program> [<arg> ...]", i+1)
		}
		for _, f := range fields {
			if f == "" {
				return nil, fmt.Errorf("line %d: empty field", i+1)
			}
		}
		jobs = append(jobs, job{fields[0], fields[1:]})
	}
	return jobs, nil
}

func verdict(j job, timeoutMs int) (string, string) {
	ctx, cancel := context.WithTimeout(context.Background(), time.Duration(timeoutMs)*time.Millisecond)
	defer cancel()
	cmd := exec.CommandContext(ctx, j.command[0], j.command[1:]...)
	var out bytes.Buffer
	cmd.Stdout = &out
	err := cmd.Run()
	if ctx.Err() != nil {
		return "timeout", j.name + " timeout"
	}
	var exit *exec.ExitError
	if errors.As(err, &exit) {
		status := exit.ExitCode()
		if wait, ok := exit.Sys().(syscall.WaitStatus); ok && wait.Signaled() {
			status = 128 + int(wait.Signal())
		}
		return "failed", fmt.Sprintf("%s failed %d", j.name, status)
	}
	if err != nil {
		return "not started", j.name + " not started"
	}
	return "ok", fmt.Sprintf("%s ok %d", j.name, out.Len())
}

func main() {
	path, timeoutMs, err := parseArgs(os.Args[1:])
	if err != nil {
		fmt.Fprintf(os.Stderr, "usage: runjobs <jobs_file> [--timeout-ms N] (%v)\n", err)
		os.Exit(2)
	}
	jobs, err := readJobs(path)
	if err != nil {
		fmt.Fprintf(os.Stderr, "error: %v\n", err)
		os.Exit(2)
	}
	counts := map[string]int{}
	for _, j := range jobs {
		kind, line := verdict(j, timeoutMs)
		counts[kind]++
		fmt.Println(line)
	}
	fmt.Printf("summary: %d ok, %d failed, %d timeout, %d not started\n", counts["ok"], counts["failed"], counts["timeout"], counts["not started"])
	if counts["ok"] != len(jobs) {
		os.Exit(1)
	}
}
