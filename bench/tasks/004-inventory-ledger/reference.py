from dataclasses import dataclass


@dataclass(frozen=True)
class Received:
    sku: str
    qty: int


@dataclass(frozen=True)
class Shipped:
    sku: str
    qty: int


class LedgerError(Exception):
    pass


class InsufficientStock(LedgerError):
    def __init__(self, sku: str, needed: int, available: int):
        super().__init__(sku, needed, available)
        self.sku = sku
        self.needed = needed
        self.available = available


class InvalidQuantity(LedgerError):
    def __init__(self, index: int):
        super().__init__(index)
        self.index = index


def apply_events(stock: dict, events: list) -> dict:
    current = dict(stock)
    for index, event in enumerate(events):
        if event.qty <= 0:
            raise InvalidQuantity(index)
        have = current.get(event.sku, 0)
        if isinstance(event, Received):
            remaining = have + event.qty
        elif have < event.qty:
            raise InsufficientStock(event.sku, event.qty, have)
        else:
            remaining = have - event.qty
        if remaining == 0:
            current.pop(event.sku, None)
        else:
            current[event.sku] = remaining
    return current
