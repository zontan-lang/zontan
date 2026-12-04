#include <array>
#include <charconv>
#include <cinttypes>
#include <cstdint>
#include <cstdio>
#include <iostream>
#include <map>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace {

constexpr int64_t MODULUS = 1000000007;
constexpr std::string_view LETTERS = "abcdefghijklmnopqrstuvwxyz";
constexpr std::array<std::string_view, 8> CATEGORIES = {"tools", "garden", "kitchen", "toys", "books", "audio", "office", "sports"};

struct Rng {
    int64_t state;

    int64_t next(int64_t bound) {
        state = (state * 1103515245 + 12345) % 2147483648;
        return (state / 65536) % bound;
    }
};

struct Item {
    std::string name;
    std::string_view category;
    int64_t qty;
    int64_t cents;
};

struct Totals {
    int64_t rows = 0;
    int64_t qty = 0;
    int64_t cents = 0;
};

std::string join(const std::vector<std::string>& parts, std::string_view separator) {
    std::string joined;
    for (size_t i = 0; i < parts.size(); ++i) {
        if (i > 0) {
            joined += separator;
        }
        joined += parts[i];
    }
    return joined;
}

template <typename Visitor>
void for_each_piece(std::string_view text, char separator, Visitor visit) {
    size_t start = 0;
    while (true) {
        const size_t end = text.find(separator, start);
        if (end == std::string_view::npos) {
            visit(text.substr(start));
            return;
        }
        visit(text.substr(start, end - start));
        start = end + 1;
    }
}

std::vector<std::string_view> split(std::string_view text, char separator) {
    std::vector<std::string_view> pieces;
    for_each_piece(text, separator, [&](std::string_view piece) { pieces.push_back(piece); });
    return pieces;
}

std::optional<int64_t> parse_int(std::string_view text) {
    int64_t value = 0;
    const auto result = std::from_chars(text.data(), text.data() + text.size(), value);
    if (result.ec != std::errc() || result.ptr != text.data() + text.size()) {
        return std::nullopt;
    }
    return value;
}

std::string word(int64_t k) {
    std::string text;
    do {
        text.push_back(LETTERS[k % 26]);
        k /= 26;
    } while (k != 0);
    return text;
}

std::vector<Item> generate(size_t count) {
    Rng rng{5};
    std::vector<Item> items;
    items.reserve(count);
    for (size_t i = 0; i < count; ++i) {
        std::string name = word(rng.next(50000));
        const std::string_view category = CATEGORIES[rng.next(CATEGORIES.size())];
        const int64_t qty = 1 + rng.next(1000);
        const int64_t cents = 100 + rng.next(100000);
        items.push_back(Item{std::move(name), category, qty, cents});
    }
    return items;
}

std::string money(int64_t cents) {
    char buffer[32];
    const int length = std::snprintf(buffer, sizeof buffer, "%" PRId64 ".%02" PRId64, cents / 100, cents % 100);
    return std::string(buffer, length);
}

std::string debug_float(double value) {
    char buffer[64];
    const auto result = std::to_chars(buffer, buffer + sizeof buffer, value, std::chars_format::fixed);
    std::string text(buffer, result.ptr);
    if (text.find('.') == std::string::npos) {
        text += ".0";
    }
    return text;
}

std::string format_line(const Item& item) {
    const double share = static_cast<double>(item.qty) / 8.0;
    char buffer[128];
    const int length = std::snprintf(buffer, sizeof buffer, "%-6s %-8.*s%6" PRId64 "%10s%12s %s", item.name.c_str(),
        static_cast<int>(item.category.size()), item.category.data(), item.qty, money(item.cents).c_str(),
        money(item.qty * item.cents).c_str(), debug_float(share).c_str());
    return std::string(buffer, length);
}

std::string format_csv_row(const Item& item) {
    std::string row = item.name;
    row += ',';
    row += item.category;
    row += ',';
    row += std::to_string(item.qty);
    row += ',';
    row += std::to_string(item.cents);
    return row;
}

std::map<std::string_view, Totals> parse_csv(std::string_view csv) {
    std::map<std::string_view, Totals> totals;
    for_each_piece(csv, '\n', [&](std::string_view line) {
        const std::vector<std::string_view> fields = split(line, ',');
        if (fields.size() != 4) {
            throw std::runtime_error("bad line: " + std::string(line));
        }
        const std::optional<int64_t> qty = parse_int(fields[2]);
        if (!qty) {
            throw std::runtime_error("bad qty: " + std::string(line));
        }
        const std::optional<int64_t> cents = parse_int(fields[3]);
        if (!cents) {
            throw std::runtime_error("bad cents: " + std::string(line));
        }
        Totals& t = totals[fields[1]];
        t.rows += 1;
        t.qty += *qty;
        t.cents += *qty * *cents;
    });
    return totals;
}

}

int main() {
    std::ios::sync_with_stdio(false);
    std::string input_line;
    std::getline(std::cin, input_line);
    const size_t n = std::stoull(input_line);
    const std::vector<Item> items = generate(n);
    std::vector<std::string> lines;
    lines.reserve(items.size());
    for (const Item& item : items) {
        lines.push_back(format_line(item));
    }
    const std::string text = join(lines, "\n");
    int64_t checksum = 0;
    for (const std::string& line : lines) {
        checksum = (checksum * 31 + static_cast<int64_t>(line.size())) % MODULUS;
    }
    std::vector<std::string> csv_rows;
    csv_rows.reserve(items.size());
    for (const Item& item : items) {
        csv_rows.push_back(format_csv_row(item));
    }
    const std::string csv = join(csv_rows, "\n");
    std::map<std::string_view, Totals> totals;
    try {
        totals = parse_csv(csv);
    } catch (const std::runtime_error& error) {
        std::fprintf(stderr, "Error: %s\n", error.what());
        return 1;
    }
    std::vector<std::string> summary;
    summary.reserve(totals.size());
    for (const auto& [category, t] : totals) {
        std::string entry(category);
        entry += ':';
        entry += std::to_string(t.rows);
        entry += ':';
        entry += std::to_string(t.qty);
        entry += ':';
        entry += money(t.cents);
        summary.push_back(std::move(entry));
    }
    std::printf("%zu %" PRId64 " %s\n", text.size(), checksum, lines[0].c_str());
    std::printf("%s\n", join(summary, " ").c_str());
}
