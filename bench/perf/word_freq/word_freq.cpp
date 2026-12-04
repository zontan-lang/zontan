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

constexpr std::string_view LETTERS = "abcdefghijklmnopqrstuvwxyz";

std::string word_for(uint64_t k) {
    std::string word;
    do {
        word.push_back(LETTERS[k % 26]);
        k /= 26;
    } while (k != 0);
    return word;
}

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

}

int main() {
    std::ios::sync_with_stdio(false);
    std::string line;
    std::getline(std::cin, line);
    const size_t n = std::stoull(line);
    uint64_t seed = 42;
    std::vector<std::string> words;
    words.reserve(n);
    for (size_t i = 0; i < n; ++i) {
        seed = (seed * 1103515245 + 12345) % 2147483648;
        words.push_back(word_for(seed % 20000));
    }
    const std::string text = join(words, ' ');
    std::unordered_map<std::string_view, uint64_t> counts;
    for_each_piece(text, ' ', [&](std::string_view word) { ++counts[word]; });
    std::printf("%zu\n", counts.size());
    std::vector<std::pair<std::string_view, uint64_t>> ranked(counts.begin(), counts.end());
    std::stable_sort(ranked.begin(), ranked.end(), [](const auto& a, const auto& b) {
        if (a.second != b.second) {
            return a.second > b.second;
        }
        return a.first < b.first;
    });
    const size_t shown = std::min<size_t>(5, ranked.size());
    for (size_t i = 0; i < shown; ++i) {
        std::printf("%.*s %" PRIu64 "\n", static_cast<int>(ranked[i].first.size()), ranked[i].first.data(), ranked[i].second);
    }
}
