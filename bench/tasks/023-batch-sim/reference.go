package main

import (
	"bufio"
	"fmt"
	"os"
	"strconv"
	"strings"
	"sync"
)

const modulus = 2147483648
const defaultWorkers = 4

type job struct {
	name  string
	seed  int64
	steps int64
}

type result struct {
	pos  int64
	peak int64
}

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
	path := ""
	havePath := false
	workers := 0
	for i := 0; i < len(args); i++ {
		arg := args[i]
		if arg == "--workers" {
			if workers != 0 || i+1 >= len(args) {
				return "", 0, fmt.Errorf("--workers needs exactly one value")
			}
			value, err := strconv.Atoi(args[i+1])
			if !isDecimal(args[i+1]) || err != nil || value < 1 {
				return "", 0, fmt.Errorf("--workers needs a positive integer")
			}
			workers = value
			i++
			continue
		}
		if strings.HasPrefix(arg, "-") {
			return "", 0, fmt.Errorf("unknown option %s", arg)
		}
		if havePath {
			return "", 0, fmt.Errorf("only one jobs file is allowed")
		}
		path = arg
		havePath = true
	}
	if !havePath {
		return "", 0, fmt.Errorf("missing jobs file")
	}
	if workers == 0 {
		workers = defaultWorkers
	}
	return path, workers, nil
}

func parseJob(line string, number int) (job, error) {
	fields := strings.Split(line, " ")
	if len(fields) != 3 {
		return job{}, fmt.Errorf("line %d: expected <name> <seed> <steps>", number)
	}
	if fields[0] == "" {
		return job{}, fmt.Errorf("line %d: empty name", number)
	}
	seed, err := strconv.ParseInt(fields[1], 10, 64)
	if !isDecimal(fields[1]) || err != nil || seed >= modulus {
		return job{}, fmt.Errorf("line %d: bad seed %q", number, fields[1])
	}
	steps, err := strconv.ParseInt(fields[2], 10, 64)
	if !isDecimal(fields[2]) || err != nil {
		return job{}, fmt.Errorf("line %d: bad steps %q", number, fields[2])
	}
	return job{fields[0], seed, steps}, nil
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
		parsed, err := parseJob(line, i+1)
		if err != nil {
			return nil, err
		}
		jobs = append(jobs, parsed)
	}
	return jobs, nil
}

func walk(j job) result {
	x := j.seed
	var pos, peak int64
	for s := int64(0); s < j.steps; s++ {
		x = (x*1103515245 + 12345) % modulus
		if (x/65536)%2 == 0 {
			pos++
		} else {
			pos--
		}
		if pos > peak {
			peak = pos
		}
		if -pos > peak {
			peak = -pos
		}
	}
	return result{pos, peak}
}

func runAll(jobs []job, workers int) []result {
	results := make([]result, len(jobs))
	slots := make(chan struct{}, workers)
	var group sync.WaitGroup
	for i, j := range jobs {
		group.Add(1)
		slots <- struct{}{}
		go func() {
			defer group.Done()
			results[i] = walk(j)
			<-slots
		}()
	}
	group.Wait()
	return results
}

func main() {
	path, workers, err := parseArgs(os.Args[1:])
	if err != nil {
		fmt.Fprintf(os.Stderr, "usage: batch <jobs_file> [--workers N] (%v)\n", err)
		os.Exit(2)
	}
	jobs, err := readJobs(path)
	if err != nil {
		fmt.Fprintf(os.Stderr, "error: %v\n", err)
		os.Exit(1)
	}
	results := runAll(jobs, workers)
	out := bufio.NewWriter(os.Stdout)
	defer out.Flush()
	for i, j := range jobs {
		fmt.Fprintf(out, "%s %d %d\n", j.name, results[i].pos, results[i].peak)
	}
}
