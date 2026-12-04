# Assembler

Assemble and run a program for a small 8-bit machine, and return what it prints.

## Result

The result is a list of strings: the values the program printed, in order, each in decimal (`"7"`, `"255"`). When
the program does not assemble, the result is a single string `"error L: KIND"` (no values), where `L` is the line
number of the error and `KIND` one of the words below. When it stops with a run-time error, the result is the values
printed so far followed by `"error L: KIND"`.

## Lines

- The source is split at every `"\n"` into lines, numbered from 1. Whitespace means spaces and tabs.
- A line is cut at its first `;`: the rest is a comment. Then it is trimmed of whitespace.
- A line with more than one `:` is a `syntax` error. With one `:`, the text before it, trimmed, is a label definition
  and the text after it, trimmed, is the statement; without one, the whole line is the statement.
- A label name is an ASCII letter or `_` followed by any ASCII letters, digits and `_` (`loop`, `_x1`). A register
  name (below) is not a label name. Labels are case-sensitive.
- An empty statement does nothing. Otherwise the mnemonic is the statement up to its first whitespace and the rest,
  trimmed, is the operand text. Mnemonics are case-insensitive (`MOV` is `mov`). An empty operand text means no
  operands; otherwise it is split at every `,` into operands, each trimmed.

## Operands

Each operand has one of these forms; anything else is a `syntax` error:

- a register `r0`, `r1`, `r2` or `r3`, case-insensitive (`R2`);
- a number: an optional `-` followed by decimal digits (`5`, `-1`, `007`), `0x` followed by one or more hexadecimal
  digits in either case (`0xff`, `0xFF`; not `0XFF`), or one printable ASCII character between single quotes (`'a'` is 97, `' '` is 32). A
  number must be in `-128`..`255`; a negative number `n` stands for `n + 256`;
- a memory operand `[x]`, where `x`, trimmed, is a number (which must be in `0`..`255`), a register or a name;
- a name: a label name, which refers to a label.

A number outside its range is a `range` error.

## Statements

`R` is a register, `V` a register, a number or a name, `M` a memory operand and `L` a name.

| Statement | Effect |
|---|---|
| `nop` | nothing |
| `halt` | stops the program |
| `mov R, V` | `R = V` |
| `ld R, M` | `R =` the byte at the address |
| `st M, R` | the byte at the address `= R` |
| `add R, V` / `adc R, V` | `R = R + V` / `R = R + V + C` |
| `sub R, V` | `R = R - V` |
| `cmp R, V` | as `sub`, but `R` is not changed |
| `and R, V` / `or R, V` / `xor R, V` | bitwise |
| `inc R` / `dec R` | `R = R + 1` / `R = R - 1` |
| `shl R` / `shr R` | shift left / right by one bit |
| `push R` / `pop R` | push `R` onto the stack / pop the top of the stack into `R` |
| `jmp L` | jump to `L` |
| `jz L` / `jnz L` / `jc L` / `jnc L` / `jn L` | jump to `L` when Z is set / Z is clear / C is set / C is clear / N is set |
| `call L` | push the index of the next instruction, then jump to `L` |
| `ret` | pop a value and continue at the instruction with that index |
| `out V` | print `V` |
| `.byte V, ...` | one or more numbers, stored in memory (below) |

## Labels

Every statement except `.byte` is an instruction; instructions are numbered from 0 in source order. Every operand of
every `.byte` takes one byte of memory, at addresses from 0 in source order. Both hold whether or not the line has an
error (a statement with an unknown mnemonic is an instruction).

A label refers to the first non-empty statement on its own line or after it. If that statement is `.byte`, the label
is a data label and its value is the address of that statement's first byte; otherwise (also when no statement
follows) it is a code label and its value is the index of that instruction (or the number of instructions).

The operand `L` of a jump or `call` must name a code label. A name in place of `V`, or inside `[ ]`, must name a data
label and stands for its address. A name used any other way, or that is not defined, is a `label` error.

## Errors

The words are `syntax`, `label`, `mnemonic`, `operand` and `range`. Each line is checked in this order, and the first
problem found is that line's error:

1. a `syntax` error in the `:` rule or the label name;
2. a label name that an earlier line already defined: `label` (the earlier definition stays);
3. a mnemonic that is not in the table: `mnemonic`;
4. an empty operand after splitting (`mov r0,`, `mov ,r1`): `syntax`;
5. the wrong number of operands: `operand`;
6. each operand from left to right: its form (`syntax`), then a form not allowed in that position (`operand`), then
   its range (`range`);
7. a `.byte` operand whose address would be 256 or more: `range`;
8. each name operand from left to right, as described under Labels: `label`.

Steps 1 to 7 do not depend on other lines. A line with an error at step 1 has no label and no statement. Any
other line with an error still defines its label (unless it is a duplicate) and keeps its statement, and every
operand after splitting counts for `.byte`. Of all
lines with an error, the one with the smallest number is reported.

## Running

The machine has the registers `r0`-`r3`, a memory of 256 bytes, the flags Z, C and N, and a stack. All values are
bytes `0`..`255`. At the start, registers are 0, flags are clear, the stack is empty, memory holds the `.byte` values
at their addresses and 0 elsewhere, and execution starts at instruction 0.

- `add`, `adc`, `sub`, `cmp`, `and`, `or`, `xor`, `inc`, `dec`, `shl` and `shr` keep the low 8 bits of the result
  and then set Z when the result is 0 and N when it is 128 or more (clear otherwise). They set C as follows: `add` and
  `adc` when the full sum is above 255; `sub` and `cmp` when `R` is smaller than `V`; `and`, `or` and `xor` clear it;
  `shl` and `shr` set it to the bit shifted out; `inc` and `dec` leave it unchanged.
- No other instruction changes a flag.
- The stack holds at most 16 values. `push` or `call` on a full stack, or `pop` or `ret` on an empty one, stops the
  program with a `stack` error on that line.
- Execution stops without an error after `halt`, or when the next index is the number of instructions or more.
- At most 10000 instructions run. When the next instruction would be the 10001st, the program stops with a `limit`
  error on that instruction's line.

## Interface (Zontan)

Module `asm`:

```
pub fn run(source: Str) -> List[Str]
```

## Interface (Python)

File `solution.py`:

```python
def run(source: str) -> list[str]: ...
```
