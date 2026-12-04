package main

import (
	"fmt"
	"os"
	"strconv"
	"sync"
	"time"
)

func main() {
	tasks, _ := strconv.Atoi(os.Args[1])
	steps, _ := strconv.Atoi(os.Args[2])
	var lock sync.Mutex
	total := 0
	var group sync.WaitGroup
	start := time.Now()
	for t := 0; t < tasks; t++ {
		group.Add(1)
		go func() {
			defer group.Done()
			for i := 0; i < steps; i++ {
				lock.Lock()
				total += i % 7
				lock.Unlock()
			}
		}()
	}
	group.Wait()
	fmt.Printf("tasks %d steps %d ns_per_step %d\n", tasks, steps, time.Since(start).Nanoseconds()/int64(tasks*steps))
}
