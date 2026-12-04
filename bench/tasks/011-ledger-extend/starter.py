import re

NAME = re.compile(r"[a-z0-9_]+")
NUMBER = re.compile(r"[0-9]+")
ARITY = {"open": 2, "deposit": 2, "withdraw": 2, "transfer": 3, "close": 1}


class Rejected(Exception):
    def __init__(self, reason, account=None):
        super().__init__(reason, account)
        self.reason = reason
        self.account = account


def parse_command(words):
    if not words or ARITY.get(words[0]) != len(words) - 1:
        raise Rejected("bad_command")
    verb, args = words[0], words[1:]
    names = args[:-1] if verb in ("open", "deposit", "withdraw", "transfer") else args
    if not all(NAME.fullmatch(name) for name in names):
        raise Rejected("bad_command")
    if verb == "close":
        return verb, names, 0
    if not NUMBER.fullmatch(args[-1]) or (verb != "open" and int(args[-1]) == 0):
        raise Rejected("bad_command")
    return verb, names, int(args[-1])


def usable(accounts, name):
    if name not in accounts:
        raise Rejected("unknown_account", name)
    if accounts[name]["closed"]:
        raise Rejected("account_closed", name)
    return accounts[name]


def pay(account, name, amount):
    if account["balance"] - amount < -account["limit"]:
        raise Rejected("insufficient_funds", name)
    account["balance"] -= amount


def execute(accounts, verb, names, number):
    if verb == "open":
        if names[0] in accounts:
            raise Rejected("account_exists", names[0])
        accounts[names[0]] = {"balance": 0, "limit": number, "closed": False}
        return
    parties = [usable(accounts, name) for name in names]
    if verb == "deposit":
        parties[0]["balance"] += number
    elif verb == "withdraw":
        pay(parties[0], names[0], number)
    elif verb == "transfer":
        if names[0] == names[1]:
            raise Rejected("same_account")
        pay(parties[0], names[0], number)
        parties[1]["balance"] += number
    elif parties[0]["balance"] != 0:
        raise Rejected("non_zero_balance", names[0])
    else:
        parties[0]["closed"] = True


def run_ledger(text: str):
    accounts = {}
    rejections = []
    for line_number, raw in enumerate(text.split("\n"), start=1):
        line = raw.strip()
        if line == "" or line.startswith("#"):
            continue
        try:
            execute(accounts, *parse_command([word for word in line.split(" ") if word]))
        except Rejected as rejection:
            rejections.append((line_number, rejection.reason, rejection.account))
    balances = {name: account["balance"] for name, account in accounts.items() if not account["closed"]}
    return balances, rejections
