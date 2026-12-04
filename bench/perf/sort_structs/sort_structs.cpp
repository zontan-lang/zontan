#include <algorithm>
#include <cinttypes>
#include <cstdint>
#include <cstdio>
#include <iostream>
#include <string>
#include <utility>
#include <vector>

namespace {

constexpr int64_t MODULUS = 1000000007;

struct Rng {
    int64_t state;

    int64_t next(int64_t bound) {
        state = (state * 1103515245 + 12345) % 2147483648;
        return (state / 65536) % bound;
    }
};

struct Person {
    std::string name;
    int64_t age;
    int64_t score;
};

std::vector<Person> people(size_t count) {
    Rng rng{11};
    std::vector<Person> result;
    result.reserve(count);
    for (size_t i = 0; i < count; ++i) {
        std::string name = "p" + std::to_string(rng.next(5000));
        const int64_t age = 18 + rng.next(60);
        const int64_t score = rng.next(1000);
        result.push_back(Person{std::move(name), age, score});
    }
    return result;
}

int64_t checksum(const std::vector<int64_t>& xs) {
    int64_t acc = 0;
    for (size_t i = 0; i < xs.size(); ++i) {
        acc = (acc + static_cast<int64_t>(i + 1) * xs[i]) % MODULUS;
    }
    return acc;
}

}

int main() {
    std::ios::sync_with_stdio(false);
    std::string line;
    std::getline(std::cin, line);
    const size_t n = std::stoull(line);
    std::vector<Person> everyone = people(n);
    std::vector<Person> ranked = everyone;
    std::stable_sort(ranked.begin(), ranked.end(), [](const Person& a, const Person& b) {
        if (a.age != b.age) {
            return a.age < b.age;
        }
        return a.score > b.score;
    });
    std::vector<Person> by_name = std::move(everyone);
    std::stable_sort(by_name.begin(), by_name.end(), [](const Person& a, const Person& b) {
        const int order = a.name.compare(b.name);
        if (order != 0) {
            return order < 0;
        }
        return a.age < b.age;
    });
    std::vector<const Person*> adults;
    for (const Person& p : ranked) {
        if (p.age >= 30 && p.age < 65) {
            adults.push_back(&p);
        }
    }
    std::vector<int64_t> bonus;
    bonus.reserve(adults.size());
    for (const Person* p : adults) {
        bonus.push_back(p->score * 2 + p->age);
    }
    std::vector<int64_t> top;
    for (const Person& p : by_name) {
        if (p.score > 900) {
            top.push_back(static_cast<int64_t>(p.name.size()));
        }
    }
    std::vector<int64_t> scores;
    scores.reserve(ranked.size());
    for (const Person& p : ranked) {
        scores.push_back(p.score);
    }
    std::printf("%zu %" PRId64 " %" PRId64 "\n", adults.size(), checksum(bonus), checksum(scores));
    std::printf("%zu %" PRId64 " %s %s\n", top.size(), checksum(top), by_name[0].name.c_str(), by_name[n - 1].name.c_str());
}
