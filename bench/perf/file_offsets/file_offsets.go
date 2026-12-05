package main

import (
	"fmt"
	"os"
	"strconv"
	"syscall"
)

const (
	page      = 4096
	pages     = 262144
	fOfdSetlk = 37
)

func nextState(state uint64) uint64 {
	return state * 48271 % 2147483647
}

func pageOf(state uint64) int64 {
	return int64(state % pages)
}

func fill() []byte {
	data := make([]byte, page)
	for i := range data {
		data[i] = byte(i % 251)
	}
	return data
}

func check(err error) {
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func reads(file *os.File, rounds int64) int64 {
	buffer := make([]byte, page)
	state := uint64(1)
	sum := int64(0)
	for i := int64(0); i < rounds; i++ {
		state = nextState(state)
		got, err := file.ReadAt(buffer, pageOf(state)*page)
		check(err)
		sum += int64(buffer[got-1])
	}
	return sum
}

func writes(file *os.File, rounds int64) int64 {
	data := fill()
	state := uint64(1)
	for i := int64(0); i < rounds; i++ {
		state = nextState(state)
		_, err := file.WriteAt(data, pageOf(state)*page)
		check(err)
	}
	return rounds
}

func lock(file *os.File, kind int16) error {
	rangeLock := syscall.Flock_t{Type: kind, Whence: 0}
	return syscall.FcntlFlock(file.Fd(), fOfdSetlk, &rangeLock)
}

func locks(file *os.File, rounds int64) int64 {
	held := int64(0)
	for i := int64(0); i < rounds; i++ {
		if lock(file, syscall.F_WRLCK) == nil {
			held++
		}
		check(lock(file, syscall.F_UNLCK))
	}
	return held
}

func syncs(file *os.File, rounds int64) int64 {
	data := fill()
	for i := int64(0); i < rounds; i++ {
		_, err := file.WriteAt(data, (i%pages)*page)
		check(err)
		check(file.Sync())
	}
	return rounds
}

func main() {
	file, err := os.OpenFile(os.Args[2], os.O_RDWR, 0)
	check(err)
	rounds, _ := strconv.ParseInt(os.Args[3], 10, 64)
	var result int64
	switch os.Args[1] {
	case "read":
		result = reads(file, rounds)
	case "write":
		result = writes(file, rounds)
	case "lock":
		result = locks(file, rounds)
	default:
		result = syncs(file, rounds)
	}
	fmt.Println(result)
}
