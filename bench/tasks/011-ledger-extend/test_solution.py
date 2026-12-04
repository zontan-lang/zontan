from solution import run_ledger


def test_moves_money_between_accounts():
    script = "open alice 0\nopen bob 50\ndeposit alice 100\nwithdraw alice 30\ntransfer alice bob 20\nwithdraw bob 60"
    assert run_ledger(script) == ({"alice": 50, "bob": -40}, [], [])


def test_empty_script():
    assert run_ledger("") == ({}, [], [])


def test_overdraft_limit():
    result = run_ledger("open a 10\nwithdraw a 10\nwithdraw a 1\ndeposit a 5\nwithdraw a 5")
    assert result == ({"a": -10}, [(3, "insufficient_funds", "a")], [])


def test_bad_commands():
    script = "open a 0\nopen b\nopen B 0\ndeposit a 0\ndeposit a 1.5\nfly a 1\ndeposit a 5 6\nwithdraw a +5\nclose\ndeposit zz 5"
    balances, rejections, frozen = run_ledger(script)
    assert balances == {"a": 0}
    expected = [(line, "bad_command", None) for line in range(2, 10)] + [(10, "unknown_account", "zz")]
    assert [tuple(rejection) for rejection in rejections] == expected


def test_comments_blank_lines_and_spacing():
    assert run_ledger("# setup\n\n   open  x   5  \ndeposit x 7")[0] == {"x": 7}
    assert run_ledger("# c\nopen a 0\n\nwithdraw a 1")[1] == [(4, "insufficient_funds", "a")]


def test_names_cannot_be_reopened():
    balances, rejections, frozen = run_ledger("open a 0\nopen a 5\nclose a\nopen a 0\ndeposit a 1")
    assert balances == {}
    assert rejections == [(2, "account_exists", "a"), (4, "account_exists", "a"), (5, "account_closed", "a")]


def test_transfer_checks_run_in_order():
    script = (
        "open a 0\nopen b 0\nopen c 0\nclose c\ntransfer x c 5\ntransfer c x 5\ntransfer a c 5\n"
        "transfer a a 5\ntransfer a b 5\ntransfer b a 0\ntransfer q q 1"
    )
    balances, rejections, frozen = run_ledger(script)
    assert balances == {"a": 0, "b": 0}
    assert rejections == [
        (5, "unknown_account", "x"),
        (6, "account_closed", "c"),
        (7, "account_closed", "c"),
        (8, "same_account", None),
        (9, "insufficient_funds", "a"),
        (10, "bad_command", None),
        (11, "unknown_account", "q"),
    ]


def test_close_needs_a_zero_balance():
    balances, rejections, frozen = run_ledger("open a 0\ndeposit a 5\nclose a\nwithdraw a 5\nclose a\ndeposit a 1")
    assert balances == {}
    assert rejections == [(3, "non_zero_balance", "a"), (6, "account_closed", "a")]


def test_a_failed_command_changes_nothing():
    result = run_ledger("open a 0\nopen b 0\ndeposit a 3\ntransfer a b 4\ntransfer a b 3")
    assert result == ({"a": 0, "b": 3}, [(4, "insufficient_funds", "a")], [])


def test_a_frozen_account_cannot_pay_or_close():
    script = "open a 5\nopen b 10\ndeposit a 10\nfreeze a\nwithdraw a 1\ntransfer a b 1\ndeposit a 2\ntransfer b a 3\nclose a"
    assert run_ledger(script) == (
        {"a": 15, "b": -3},
        [(5, "account_frozen", "a"), (6, "account_frozen", "a"), (9, "account_frozen", "a")],
        ["a"],
    )


def test_unfreeze_restores_the_account():
    script = "open a 0\nfreeze a\nunfreeze a\nunfreeze a\nfreeze a\nfreeze a\nunfreeze a\ndeposit a 4\nwithdraw a 4\nclose a"
    assert run_ledger(script) == ({}, [(4, "not_frozen", "a"), (6, "account_frozen", "a")], [])


def test_frozen_checks_run_in_order():
    script = (
        "open a 0\nopen b 0\nfreeze a\nfreeze b\ntransfer a a 5\ntransfer a b 5\ntransfer b a 5\nwithdraw a 1 2\n"
        "freeze\nfreeze A\nfreeze x\nunfreeze y\nclose b\nopen c 0\nclose c\nfreeze c\nunfreeze c\nwithdraw a 999"
    )
    balances, rejections, frozen = run_ledger(script)
    assert balances == {"a": 0, "b": 0}
    assert rejections == [
        (5, "same_account", None),
        (6, "account_frozen", "a"),
        (7, "account_frozen", "b"),
        (8, "bad_command", None),
        (9, "bad_command", None),
        (10, "bad_command", None),
        (11, "unknown_account", "x"),
        (12, "unknown_account", "y"),
        (13, "account_frozen", "b"),
        (16, "account_closed", "c"),
        (17, "account_closed", "c"),
        (18, "account_frozen", "a"),
    ]
    assert frozen == ["a", "b"]


def test_frozen_accounts_are_sorted():
    balances, rejections, frozen = run_ledger("open zed 0\nopen amy 0\nopen mid 0\nfreeze zed\nfreeze amy")
    assert frozen == ["amy", "zed"]
    assert rejections == []
