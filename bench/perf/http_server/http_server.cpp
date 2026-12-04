#include <arpa/inet.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <sys/socket.h>
#include <unistd.h>

#include <algorithm>
#include <cerrno>
#include <charconv>
#include <csignal>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <iostream>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <system_error>
#include <thread>
#include <utility>
#include <vector>

constexpr int64_t MODULUS = 1000000007;
constexpr size_t CLIENTS = 4;
constexpr size_t WORKERS = 4;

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

sockaddr_in loopbackAddress(uint16_t port) {
    sockaddr_in address{};
    address.sin_family = AF_INET;
    address.sin_port = htons(port);
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    return address;
}

Socket newSocket() {
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) {
        fail("socket");
    }
    return Socket(fd);
}

Socket listenOnAnyPort() {
    Socket listener = newSocket();
    int yes = 1;
    setsockopt(listener.fd(), SOL_SOCKET, SO_REUSEADDR, &yes, sizeof yes);
    sockaddr_in address = loopbackAddress(0);
    if (bind(listener.fd(), reinterpret_cast<sockaddr*>(&address), sizeof address) < 0) {
        fail("bind");
    }
    if (listen(listener.fd(), SOMAXCONN) < 0) {
        fail("listen");
    }
    return listener;
}

uint16_t boundPort(const Socket& listener) {
    sockaddr_in address{};
    socklen_t length = sizeof address;
    if (getsockname(listener.fd(), reinterpret_cast<sockaddr*>(&address), &length) < 0) {
        fail("getsockname");
    }
    return ntohs(address.sin_port);
}

Socket connectTo(uint16_t port) {
    Socket conn = newSocket();
    sockaddr_in address = loopbackAddress(port);
    if (connect(conn.fd(), reinterpret_cast<sockaddr*>(&address), sizeof address) < 0) {
        fail("connect");
    }
    return conn;
}

std::optional<Socket> acceptFrom(const Socket& listener) {
    int fd = accept(listener.fd(), nullptr, nullptr);
    if (fd < 0) {
        return std::nullopt;
    }
    return Socket(fd);
}

bool setNoDelay(const Socket& conn) {
    int yes = 1;
    return setsockopt(conn.fd(), IPPROTO_TCP, TCP_NODELAY, &yes, sizeof yes) == 0;
}

bool writeAll(const Socket& conn, std::string_view data) {
    while (!data.empty()) {
        ssize_t written = write(conn.fd(), data.data(), data.size());
        if (written < 0) {
            if (errno == EINTR) {
                continue;
            }
            return false;
        }
        data.remove_prefix(written);
    }
    return true;
}

ssize_t readSome(const Socket& conn, char* buffer, size_t capacity) {
    return read(conn.fd(), buffer, capacity);
}

std::string_view trim(std::string_view text) {
    constexpr std::string_view whitespace = " \t\n\v\f\r";
    size_t first = text.find_first_not_of(whitespace);
    if (first == std::string_view::npos) {
        return {};
    }
    size_t last = text.find_last_not_of(whitespace);
    return text.substr(first, last - first + 1);
}

char asciiLower(char c) {
    return c >= 'A' && c <= 'Z' ? static_cast<char>(c - 'A' + 'a') : c;
}

bool startsWithIgnoreCase(std::string_view text, std::string_view prefix) {
    return text.size() >= prefix.size() &&
           std::equal(prefix.begin(), prefix.end(), text.begin(), [](char a, char b) { return a == asciiLower(b); });
}

int64_t codePointCount(std::string_view text) {
    return std::count_if(text.begin(), text.end(), [](char c) { return (static_cast<unsigned char>(c) & 0xC0) != 0x80; });
}

template <class Integer>
std::optional<Integer> parseNumber(std::string_view text) {
    Integer value{};
    auto [end, error] = std::from_chars(text.data(), text.data() + text.size(), value);
    if (error != std::errc{} || end != text.data() + text.size()) {
        return std::nullopt;
    }
    return value;
}

size_t contentLength(std::string_view head) {
    size_t length = 0;
    while (!head.empty()) {
        size_t lineEnd = head.find("\r\n");
        std::string_view line = head.substr(0, lineEnd);
        head = lineEnd == std::string_view::npos ? std::string_view() : head.substr(lineEnd + 2);
        if (startsWithIgnoreCase(line, "content-length:")) {
            std::string_view afterColon = line.substr(line.find(':') + 1);
            length = parseNumber<size_t>(trim(afterColon.substr(0, afterColon.find(':')))).value_or(0);
        }
    }
    return length;
}

struct Message {
    std::string head;
    std::string body;
};

std::optional<Message> readMessage(const Socket& conn, std::string& buffer) {
    char chunk[65536];
    while (true) {
        size_t at = buffer.find("\r\n\r\n");
        if (at != std::string::npos) {
            size_t end = at + 4;
            std::string head = buffer.substr(0, end);
            size_t wanted = end + contentLength(head);
            while (buffer.size() < wanted) {
                ssize_t n = readSome(conn, chunk, sizeof chunk);
                if (n <= 0) {
                    return std::nullopt;
                }
                buffer.append(chunk, n);
            }
            std::string body = buffer.substr(end, wanted - end);
            buffer.erase(0, wanted);
            return Message{std::move(head), std::move(body)};
        }
        ssize_t n = readSome(conn, chunk, sizeof chunk);
        if (n <= 0) {
            return std::nullopt;
        }
        buffer.append(chunk, n);
    }
}

std::string_view requestPath(std::string_view head) {
    std::string_view first = head.substr(0, head.find("\r\n"));
    size_t pathStart = first.find(' ') + 1;
    return first.substr(pathStart, first.find(' ', pathStart) - pathStart);
}

void handle(const Socket& conn) {
    if (!setNoDelay(conn)) {
        return;
    }
    std::string buffer;
    while (std::optional<Message> request = readMessage(conn, buffer)) {
        std::string_view path = requestPath(request->head);
        std::string body = "{\"ok\": true, \"path\": \"";
        body += path;
        body += "\", \"received\": ";
        body += std::to_string(request->body.size());
        body += '}';
        std::string response = "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: ";
        response += std::to_string(body.size());
        response += "\r\n\r\n";
        response += body;
        if (!writeAll(conn, response)) {
            return;
        }
    }
}

void serve(const Socket& listener) {
    while (true) {
        if (std::optional<Socket> conn = acceptFrom(listener)) {
            handle(*conn);
        }
    }
}

int64_t client(uint16_t port, size_t id, size_t count) {
    Socket conn = connectTo(port);
    if (!setNoDelay(conn)) {
        throw std::runtime_error("setsockopt failed");
    }
    std::string buffer;
    int64_t checksum = 0;
    for (size_t i = 0; i < count; i++) {
        std::string body = "{\"id\": " + std::to_string(i) + ", \"client\": " + std::to_string(id) + "}";
        std::string request = "POST /items/" + std::to_string(i % 100) + " HTTP/1.1\r\nHost: 127.0.0.1:" + std::to_string(port) +
                              "\r\nContent-Type: application/json\r\nContent-Length: " + std::to_string(body.size()) + "\r\n\r\n" + body;
        if (!writeAll(conn, request)) {
            throw std::runtime_error("write failed");
        }
        std::optional<Message> response = readMessage(conn, buffer);
        if (!response) {
            throw std::runtime_error("connection closed");
        }
        std::string_view head = response->head;
        size_t statusStart = head.find(' ') + 1;
        int64_t status = parseNumber<int64_t>(head.substr(statusStart, head.find(' ', statusStart) - statusStart)).value();
        int64_t kind = 0;
        while (!head.empty()) {
            size_t lineEnd = head.find("\r\n");
            std::string_view line = head.substr(0, lineEnd);
            head = lineEnd == std::string_view::npos ? std::string_view() : head.substr(lineEnd + 2);
            if (startsWithIgnoreCase(line, "content-type:")) {
                kind = codePointCount(trim(line.substr(line.find(':') + 1)));
            }
        }
        checksum = (checksum * 31 + status + static_cast<int64_t>(response->body.size()) + kind) % MODULUS;
    }
    return checksum;
}

int main() {
    std::signal(SIGPIPE, SIG_IGN);
    std::ios::sync_with_stdio(false);
    size_t n = 0;
    std::cin >> n;
    try {
        Socket listener = listenOnAnyPort();
        uint16_t port = boundPort(listener);
        for (size_t i = 0; i < WORKERS; i++) {
            std::thread(serve, std::cref(listener)).detach();
        }
        std::vector<int64_t> checksums(CLIENTS);
        std::vector<std::thread> clients;
        for (size_t id = 0; id < CLIENTS; id++) {
            clients.emplace_back([&checksums, port, id, n] { checksums[id] = client(port, id, n / CLIENTS); });
        }
        int64_t total = 0;
        for (size_t id = 0; id < CLIENTS; id++) {
            clients[id].join();
            total = (total + checksums[id]) % MODULUS;
        }
        std::cout << total << '\n';
    } catch (const std::exception& error) {
        std::cerr << "Error: " << error.what() << '\n';
        return 1;
    }
    return 0;
}
