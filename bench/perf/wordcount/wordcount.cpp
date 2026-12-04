#include <algorithm>
#include <cctype>
#include <cinttypes>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <string_view>
#include <unordered_map>
#include <vector>

#include <sys/types.h>

namespace {

using Counts = std::unordered_map<std::string, int64_t>;

bool is_space(char c) {
    return std::isspace(static_cast<unsigned char>(c)) != 0;
}

template <typename Visitor>
void for_each_word(std::string_view line, Visitor visit) {
    size_t i = 0;
    while (i < line.size()) {
        if (is_space(line[i])) {
            ++i;
            continue;
        }
        const size_t start = i;
        while (i < line.size() && !is_space(line[i])) {
            ++i;
        }
        visit(line.substr(start, i - start));
    }
}

}

int main() {
    Counts counts;
    int64_t total = 0;
    char* buffer = nullptr;
    size_t capacity = 0;
    ssize_t length;
    while ((length = getline(&buffer, &capacity, stdin)) != -1) {
        for_each_word(std::string_view(buffer, static_cast<size_t>(length)), [&](std::string_view word) {
            ++counts[std::string(word)];
            ++total;
        });
    }
    std::free(buffer);
    std::printf("%" PRId64 " %zu\n", total, counts.size());
    std::vector<const Counts::value_type*> entries;
    entries.reserve(counts.size());
    for (const auto& entry : counts) {
        entries.push_back(&entry);
    }
    std::stable_sort(entries.begin(), entries.end(), [](const Counts::value_type* a, const Counts::value_type* b) {
        if (a->second != b->second) {
            return a->second > b->second;
        }
        return a->first < b->first;
    });
    const size_t shown = std::min<size_t>(5, entries.size());
    for (size_t i = 0; i < shown; ++i) {
        std::printf("%s %" PRId64 "\n", entries[i]->first.c_str(), entries[i]->second);
    }
}
