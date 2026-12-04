#include <algorithm>
#include <charconv>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <iostream>
#include <map>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <variant>
#include <vector>

constexpr int64_t MODULUS = 1000000007;
constexpr std::string_view LETTERS = "abcdefghijklmnopqrstuvwxyz";

struct Json;
using JsonArray = std::vector<Json>;
using JsonObject = std::map<std::string, Json, std::less<>>;

struct Json {
    std::variant<std::nullptr_t, bool, int64_t, std::string, JsonArray, JsonObject> value;
};

template <class... Ts>
struct Overloaded : Ts... {
    using Ts::operator()...;
};
template <class... Ts>
Overloaded(Ts...) -> Overloaded<Ts...>;

struct Rng {
    int64_t state;

    int64_t next(int64_t bound) {
        state = (state * 1103515245 + 12345) % 2147483648;
        return (state / 65536) % bound;
    }
};

std::string word(int64_t k) {
    std::string text;
    while (true) {
        text.push_back(LETTERS[k % 26]);
        k /= 26;
        if (k == 0) {
            return text;
        }
    }
}

Json genValue(int64_t depth, Rng& rng) {
    int64_t kind = rng.next(depth == 0 ? 4 : 6);
    switch (kind) {
    case 0:
        return Json{rng.next(200000) - 100000};
    case 1:
        return Json{word(rng.next(5000))};
    case 2:
        return Json{rng.next(2) == 0};
    case 3:
        return Json{nullptr};
    }
    int64_t count = rng.next(4);
    if (kind == 4) {
        JsonArray items;
        items.reserve(count);
        for (int64_t i = 0; i < count; i++) {
            items.push_back(genValue(depth - 1, rng));
        }
        return Json{std::move(items)};
    }
    JsonObject fields;
    for (int64_t i = 0; i < count; i++) {
        std::string key = word(rng.next(40));
        fields.insert_or_assign(std::move(key), genValue(depth - 1, rng));
    }
    return Json{std::move(fields)};
}

Json genRecord(int64_t id, Rng& rng) {
    JsonObject fields;
    fields.insert_or_assign("id", Json{id});
    fields.insert_or_assign("name", Json{word(rng.next(100000))});
    int64_t tagCount = rng.next(4);
    JsonArray tags;
    tags.reserve(tagCount);
    for (int64_t i = 0; i < tagCount; i++) {
        tags.push_back(Json{word(rng.next(30))});
    }
    fields.insert_or_assign("tags", Json{std::move(tags)});
    fields.insert_or_assign("score", Json{rng.next(1000) - 400});
    fields.insert_or_assign("active", Json{rng.next(3) != 0});
    fields.insert_or_assign("meta", genValue(3, rng));
    return Json{std::move(fields)};
}

void render(const Json& json, std::string& out) {
    std::visit(
        Overloaded{
            [&](std::nullptr_t) { out += "null"; },
            [&](bool flag) { out += flag ? "true" : "false"; },
            [&](int64_t number) { out += std::to_string(number); },
            [&](const std::string& text) {
                out += '"';
                out += text;
                out += '"';
            },
            [&](const JsonArray& items) {
                out += '[';
                for (size_t i = 0; i < items.size(); i++) {
                    if (i > 0) {
                        out += ',';
                    }
                    render(items[i], out);
                }
                out += ']';
            },
            [&](const JsonObject& fields) {
                out += '{';
                bool first = true;
                for (const auto& [key, item] : fields) {
                    if (!first) {
                        out += ',';
                    }
                    first = false;
                    out += '"';
                    out += key;
                    out += "\":";
                    render(item, out);
                }
                out += '}';
            },
        },
        json.value);
}

bool isAsciiWhitespace(char c) {
    return c == ' ' || c == '\t' || c == '\n' || c == '\f' || c == '\r';
}

bool isAsciiDigit(char c) {
    return c >= '0' && c <= '9';
}

struct Parser {
    std::string_view text;
    size_t pos = 0;

    char peek() const {
        return pos < text.size() ? text[pos] : '\0';
    }

    void skipSpace() {
        while (pos < text.size() && isAsciiWhitespace(text[pos])) {
            pos++;
        }
    }

    void expect(char c) {
        skipSpace();
        if (peek() != c) {
            throw std::runtime_error(std::string("expected ") + c + " at " + std::to_string(pos));
        }
        pos++;
    }

    void expectWord(std::string_view word) {
        if (!text.substr(pos).starts_with(word)) {
            throw std::runtime_error("expected " + std::string(word) + " at " + std::to_string(pos));
        }
        pos += word.size();
    }

    std::string parseString() {
        expect('"');
        size_t start = pos;
        while (pos < text.size() && text[pos] != '"') {
            pos++;
        }
        std::string s(text.substr(start, pos - start));
        expect('"');
        return s;
    }

    Json parseNumber() {
        size_t start = pos;
        if (peek() == '-') {
            pos++;
        }
        while (pos < text.size() && isAsciiDigit(text[pos])) {
            pos++;
        }
        std::string_view digits = text.substr(start, pos - start);
        int64_t number = 0;
        auto [end, error] = std::from_chars(digits.data(), digits.data() + digits.size(), number);
        if (error != std::errc{} || end != digits.data() + digits.size()) {
            throw std::runtime_error("bad number " + std::string(digits));
        }
        return Json{number};
    }

    Json parseArray() {
        expect('[');
        JsonArray items;
        skipSpace();
        if (peek() == ']') {
            pos++;
            return Json{std::move(items)};
        }
        while (true) {
            items.push_back(parseValue());
            skipSpace();
            if (peek() == ']') {
                pos++;
                return Json{std::move(items)};
            }
            expect(',');
        }
    }

    Json parseObject() {
        expect('{');
        JsonObject fields;
        skipSpace();
        if (peek() == '}') {
            pos++;
            return Json{std::move(fields)};
        }
        while (true) {
            skipSpace();
            std::string key = parseString();
            expect(':');
            Json value = parseValue();
            fields.insert_or_assign(std::move(key), std::move(value));
            skipSpace();
            if (peek() == '}') {
                pos++;
                return Json{std::move(fields)};
            }
            expect(',');
        }
    }

    Json parseValue() {
        skipSpace();
        char c = peek();
        switch (c) {
        case '{':
            return parseObject();
        case '[':
            return parseArray();
        case '"':
            return Json{parseString()};
        case 't':
            expectWord("true");
            return Json{true};
        case 'f':
            expectWord("false");
            return Json{false};
        case 'n':
            expectWord("null");
            return Json{nullptr};
        }
        if (c == '-' || isAsciiDigit(c)) {
            return parseNumber();
        }
        throw std::runtime_error(std::string("unexpected ") + c + " at " + std::to_string(pos));
    }
};

struct Stats {
    int64_t nodes = 0;
    int64_t numberSum = 0;
    int64_t keyChars = 0;
};

int64_t codePointCount(std::string_view text) {
    return std::count_if(text.begin(), text.end(), [](char c) { return (static_cast<unsigned char>(c) & 0xC0) != 0x80; });
}

void tally(const Json& json, Stats& stats) {
    stats.nodes++;
    std::visit(
        Overloaded{
            [&](int64_t number) { stats.numberSum = (stats.numberSum + number + 100000) % MODULUS; },
            [&](const JsonArray& items) {
                for (const Json& item : items) {
                    tally(item, stats);
                }
            },
            [&](const JsonObject& fields) {
                for (const auto& [key, item] : fields) {
                    stats.keyChars += codePointCount(key);
                    tally(item, stats);
                }
            },
            [](const auto&) {},
        },
        json.value);
}

template <class T>
const T* findAs(const JsonObject& fields, std::string_view key) {
    auto it = fields.find(key);
    return it == fields.end() ? nullptr : std::get_if<T>(&it->second.value);
}

std::optional<std::string_view> groupKey(const JsonObject& fields) {
    const int64_t* score = findAs<int64_t>(fields, "score");
    if (!score) {
        return std::nullopt;
    }
    const bool* active = findAs<bool>(fields, "active");
    if (*score <= 0 || !active || !*active) {
        return std::nullopt;
    }
    const JsonArray* tags = findAs<JsonArray>(fields, "tags");
    if (!tags || tags->empty()) {
        return "none";
    }
    const std::string* first = std::get_if<std::string>(&tags->front().value);
    if (!first) {
        return "none";
    }
    return std::string_view(*first);
}

int run() {
    int64_t n = 0;
    std::cin >> n;
    Rng rng{11};
    JsonArray recordItems;
    recordItems.reserve(n);
    for (int64_t id = 0; id < n; id++) {
        recordItems.push_back(genRecord(id, rng));
    }
    Json records{std::move(recordItems)};
    std::string text;
    render(records, text);
    Parser parser{text};
    Json doc = parser.parseValue();
    std::string again;
    render(doc, again);
    Stats stats;
    tally(doc, stats);
    std::map<std::string_view, int64_t> groups;
    const JsonArray* items = std::get_if<JsonArray>(&doc.value);
    if (!items) {
        std::cerr << "document is not an array\n";
        return 1;
    }
    for (const Json& item : *items) {
        const JsonObject* fields = std::get_if<JsonObject>(&item.value);
        if (!fields) {
            continue;
        }
        if (std::optional<std::string_view> key = groupKey(*fields)) {
            groups[*key] += 1;
        }
    }
    std::string_view bestTag;
    int64_t bestCount = 0;
    for (const auto& [tag, count] : groups) {
        if (count > bestCount) {
            bestTag = tag;
            bestCount = count;
        }
    }
    std::cout << std::boolalpha << text.size() << ' ' << (again == text) << ' ' << stats.nodes << ' ' << stats.numberSum << ' '
              << stats.keyChars << ' ' << groups.size() << ' ' << bestTag << ' ' << bestCount << '\n';
    return 0;
}

int main() {
    std::ios::sync_with_stdio(false);
    try {
        return run();
    } catch (const std::exception& error) {
        std::cerr << "Error: " << error.what() << '\n';
        return 1;
    }
}
