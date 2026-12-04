package main

import (
	"fmt"
	"os"
	"os/exec"
)

func main() {
	out, err := exec.Command("cat", os.Args[1]).Output()
	status := 0
	if err != nil {
		status = 1
	}
	fmt.Println(len(out), status)
}
