#include <algorithm>
#include <charconv>
#include <cinttypes>
#include <cstdint>
#include <cstdio>
#include <iostream>
#include <optional>
#include <string>
#include <string_view>
#include <unordered_map>
#include <vector>

namespace {

constexpr int64_t SERVICES = 50;

struct Rng {
    int64_t state;

    int64_t next(int64_t bound) {
        state = (state * 1103515245 + 12345) % 2147483648;
        return (state / 65536) % bound;
    }
};

struct Stats {
    std::vector<int64_t> millis;
    int64_t errors = 0;
};

std::vector<std::string_view> split(std::string_view text, char separator) {
    std::vector<std::string_view> pieces;
    size_t start = 0;
    while (true) {
        const size_t end = text.find(separator, start);
        if (end == std::string_view::npos) {
            pieces.push_back(text.substr(start));
            return pieces;
        }
        pieces.push_back(text.substr(start, end - start));
        start = end + 1;
    }
}

std::optional<int64_t> parse_int(std::string_view text) {
    int64_t value = 0;
    const auto result = std::from_chars(text.data(), text.data() + text.size(), value);
    if (result.ec != std::errc() || result.ptr != text.data() + text.size()) {
        return std::nullopt;
    }
    return value;
}

std::vector<std::string> generate(size_t count) {
    Rng rng{7};
    std::vector<std::string> lines;
    lines.reserve(count);
    for (size_t i = 0; i < count; ++i) {
        const std::string service = "svc-" + std::to_string(rng.next(SERVICES));
        const char* level = rng.next(10) == 0 ? "ERROR" : "INFO";
        const int64_t millis = 1 + rng.next(1000);
        lines.push_back(service + " " + level + " " + std::to_string(millis));
    }
    return lines;
}

}

int main() {
    std::ios::sync_with_stdio(false);
    std::string input_line;
    std::getline(std::cin, input_line);
    const size_t n = std::stoull(input_line);
    const std::vector<std::string> lines = generate(n);
    std::unordered_map<std::string, Stats> groups;
    for (const std::string& line : lines) {
        const std::vector<std::string_view> parts = split(line, ' ');
        const int64_t millis = parse_int(parts[2]).value_or(0);
        Stats& s = groups[std::string(parts[0])];
        if (parts[1] == "ERROR") {
            ++s.errors;
        }
        s.millis.push_back(millis);
    }
    std::vector<const std::string*> names;
    names.reserve(groups.size());
    for (const auto& entry : groups) {
        names.push_back(&entry.first);
    }
    std::stable_sort(names.begin(), names.end(), [](const std::string* a, const std::string* b) { return *a < *b; });
    int64_t checksum = 0;
    for (const std::string* name : names) {
        const Stats& s = groups.at(*name);
        std::vector<int64_t> sorted = s.millis;
        std::stable_sort(sorted.begin(), sorted.end());
        const size_t count = sorted.size();
        const int64_t p50 = sorted[count / 2];
        const int64_t p95 = sorted[std::min(count - 1, count * 95 / 100)];
        checksum += p50 * 7 + p95 * 3 + s.errors;
        if (*name == "svc-0" || *name == "svc-49") {
            std::printf("%s %zu %" PRId64 " %" PRId64 " %" PRId64 "\n", name->c_str(), count, s.errors, p50, p95);
        }
    }
    std::printf("%zu %" PRId64 "\n", groups.size(), checksum);
}
