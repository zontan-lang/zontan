#include <cstdint>
#include <cstdio>
#include <fstream>
#include <ios>
#include <string>

int main(int argc, char** argv) {
    if (argc < 3) {
        std::fprintf(stderr, "usage: copy <input> <output>\n");
        return 1;
    }
    std::ifstream input(argv[1], std::ios::binary);
    if (!input) {
        std::fprintf(stderr, "cannot open %s\n", argv[1]);
        return 1;
    }
    std::ofstream out(argv[2], std::ios::binary);
    if (!out) {
        std::fprintf(stderr, "cannot create %s\n", argv[2]);
        return 1;
    }
    uint64_t count = 0;
    std::string line;
    while (std::getline(input, line)) {
        out.write(line.data(), static_cast<std::streamsize>(line.size()));
        out.put('\n');
        ++count;
    }
    out.flush();
    if (!out) {
        std::fprintf(stderr, "write failed\n");
        return 1;
    }
    std::printf("%llu\n", static_cast<unsigned long long>(count));
}
