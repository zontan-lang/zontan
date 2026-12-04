#include <fstream>
#include <functional>
#include <iostream>
#include <regex>
#include <string>

static const long checksum_modulus = 2147483647;

static void each_line(const std::string &path, const std::function<void(const std::string &)> &visit) {
    std::ifstream file(path);
    if (!file) {
        std::cerr << "cannot read the corpus: " << path << "\n";
        std::exit(1);
    }
    std::string line;
    while (std::getline(file, line)) visit(line);
}

static std::string count_matches(const std::regex &re, const std::string &path) {
    long count = 0;
    each_line(path, [&](const std::string &line) {
        if (std::regex_search(line, re)) count++;
    });
    return std::to_string(count);
}

static std::string words(const std::string &path) {
    std::regex word(R"(\w+)");
    long count = 0, length = 0;
    each_line(path, [&](const std::string &line) {
        for (std::sregex_iterator it(line.begin(), line.end(), word), end; it != end; ++it) {
            count++;
            length += it->length(0);
        }
    });
    return std::to_string(count) + " " + std::to_string(length);
}

static std::string captures(const std::string &path) {
    std::regex pair(R"((\w+)=("[^"]*"|\S+))");
    long count = 0, length = 0;
    each_line(path, [&](const std::string &line) {
        for (std::sregex_iterator it(line.begin(), line.end(), pair), end; it != end; ++it) {
            count++;
            length += it->length(1) + it->length(2);
        }
    });
    return std::to_string(count) + " " + std::to_string(length);
}

static std::string replace(const std::string &path) {
    std::regex address(R"((\w+)@(\w+)\.com)");
    long checksum = 0;
    each_line(path, [&](const std::string &line) {
        checksum = (checksum * 31 + (long)std::regex_replace(line, address, "$2 at $1").size()) % checksum_modulus;
    });
    return std::to_string(checksum);
}

static std::string split(const std::string &path) {
    std::regex separator(R"(\s*[,;]\s*)");
    long pieces = 0;
    each_line(path, [&](const std::string &line) {
        long here = 1;
        for (std::sregex_iterator it(line.begin(), line.end(), separator), end; it != end; ++it) here++;
        pieces += here;
    });
    return std::to_string(pieces);
}


static std::string run(const std::string &row, const std::string &dir) {
    std::string log = dir + "/log.txt";
    if (row == "filter_prefix") return count_matches(std::regex("ERROR [a-z]+: timeout"), log);
    if (row == "filter_inner") return count_matches(std::regex(R"([a-z0-9.]+@[a-z]+\.com)"), log);
    if (row == "filter_classes") return count_matches(std::regex(R"(\b[A-Z][a-z]+ [A-Z][a-z]+\b)"), log);
    if (row == "filter_alternation") return count_matches(std::regex("(GET|POST|PUT|DELETE) /api/v[0-9]+/"), log);
    if (row == "filter_case") return count_matches(std::regex("fatal|panic", std::regex::icase), log);
    if (row == "words") return words(dir + "/prose.txt");
    if (row == "captures") return captures(log);
    if (row == "replace") return replace(log);
    if (row == "split") return split(log);
    if (row == "validate") return count_matches(std::regex(R"(^[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}$)"), dir + "/emails.txt");
    std::cerr << "unknown row `" << row << "`\n";
    std::exit(1);
}

int main(int argc, char **argv) {
    if (argc != 3) {
        std::cerr << "usage: regex ROW DIR\n";
        return 1;
    }
    std::cout << argv[1] << " " << run(argv[1], argv[2]) << "\n";
}
