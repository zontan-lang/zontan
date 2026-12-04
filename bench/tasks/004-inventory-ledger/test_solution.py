from solution import InsufficientStock, InvalidQuantity, Received, Shipped, apply_events


def raised_by(stock, events):
    try:
        apply_events(stock, events)
    except Exception as err:
        return err
    raise AssertionError("expected a LedgerError")


def test_received_adds_to_absent_sku():
    assert apply_events({}, [Received("a", 3)]) == {"a": 3}


def test_events_apply_in_order():
    assert apply_events({}, [Received("a", 5), Shipped("a", 2), Received("a", 1)]) == {"a": 4}


def test_sku_reaching_zero_is_removed():
    assert apply_events({"a": 2}, [Shipped("a", 2)]) == {}


def test_insufficient_stock_reports_details():
    err = raised_by({"b": 4}, [Shipped("a", 1), Shipped("b", 9)])
    assert isinstance(err, InsufficientStock)
    assert (err.sku, err.needed, err.available) == ("a", 1, 0)


def test_invalid_quantity_reports_index():
    err = raised_by({}, [Received("a", 1), Received("a", 0), Shipped("a", -1)])
    assert isinstance(err, InvalidQuantity)
    assert err.index == 1


def test_input_stock_is_unchanged():
    stock = {"a": 2}
    assert apply_events(stock, [Shipped("a", 2)]) == {}
    assert stock == {"a": 2}
