# Bank ledger

Run a script of bank commands, rejecting the ones that fail.

## Commands

Split the text into lines on `"\n"`; line numbers are 1-based. Trim each line; skip empty lines and lines starting
with `#`. The words of a line are its pieces split on `" "`, ignoring empty pieces.

| Command | Effect |
|---|---|
| `open NAME LIMIT` | Open account `NAME` with balance 0 and overdraft limit `LIMIT` |
| `deposit NAME AMOUNT` | Add `AMOUNT` to the balance |
| `withdraw NAME AMOUNT` | Subtract `AMOUNT` from the balance |
| `transfer FROM TO AMOUNT` | Move `AMOUNT` from `FROM` to `TO` |
| `close NAME` | Close the account |

- `NAME` is non-empty and uses only `a-z`, `0-9` and `_`. `LIMIT` is one or more digits `0-9`. `AMOUNT` is one or more
  digits `0-9` with a value above zero. Numbers in the tests stay far from 64-bit overflow.
- A balance may go down to minus the account's limit, never below.

## Failures

A failing command changes nothing. It is recorded with its line number and reason, and the script continues.
Checks run in this order and the first failing one is the reason:

1. Bad command: an unknown command word, the wrong number of words, an invalid name, or an invalid number.
2. For `open`: a name that was ever opened before (even if closed since) is account exists.
3. For every other command, each named account in order of appearance (`FROM` fully before `TO`): a name never opened
   is unknown account, then a closed account is account closed.
4. `transfer` from an account to itself is same account.
5. A `withdraw` or `transfer` that would take the balance of the paying account below minus its limit is insufficient
   funds (naming the paying account). `close` of an account whose balance is not 0 is non-zero balance.

## Result

The balances of the accounts that are open at the end (closed accounts are left out), and the rejections in line
order.

## Interface (Zontan)

Module `ledger`:

```
pub enum Reason {
    BadCommand,
    UnknownAccount(Str),
    AccountExists(Str),
    AccountClosed(Str),
    InsufficientFunds(Str),
    NonZeroBalance(Str),
    SameAccount,
}

pub struct Rejection {
    line: Int,
    reason: Reason,
}

pub struct Ledger {
    balances: Map[Str, Int],
    rejections: List[Rejection],
}

pub fn run_ledger(text: Str) -> Ledger
```

## Interface (Python)

File `solution.py`:

```python
def run_ledger(text: str) -> tuple[dict[str, int], list[tuple[int, str, str | None]]]: ...
```

It returns `(balances, rejections)`. Each rejection is `(line, reason, account)` where `reason` is one of
`"bad_command"`, `"unknown_account"`, `"account_exists"`, `"account_closed"`, `"insufficient_funds"`,
`"non_zero_balance"`, `"same_account"`, and `account` is the account the reason names, or `None` for
`"bad_command"` and `"same_account"`.
