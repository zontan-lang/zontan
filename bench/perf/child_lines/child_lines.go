package main

import (
	"bufio"
	"fmt"
	"os"
	"os/exec"
	"strconv"
)

func spawn(program string, args ...string) (*exec.Cmd, *bufio.Reader) {
	cmd := exec.Command(program, args...)
	pipe, err := cmd.StdoutPipe()
	if err != nil {
		os.Exit(1)
	}
	if err := cmd.Start(); err != nil {
		os.Exit(1)
	}
	return cmd, bufio.NewReaderSize(pipe, 65536)
}

func main() {
	switch os.Args[1] {
	case "lines":
		cmd, reader := spawn("seq", "1", os.Args[2])
		lines, bytes := 0, 0
		for {
			line, err := reader.ReadSlice('\n')
			if len(line) > 0 {
				lines++
				bytes += len(line)
			}
			if err != nil && err != bufio.ErrBufferFull {
				break
			}
		}
		cmd.Wait()
		fmt.Println(lines, bytes)
	case "owned":
		cmd, reader := spawn("seq", "1", os.Args[2])
		lines, bytes := 0, 0
		for {
			line, err := reader.ReadString('\n')
			if len(line) > 0 {
				lines++
				bytes += len(line)
			}
			if err != nil {
				break
			}
		}
		cmd.Wait()
		fmt.Println(lines, bytes)
	case "first":
		rounds, _ := strconv.Atoi(os.Args[2])
		seen := 0
		for i := 0; i < rounds; i++ {
			cmd, reader := spawn("echo", "x")
			if _, err := reader.ReadString('\n'); err == nil {
				seen++
			}
			cmd.Wait()
		}
		fmt.Println(seen)
	default:
		cmd, reader := spawn("sleep", "3")
		fmt.Println("holding")
		reader.ReadString('\n')
		cmd.Wait()
	}
}
