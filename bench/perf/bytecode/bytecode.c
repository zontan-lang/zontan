#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#define MEMORY_SIZE 4096
#define REGISTERS 8
#define INSTRUCTION_BYTES 4

enum {
    LOAD_IMMEDIATE, ADD, XOR, LOAD_BYTE, STORE_BYTE, DECREMENT, JUMP_NOT_ZERO, HALT, MULTIPLY, ADD_IMMEDIATE
};

typedef struct {
    long regs[REGISTERS];
    uint8_t memory[MEMORY_SIZE];
    long pc;
    long steps;
} Machine;

static const uint8_t PROGRAM[] = {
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
};

static void initial_memory(Machine *m) {
    long state = 42;
    for (int i = 0; i < MEMORY_SIZE; i++) {
        state = (state * 1103515245 + 12345) % 2147483648;
        m->memory[i] = (uint8_t)((state / 65536) % 256);
    }
}

static void run(const uint8_t *code, Machine *m) {
    for (;;) {
        long at = m->pc * INSTRUCTION_BYTES;
        uint8_t op = code[at];
        long a = code[at + 1];
        long b = code[at + 2];
        long c = code[at + 3];
        m->pc++;
        m->steps++;
        switch (op) {
        case LOAD_IMMEDIATE:
            m->regs[a] = b * 256 + c;
            break;
        case ADD:
            m->regs[a] = (m->regs[a] + m->regs[b]) % 16777216;
            break;
        case XOR:
            m->regs[a] = m->regs[a] ^ m->regs[b];
            break;
        case LOAD_BYTE:
            m->regs[a] = m->memory[m->regs[b] % MEMORY_SIZE];
            break;
        case STORE_BYTE:
            m->memory[m->regs[a] % MEMORY_SIZE] = (uint8_t)(m->regs[b] % 256);
            break;
        case DECREMENT:
            m->regs[a]--;
            break;
        case JUMP_NOT_ZERO:
            if (m->regs[a] != 0) {
                m->pc = c;
            }
            break;
        case HALT:
            return;
        case MULTIPLY:
            m->regs[a] = (m->regs[a] * m->regs[b]) % 16777216;
            break;
        default:
            m->regs[a] = (m->regs[a] + b * 256 + c) % 16777216;
            break;
        }
    }
}

int main(void) {
    long n = 0;
    if (scanf("%ld", &n) != 1) {
        return 1;
    }
    Machine *m = calloc(1, sizeof(Machine));
    m->regs[0] = n;
    initial_memory(m);
    run(PROGRAM, m);
    long memory_sum = 0;
    for (int i = 0; i < MEMORY_SIZE; i++) {
        memory_sum += m->memory[i];
    }
    printf("hash %ld\n", m->regs[1]);
    printf("accumulator %ld\n", m->regs[5]);
    printf("memory %ld\n", memory_sum);
    printf("steps %ld\n", m->steps);
    free(m);
    return 0;
}
