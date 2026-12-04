# Patterns for stateful programs

Value semantics changes how state is threaded, not what the program does. These are the standard shapes; reuse them
instead of designing your own. The module below checks and passes its test.

- **Cursor** (`Cursor`, `expect_char`, `read_number`): a scanner or parser is a struct with a position, passed `mut`
  to every step. Each step returns `Result` and uses `?`; the caller keeps the cursor in a `let mut` variable.
- **Machine** (`Bank`, `apply`, `apply_all`): all mutable state of a simulation or interpreter lives in one struct
  passed `mut` down the call chain. Pure helpers (`balance_of`) take it by value.
- **Early exit signal** (`Flow`): a step that can stop the whole run returns `Result[Flow, E]`; the loop matches on
  it. Use the same shape for `return`/`break` inside an interpreted program (`enum Flow { Next, Return(Value) }`).
- **Partial results on failure** (`run_bank`): a `mut` argument keeps its final value even when the call returns
  `Err` through `?`, so the boundary function can report both the state so far and the error.
- **Keyed state** (`Map` with `insert`/`get`): prefer `Map[Str, V]` over a list of records searched by name.
  `m[k] = v` adds or replaces.
- **Nested scopes** (`Scopes`): a stack of maps; push a frame on entry and `take(len - 1)` on exit; look up from the
  innermost frame; change a frame in place with `s.frames[i][name] = value`.
- **Update one record in a list** (`set_qty`): find its index and assign the field: `items[i].qty = qty`.
- **Accumulate** (`qty_by_initial`, `validate_all`): `let mut` collection, reassigned in a `for` loop; validate every
  input in one pass and return the first `Err`.
- **Tree walk** (`eval`, `fold_constants`): recursion over an enum; `?` on each child; rebuild unchanged nodes with a
  catch-all binding.

```
module cookbook

pub struct Cursor {
    chars: List[Str],
    pos: Int,
}

fn at_end(c: Cursor) -> Bool {
    c.pos >= c.chars.len()
}

fn peek_char(c: Cursor) -> Str {
    c.chars.get(c.pos).unwrap_or("")
}

fn expect_char(c: mut Cursor, want: Str) -> Result[Unit, Str] {
    if peek_char(c) != want {
        return Err("expected `${want}` at ${c.pos}")
    }
    c.pos += 1
    Ok(())
}

fn read_number(c: mut Cursor) -> Result[Int, Str] {
    let start = c.pos
    while !at_end(c) && peek_char(c).is_digit() {
        c.pos += 1
    }
    if c.pos == start {
        return Err("expected a number at ${start}")
    }
    Ok(to_int(c.chars.take(c.pos).drop(start).join("")).unwrap_or(0))
}

pub fn parse_pair(text: Str) -> Result[List[Int], Str] {
    let mut c = Cursor { chars: text.chars(), pos: 0 }
    expect_char(mut c, "(")?
    let a = read_number(mut c)?
    expect_char(mut c, ",")?
    let b = read_number(mut c)?
    expect_char(mut c, ")")?
    Ok([a, b])
}

pub enum Command {
    Deposit { account: Str, amount: Int },
    Withdraw { account: Str, amount: Int },
    Open(Str),
    Halt,
}

pub enum BankError {
    UnknownAccount(Str),
    Insufficient { account: Str, needed: Int },
    TooManySteps,
}

pub struct Bank {
    balances: Map[Str, Int],
    log: List[Str],
    steps: Int,
}

enum Flow {
    Continue,
    Stop,
}

fn balance_of(bank: Bank, account: Str) -> Result[Int, BankError] {
    bank.balances.get(account).ok_or(UnknownAccount(account))
}

fn apply(bank: mut Bank, cmd: Command) -> Result[Flow, BankError] {
    bank.steps += 1
    if bank.steps > 100 {
        return Err(TooManySteps)
    }
    match cmd {
        Open(account) => bank.balances[account] = 0,
        Deposit { account, amount } => {
            let old = balance_of(bank, account)?
            bank.balances[account] = old + amount
        }
        Withdraw { account, amount } => {
            let old = balance_of(bank, account)?
            if old < amount {
                return Err(Insufficient { account: account, needed: amount - old })
            }
            bank.balances[account] = old - amount
        }
        Halt => return Ok(Stop),
    }
    bank.log = bank.log.push("ok ${bank.steps}")
    Ok(Continue)
}

fn apply_all(bank: mut Bank, cmds: List[Command]) -> Result[Unit, BankError] {
    for cmd in cmds {
        match apply(mut bank, cmd)? {
            Stop => return Ok(()),
            Continue => {}
        }
    }
    Ok(())
}

pub struct Report {
    log: List[Str],
    error: Option[BankError],
}

pub fn run_bank(cmds: List[Command]) -> Report {
    let mut bank = Bank { balances: empty_map(), log: [], steps: 0 }
    match apply_all(mut bank, cmds) {
        Ok(_) => Report { log: bank.log, error: None },
        Err(e) => Report { log: bank.log, error: Some(e) },
    }
}

pub struct Scopes {
    frames: List[Map[Str, Int]],
}

fn lookup(s: Scopes, name: Str) -> Option[Int] {
    for frame in s.frames.reverse() {
        match frame.get(name) {
            Some(v) => return Some(v),
            None => {}
        }
    }
    None
}

fn declare(s: mut Scopes, name: Str, value: Int) -> Unit {
    s.frames[s.frames.len() - 1][name] = value
}

fn assign(s: mut Scopes, name: Str, value: Int) -> Result[Unit, Str] {
    let mut i = s.frames.len() - 1
    while i >= 0 {
        if s.frames[i].has_key(name) {
            s.frames[i][name] = value
            return Ok(())
        }
        i -= 1
    }
    Err("unknown variable `${name}`")
}

fn with_new_frame(s: mut Scopes, names: List[Str]) -> Int {
    s.frames = s.frames.push(empty_map())
    for name in names {
        declare(mut s, name, name.len())
    }
    let total = names.map(fn(n) { lookup(s, n).unwrap_or(0) }).sum()
    s.frames = s.frames.take(s.frames.len() - 1)
    total
}

pub struct Item {
    name: Str,
    qty: Int,
}

fn set_qty(items: mut List[Item], name: Str, qty: Int) -> Unit {
    for entry in items.enumerate() {
        if entry.item.name == name {
            items[entry.index].qty = qty
        }
    }
}

fn qty_by_initial(items: List[Item]) -> Map[Str, Int] {
    let mut totals: Map[Str, Int] = empty_map()
    for i in items {
        let key = i.name.slice(0, 1)
        totals[key] = totals.get(key).unwrap_or(0) + i.qty
    }
    totals
}

fn validate_all(items: List[Item]) -> Result[List[Item], Str] {
    let mut seen: Map[Str, Bool] = empty_map()
    for i in items {
        if seen.has_key(i.name) {
            return Err("duplicate item `${i.name}`")
        }
        if i.qty < 0 {
            return Err("negative quantity for `${i.name}`")
        }
        seen[i.name] = true
    }
    Ok(items)
}

pub enum Expr {
    Num(Int),
    Add(Expr, Expr),
    Div(Expr, Expr),
}

fn eval(e: Expr) -> Result[Int, Str] {
    match e {
        Num(n) => Ok(n),
        Add(a, b) => Ok(eval(a)? + eval(b)?),
        Div(a, b) => {
            let d = eval(b)?
            if d == 0 { Err("division by zero") } else { Ok(eval(a)? / d) }
        }
    }
}

fn fold_constants(e: Expr) -> Expr {
    match e {
        Add(a, b) => {
            let l = fold_constants(a)
            let r = fold_constants(b)
            match l {
                Num(x) => match r {
                    Num(y) => Num(x + y),
                    _ => Add(l, r),
                },
                _ => Add(l, r),
            }
        }
        Div(a, b) => Div(fold_constants(a), fold_constants(b)),
        same => same,
    }
}

test "cookbook" {
    assert parse_pair("(12,3)") == Ok([12, 3])
    assert parse_pair("(12;3)") == Err("expected `,` at 3")
    let report = run_bank([Open("a"), Deposit { account: "a", amount: 5 }, Withdraw { account: "a", amount: 9 }])
    assert report.log == ["ok 1", "ok 2"]
    assert report.error == Some(Insufficient { account: "a", needed: 4 })
    assert run_bank([Open("a"), Halt, Open("b")]).log == ["ok 1"]
    let mut s = Scopes { frames: [empty_map()] }
    declare(mut s, "x", 1)
    assert with_new_frame(mut s, ["ab", "x"]) == 3
    assert lookup(s, "x") == Some(1)
    assert lookup(s, "ab") == None
    match assign(mut s, "x", 7) {
        Ok(_) => assert lookup(s, "x") == Some(7),
        Err(_) => assert false,
    }
    assert assign(mut s, "y", 1) == Err("unknown variable `y`")
    let items = [Item { name: "apple", qty: 2 }, Item { name: "avocado", qty: 3 }, Item { name: "bean", qty: 1 }]
    let mut stock = items
    set_qty(mut stock, "bean", 9)
    assert stock[2].qty == 9 && items[2].qty == 1
    assert qty_by_initial(items).get("a") == Some(5)
    assert validate_all(items + [Item { name: "bean", qty: 1 }]) == Err("duplicate item `bean`")
    assert eval(Add(Num(1), Div(Num(6), Num(2)))) == Ok(4)
    assert eval(Div(Num(1), Num(0))) == Err("division by zero")
    assert fold_constants(Div(Add(Num(1), Num(2)), Num(3))) == Div(Num(3), Num(3))
}
```
