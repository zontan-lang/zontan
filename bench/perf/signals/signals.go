package main

import (
	"os"
	"os/signal"
	"syscall"
)

func main() {
	arrivals := make(chan os.Signal, 1)
	signal.Notify(arrivals, syscall.SIGUSR1, syscall.SIGTERM)
	os.Stderr.WriteString("r\n")
	for <-arrivals == syscall.SIGUSR1 {
		os.Stderr.WriteString(".\n")
	}
}
