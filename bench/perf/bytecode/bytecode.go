package main

import (
	"fmt"
	"os"
)

const memorySize = 4096
const registers = 8
const instructionBytes = 4

const (
	loadImmediate = iota
	add
	xor
	loadByte
	storeByte
	decrement
	jumpNotZero
	halt
	multiply
	addImmediate
)

type machine struct {
	regs   []int64
	memory []byte
	pc     int
	steps  int64
}

func program() []byte {
	return []byte{
		loadImmediate, 1, 0, 1,
		loadImmediate, 3, 0, 0,
		loadImmediate, 4, 0, 31,
		addImmediate, 3, 0, 7,
		loadByte, 2, 3, 0,
		multiply, 1, 4, 0,
		add, 1, 2, 0,
		storeByte, 3, 1, 0,
		xor, 2, 1, 0,
		add, 5, 2, 0,
		decrement, 0, 0, 0,
		jumpNotZero, 0, 0, 3,
		halt, 0, 0, 0,
	}
}

func initialMemory() []byte {
	state := int64(42)
	memory := []byte{}
	for i := 0; i < memorySize; i++ {
		state = (state*1103515245 + 12345) % 2147483648
		memory = append(memory, byte((state/65536)%256))
	}
	return memory
}

func run(code []byte, m *machine) {
	for {
		at := m.pc * instructionBytes
		op := code[at]
		a := int(code[at+1])
		b := int(code[at+2])
		c := int(code[at+3])
		m.pc++
		m.steps++
		switch op {
		case loadImmediate:
			m.regs[a] = int64(b*256 + c)
		case add:
			m.regs[a] = (m.regs[a] + m.regs[b]) % 16777216
		case xor:
			m.regs[a] = m.regs[a] ^ m.regs[b]
		case loadByte:
			m.regs[a] = int64(m.memory[int(m.regs[b])%memorySize])
		case storeByte:
			m.memory[int(m.regs[a])%memorySize] = byte(m.regs[b] % 256)
		case decrement:
			m.regs[a]--
		case jumpNotZero:
			if m.regs[a] != 0 {
				m.pc = c
			}
		case halt:
			return
		case multiply:
			m.regs[a] = (m.regs[a] * m.regs[b]) % 16777216
		default:
			m.regs[a] = (m.regs[a] + int64(b*256+c)) % 16777216
		}
	}
}

func main() {
	var n int64
	fmt.Fscan(os.Stdin, &n)
	regs := make([]int64, registers)
	regs[0] = n
	m := &machine{regs: regs, memory: initialMemory()}
	run(program(), m)
	var memorySum int64
	for _, x := range m.memory {
		memorySum += int64(x)
	}
	fmt.Printf("hash %d\n", m.regs[1])
	fmt.Printf("accumulator %d\n", m.regs[5])
	fmt.Printf("memory %d\n", memorySum)
	fmt.Printf("steps %d\n", m.steps)
}
