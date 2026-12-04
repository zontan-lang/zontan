# Bank ledger: frozen accounts

The existing ledger module below runs a script of bank commands. Extend it so that accounts can be frozen. Keep the
module name; the public interface changes as shown at the end. Everything not listed under Changes behaves as before.

## Changes

- New commands `freeze NAME` and `unfreeze NAME`.
- A frozen account still receives deposits and incoming transfers, but it cannot pay (`withdraw`, or `transfer` from
  it) and cannot be closed.
- New rejection reasons: account frozen and not frozen.
- The result also lists the frozen accounts.

## Commands

Split the text into lines on `"\n"`; line numbers are 1-based. Trim each line; skip empty lines and lines starting
with `#`. The words of a line are its pieces split on `" "`, ignoring empty pieces.

| Command | Effect |
|---|---|
| `open NAME LIMIT` | Open account `NAME` with balance 0, overdraft limit `LIMIT`, not frozen |
| `deposit NAME AMOUNT` | Add `AMOUNT` to the balance |
| `withdraw NAME AMOUNT` | Subtract `AMOUNT` from the balance |
| `transfer FROM TO AMOUNT` | Move `AMOUNT` from `FROM` to `TO` |
| `close NAME` | Close the account |
| `freeze NAME` | Freeze the account |
| `unfreeze NAME` | Unfreeze the account |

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
5. Account frozen, naming the account: `withdraw` or `close` of a frozen account, `transfer` from a frozen account,
   and `freeze` of an account that is already frozen. Not frozen, naming the account: `unfreeze` of an account that is
   not frozen.
6. A `withdraw` or `transfer` that would take the balance of the paying account below minus its limit is insufficient
   funds (naming the paying account). `close` of an account whose balance is not 0 is non-zero balance.

## Result

The balances of the accounts that are open at the end (closed accounts are left out), the rejections in line order,
and the names of the accounts that are frozen at the end, sorted.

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
    AccountFrozen(Str),
    NotFrozen(Str),
}

pub struct Rejection {
    line: Int,
    reason: Reason,
}

pub struct Ledger {
    balances: Map[Str, Int],
    rejections: List[Rejection],
    frozen: List[Str],
}

pub fn run_ledger(text: Str) -> Ledger
```

## Interface (Python)

File `solution.py`:

```python
def run_ledger(text: str) -> tuple[dict[str, int], list[tuple[int, str, str | None]], list[str]]: ...
```

It returns `(balances, rejections, frozen)`. Each rejection is `(line, reason, account)` where `reason` is one of
`"bad_command"`, `"unknown_account"`, `"account_exists"`, `"account_closed"`, `"insufficient_funds"`,
`"non_zero_balance"`, `"same_account"`, `"account_frozen"`, `"not_frozen"`, and `account` is the account the reason
names, or `None` for `"bad_command"` and `"same_account"`.
