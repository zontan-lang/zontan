use std::io::Read;

const MEMORY_SIZE: usize = 4096;
const REGISTERS: usize = 8;
const INSTRUCTION_BYTES: usize = 4;

const LOAD_IMMEDIATE: u8 = 0;
const ADD: u8 = 1;
const XOR: u8 = 2;
const LOAD_BYTE: u8 = 3;
const STORE_BYTE: u8 = 4;
const DECREMENT: u8 = 5;
const JUMP_NOT_ZERO: u8 = 6;
const HALT: u8 = 7;
const MULTIPLY: u8 = 8;
const ADD_IMMEDIATE: u8 = 9;

struct Machine {
    regs: Vec<i64>,
    memory: Vec<u8>,
    pc: usize,
    steps: i64,
}

fn program() -> Vec<u8> {
    vec![
        LOAD_IMMEDIATE, 1, 0, 1,
        LOAD_IMMEDIATE, 3, 0, 0,
        LOAD_IMMEDIATE, 4, 0, 31,
        ADD_IMMEDIATE, 3, 0, 7,
        LOAD_BYTE, 2, 3, 0,
        MULTIPLY, 1, 4, 0,
        ADD, 1, 2, 0,
        STORE_BYTE, 3, 1, 0,
        XOR, 2, 1, 0,
        ADD, 5, 2, 0,
        DECREMENT, 0, 0, 0,
        JUMP_NOT_ZERO, 0, 0, 3,
        HALT, 0, 0, 0,
    ]
}

fn initial_memory() -> Vec<u8> {
    let mut state: i64 = 42;
    let mut memory = Vec::new();
    for _ in 0..MEMORY_SIZE {
        state = (state * 1103515245 + 12345) % 2147483648;
        memory.push(((state / 65536) % 256) as u8);
    }
    memory
}

fn run(code: &[u8], m: &mut Machine) {
    loop {
        let at = m.pc * INSTRUCTION_BYTES;
        let op = code[at];
        let a = code[at + 1] as usize;
        let b = code[at + 2] as usize;
        let c = code[at + 3] as usize;
        m.pc += 1;
        m.steps += 1;
        match op {
            LOAD_IMMEDIATE => m.regs[a] = (b * 256 + c) as i64,
            ADD => m.regs[a] = (m.regs[a] + m.regs[b]) % 16777216,
            XOR => m.regs[a] = m.regs[a] ^ m.regs[b],
            LOAD_BYTE => m.regs[a] = m.memory[m.regs[b] as usize % MEMORY_SIZE] as i64,
            STORE_BYTE => {
                let at = m.regs[a] as usize % MEMORY_SIZE;
                m.memory[at] = (m.regs[b] % 256) as u8;
            }
            DECREMENT => m.regs[a] -= 1,
            JUMP_NOT_ZERO => {
                if m.regs[a] != 0 {
                    m.pc = c;
                }
            }
            HALT => return,
            MULTIPLY => m.regs[a] = (m.regs[a] * m.regs[b]) % 16777216,
            _ => m.regs[a] = (m.regs[a] + (b * 256 + c) as i64) % 16777216,
        }
    }
}

fn main() {
    let mut input = String::new();
    std::io::stdin().read_to_string(&mut input).unwrap();
    let n: i64 = input.trim().parse().unwrap();
    let mut regs = vec![0i64; REGISTERS];
    regs[0] = n;
    let mut machine = Machine { regs, memory: initial_memory(), pc: 0, steps: 0 };
    run(&program(), &mut machine);
    let memory_sum: i64 = machine.memory.iter().map(|&x| x as i64).sum();
    println!("hash {}", machine.regs[1]);
    println!("accumulator {}", machine.regs[5]);
    println!("memory {}", memory_sum);
    println!("steps {}", machine.steps);
}
