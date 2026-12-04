#include <cstddef>
#include <cstdio>
#include <iostream>
#include <string>
#include <string_view>
#include <unordered_map>
#include <vector>

namespace {

constexpr size_t MODULUS = 1000000007;

size_t round_checksum(size_t n, size_t round) {
    std::vector<std::string> names;
    names.reserve(n);
    for (size_t i = 0; i < n; ++i) {
        names.push_back("customer-" + std::to_string(i) + "-" + std::to_string(round) + "-account");
    }
    std::unordered_map<std::string_view, size_t> index;
    for (size_t i = 0; i < names.size(); ++i) {
        index[names[i]] = i;
    }
    size_t checksum = index.size();
    for (const std::string& name : names) {
        checksum = (checksum + name.size() + index.at(name)) % MODULUS;
    }
    return checksum;
}

std::string piece_of(size_t i, size_t round, size_t piece) {
    const std::string label = std::to_string(i) + "-" + std::to_string(round);
    if (piece <= label.size()) {
        return label;
    }
    std::string text(piece, 'x');
    text.replace(piece - label.size(), label.size(), label);
    return text;
}

size_t read_number() {
    std::string line;
    if (!std::getline(std::cin, line) || line.empty()) {
        return 0;
    }
    return std::stoull(line);
}

}

int main() {
    std::ios::sync_with_stdio(false);
    const size_t n = read_number();
    const size_t rounds = read_number();
    const size_t piece = read_number();
    const size_t keep_one_in = read_number();
    size_t checksum = 0;
    std::vector<std::string> kept;
    for (size_t round = 0; round < rounds; ++round) {
        if (piece == 0) {
            checksum = (checksum + round_checksum(n, round)) % MODULUS;
            continue;
        }
        std::vector<std::string> pieces;
        pieces.reserve(n);
        for (size_t i = 0; i < n; ++i) {
            pieces.push_back(piece_of(i, round, piece));
        }
        for (size_t i = 0; i < n; ++i) {
            const std::string& text = pieces[i];
            checksum = (checksum + text.size() + static_cast<unsigned char>(text[piece - 1])) % MODULUS;
            if (keep_one_in > 0 && i % keep_one_in == 0) {
                kept.push_back(text);
            }
        }
    }
    std::fputs("ready\n", stderr);
    std::string line;
    const bool got_line = static_cast<bool>(std::getline(std::cin, line));
    std::printf("%zu %s\n", (checksum + kept.size()) % MODULUS, got_line ? "true" : "false");
}
