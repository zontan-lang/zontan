# std.smc

```
import std.smc (SmcError, read_smc_key, write_smc_key)
```

Reads and writes keys of the System Management Controller of an Apple silicon Mac: the firmware that holds the
charge limit, the fans and the power settings. The grant is strong: with root, `smc` over every key is the power to
change how the machine charges, cools and powers itself. Run a program with the keys it needs listed,
`--allow-smc=bfD0,bfE0`, never the bare `--allow-smc`. The module is `preview`.

| Item | Meaning |
|---|---|
| `read_smc_key(key: Str) -> Result[Bytes, SmcError]` uses `smc` | The key's bytes; the `Bytes` has exactly the key's size |
| `write_smc_key(key: Str, data: Bytes) -> Result[Unit, SmcError]` uses `smc` | Writes `data`, which must have the key's size; needs root |
| `enum SmcError { SmcUnavailable, NoSuchKey, BadKey, WrongSize(Int), TooLarge(Int), NotGranted, NeedsRoot, SmcRefused(Int), SystemRefused(Int) }` | Why a call failed |

| Error | When |
|---|---|
| `BadKey` | The key is not exactly four bytes, each a printable ASCII byte (space to `~`); no system call is made |
| `SmcUnavailable` | No SMC: the target is not `macos-arm64` (Linux, wasm), or the Mac has no `AppleSMC` service (a virtual machine) |
| `NoSuchKey` | This Mac's SMC does not know the key |
| `WrongSize(size)` | `write_smc_key` with `data` of another length than the key's `size`; nothing is written. std never pads or cuts |
| `TooLarge(size)` | The key holds more than 32 bytes, more than one call carries |
| `NotGranted` | The run policy does not list the key; stderr gets a `zontan: denied smc("<key>")` line |
| `NeedsRoot` | The system refused a write because the process is not root |
| `SmcRefused(code)` | The call reached the SMC and it answered with another non-zero result |
| `SystemRefused(code)` | The system refused to open the SMC or make the call; `code` is its return code. A child of a sandboxed program lands here (its profile has no SMC rule) |

- Bytes in, bytes out: std does not decode a key's type. A key is named by its four characters, case counts
  (`bfD0` is not `BFD0`). Which key means what differs from one Mac to the next; the program keeps that knowledge.
- Each call opens the SMC, makes two requests (the key's size, then the read or write) and closes it: about half a
  millisecond for a read. No handle to keep or close.
- Reading needs no root. Writing does, and is the system's check, not Zontan's.
- `--allow-smc` lists keys separated by commas; a bare flag grants every key. A listed key may be read and written.
  `--allow-smc` together with `--allow-run` is a usage error: a child process would keep the SMC rule of the
  sandbox and no key list would bind it.
- On a target without an SMC both functions return `Err(SmcUnavailable)`, so a program that handles it is portable.
  A web page cannot use `smc` (E0303).

## Example

```
module charge_band

import std.io (print)
import std.smc (SmcError, read_smc_key)

fn percent_of(key: Str) -> Result[Int, SmcError] uses smc {
    let bytes = read_smc_key(key)?
    Ok(bytes[0])
}

fn describe(error: SmcError) -> Str {
    match error {
        SmcUnavailable => "no SMC on this machine",
        NoSuchKey => "this Mac has no such key",
        NotGranted => "run with --allow-smc=bfD0,bfE0",
        _ => "the SMC refused",
    }
}

fn charge_band() -> Result[Str, SmcError] uses smc {
    let upper = percent_of("bfD0")?
    let lower = percent_of("bfE0")?
    Ok("charging stops at ${upper}%, starts again under ${lower}%")
}

fn main() -> Result[Unit, Str] uses io, smc {
    match charge_band() {
        Ok(text) => print(text),
        Err(error) => print(describe(error)),
    }
    Ok(())
}
```

`zontan run --allow-smc=bfD0,bfE0 charge_band.zt` on a Mac whose firmware holds the band prints:

```
charging stops at 80%, starts again under 70%
```

The same run on Linux prints `no SMC on this machine`.
