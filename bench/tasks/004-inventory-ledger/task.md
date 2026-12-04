# Inventory ledger

Apply a list of stock events, in order, to a stock map from SKU to quantity.

- `Received` adds `qty` to the SKU, which starts at 0 when absent.
- `Shipped` subtracts `qty`. It fails with insufficient stock when the SKU holds less than `qty`, reporting the SKU,
  the quantity needed and the quantity available.
- An event with `qty <= 0` fails with invalid quantity, reporting the event's 0-based index.
- Processing stops at the first failure. A SKU whose quantity reaches 0 is removed from the map.
- The input map must not be changed.

## Interface (Zontan)

Module `inventory`:

```
pub enum Event {
    Received { sku: Str, qty: Int },
    Shipped { sku: Str, qty: Int },
}

pub enum LedgerError {
    InsufficientStock { sku: Str, needed: Int, available: Int },
    InvalidQuantity { index: Int },
}

pub fn apply_events(stock: Map[Str, Int], events: List[Event]) -> Result[Map[Str, Int], LedgerError]
```

## Interface (Python)

File `solution.py`:

```python
@dataclass(frozen=True)
class Received:
    sku: str
    qty: int

@dataclass(frozen=True)
class Shipped:
    sku: str
    qty: int

class LedgerError(Exception): ...

class InsufficientStock(LedgerError):
    def __init__(self, sku: str, needed: int, available: int): ...  # same-named attributes

class InvalidQuantity(LedgerError):
    def __init__(self, index: int): ...  # attribute `index`

def apply_events(stock: dict[str, int], events: list) -> dict[str, int]: ...  # raises LedgerError
```
