#include <algorithm>
#include <cinttypes>
#include <cstdint>
#include <cstdio>
#include <iostream>
#include <string>
#include <string_view>
#include <unordered_map>
#include <utility>
#include <vector>

namespace {

constexpr int64_t ACCOUNTS = 20000;

struct Rng {
    int64_t state;

    int64_t next(int64_t bound) {
        state = (state * 1103515245 + 12345) % 2147483648;
        return (state / 65536) % bound;
    }
};

struct Txn {
    std::string from;
    std::string to;
    int64_t kind;
    int64_t amount;
};

struct Account {
    int64_t balance = 0;
    int64_t deposits = 0;
    int64_t withdrawals = 0;
    int64_t transfers = 0;
};

struct Row {
    std::string_view name;
    int64_t balance;
    int64_t activity;
};

using Accounts = std::unordered_map<std::string, Account>;

std::string join(const std::vector<std::string>& parts, char separator) {
    std::string joined;
    for (size_t i = 0; i < parts.size(); ++i) {
        if (i > 0) {
            joined.push_back(separator);
        }
        joined += parts[i];
    }
    return joined;
}

std::vector<Txn> generate(size_t count) {
    Rng rng{3};
    std::vector<Txn> txns;
    txns.reserve(count);
    for (size_t i = 0; i < count; ++i) {
        const int64_t kind = rng.next(3);
        std::string from = "acct-" + std::to_string(rng.next(ACCOUNTS));
        std::string to = "acct-" + std::to_string(rng.next(ACCOUNTS));
        const int64_t amount = 1 + rng.next(500);
        txns.push_back(Txn{std::move(from), std::move(to), kind, amount});
    }
    return txns;
}

void apply(Accounts& accounts, int64_t& rejected, const Txn& t) {
    if (t.kind == 0) {
        Account& deposit_account = accounts[t.from];
        deposit_account.balance += t.amount;
        ++deposit_account.deposits;
        return;
    }
    const auto found = accounts.find(t.from);
    if (found == accounts.end() || found->second.balance < t.amount) {
        ++rejected;
        return;
    }
    Account& source = found->second;
    source.balance -= t.amount;
    if (t.kind == 1) {
        ++source.withdrawals;
        return;
    }
    ++source.transfers;
    accounts[t.to].balance += t.amount;
}

}

int main() {
    std::ios::sync_with_stdio(false);
    std::string line;
    std::getline(std::cin, line);
    const size_t n = std::stoull(line);
    const std::vector<Txn> txns = generate(n);
    Accounts accounts;
    int64_t rejected = 0;
    for (const Txn& t : txns) {
        apply(accounts, rejected, t);
    }
    std::vector<Row> rows;
    rows.reserve(accounts.size());
    for (const auto& [name, account] : accounts) {
        rows.push_back(Row{name, account.balance, account.deposits + account.withdrawals + account.transfers});
    }
    std::vector<const Row*> active;
    for (const Row& r : rows) {
        if (r.activity >= 40) {
            active.push_back(&r);
        }
    }
    std::stable_sort(active.begin(), active.end(), [](const Row* a, const Row* b) {
        if (a->balance != b->balance) {
            return a->balance > b->balance;
        }
        return a->name < b->name;
    });
    int64_t total = 0;
    int64_t busiest = 0;
    for (const Row& r : rows) {
        total += r.balance;
        busiest = std::max(busiest, r.activity);
    }
    int64_t requested = 0;
    for (const Txn& t : txns) {
        if (t.kind == 1) {
            requested += t.amount;
        }
    }
    std::vector<std::string> top;
    const size_t shown = std::min<size_t>(3, active.size());
    for (size_t i = 0; i < shown; ++i) {
        std::string entry(active[i]->name);
        entry += '=';
        entry += std::to_string(active[i]->balance);
        top.push_back(std::move(entry));
    }
    std::printf("%zu %" PRId64 " %" PRId64 " %" PRId64 " %zu %" PRId64 " %s\n", accounts.size(), rejected, total, requested, active.size(), busiest, join(top, ',').c_str());
}
