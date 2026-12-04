#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <unistd.h>

#include <cerrno>
#include <charconv>
#include <csignal>
#include <cstddef>
#include <cstdint>
#include <iostream>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <system_error>
#include <thread>
#include <utility>
#include <vector>

constexpr uint64_t MODULUS = 1000000007;

[[noreturn]] void fail(const char* what) {
    throw std::system_error(errno, std::generic_category(), what);
}

class Socket {
public:
    explicit Socket(int fd) : fd_(fd) {}
    Socket(Socket&& other) noexcept : fd_(std::exchange(other.fd_, -1)) {}
    ~Socket() {
        if (fd_ >= 0) {
            close(fd_);
        }
    }
    int fd() const { return fd_; }

private:
    int fd_;
};

Socket connectTo(uint16_t port) {
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) {
        fail("socket");
    }
    Socket conn(fd);
    sockaddr_in address{};
    address.sin_family = AF_INET;
    address.sin_port = htons(port);
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (connect(conn.fd(), reinterpret_cast<sockaddr*>(&address), sizeof address) < 0) {
        fail("connect");
    }
    return conn;
}

void writeAll(const Socket& conn, std::string_view data) {
    while (!data.empty()) {
        ssize_t written = write(conn.fd(), data.data(), data.size());
        if (written < 0) {
            if (errno == EINTR) {
                continue;
            }
            fail("write");
        }
        data.remove_prefix(written);
    }
}

std::string readToEnd(const Socket& conn) {
    std::string raw;
    char chunk[4096];
    while (true) {
        ssize_t n = read(conn.fd(), chunk, sizeof chunk);
        if (n < 0) {
            fail("read");
        }
        if (n == 0) {
            return raw;
        }
        raw.append(chunk, n);
    }
}

struct Reply {
    uint64_t status = 0;
    size_t length = 0;
};

Reply get(uint16_t port, size_t i) {
    Socket stream = connectTo(port);
    writeAll(stream, "GET /item/" + std::to_string(i) + " HTTP/1.1\r\nHost: 127.0.0.1:" + std::to_string(port) +
                         "\r\nConnection: close\r\n\r\n");
    std::string raw = readToEnd(stream);
    size_t split = raw.find("\r\n\r\n");
    if (split == std::string::npos) {
        throw std::runtime_error("response has no header end");
    }
    std::string_view head = std::string_view(raw).substr(0, split);
    size_t statusStart = head.find(' ') + 1;
    std::string_view statusText = head.substr(statusStart, head.find(' ', statusStart) - statusStart);
    Reply reply;
    reply.length = raw.size() - split - 4;
    auto [end, error] = std::from_chars(statusText.data(), statusText.data() + statusText.size(), reply.status);
    if (error != std::errc{} || end != statusText.data() + statusText.size()) {
        throw std::runtime_error("bad status");
    }
    return reply;
}

int main() {
    std::signal(SIGPIPE, SIG_IGN);
    std::ios::sync_with_stdio(false);
    size_t count = 0;
    unsigned port = 0;
    std::cin >> count >> port;
    std::vector<Reply> replies(count);
    std::vector<std::thread> threads;
    threads.reserve(count);
    for (size_t i = 0; i < count; i++) {
        threads.emplace_back([&replies, port, i] { replies[i] = get(port, i); });
    }
    uint64_t checksum = 0;
    for (size_t i = 0; i < count; i++) {
        threads[i].join();
        checksum = (checksum * 31 + replies[i].status + replies[i].length) % MODULUS;
    }
    std::cout << count << ' ' << checksum << '\n';
    return 0;
}
