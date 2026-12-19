---
name: zontan
description: Use when writing, changing or running Zontan (.zt) programs
---

# Zontan

Zontan is a small statically typed language with its own compiler, `zontan`. Its documentation ships with the
compiler; nothing else about it is reliable, including what you remember.

1. Run `zontan doc spec` and read all of it before writing code. It is the core language and names every topic.
2. `zontan doc` lists the other topics. Read the module topic (`zontan doc std.net`, ...) before using a standard
   module, and `zontan doc prelude` when an exact rule matters (sorting, slicing, conversions). For one function,
   `zontan doc <name>` (`zontan doc parse_json`) prints its import, signature and rules; `--short` after a topic
   prints only its signatures.
3. For a whole program, start from the topic of the same shape (`cli`, `stdin`, `http-client`, `http-server`,
   `parallel`, `web-page`): copy its structure, not its domain.
4. Write the whole draft, then run `zontan check <file> --fix`. It applies every mechanical fix; fix the remaining
   diagnostics by hand, using the section each one cites (`§5` is section 5 of `zontan doc spec`).
5. Put `test` blocks next to the code and run `zontan test <file>`; run the program with `zontan run <file> [args]`
   or build it with `zontan build <file> -o <out>`.

Install this skill by saving it as `zontan/SKILL.md` in your agent's skills directory:

```
mkdir -p <skills-dir>/zontan && zontan doc skill > <skills-dir>/zontan/SKILL.md
```
