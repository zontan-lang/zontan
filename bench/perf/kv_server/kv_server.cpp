#include <arpa/inet.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <sys/socket.h>
#include <unistd.h>

#include <cerrno>
#include <csignal>
#include <cstddef>
#include <cstdint>
#include <iostream>
#include <optional>
#include <string>
#include <string_view>
#include <system_error>
#include <mutex>
#include <thread>
#include <unordered_map>
#include <utility>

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

Socket listenOnLoopback(uint16_t port) {
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) {
        fail("socket");
    }
    Socket listener(fd);
    int yes = 1;
    setsockopt(listener.fd(), SOL_SOCKET, SO_REUSEADDR, &yes, sizeof yes);
    sockaddr_in address{};
    address.sin_family = AF_INET;
    address.sin_port = htons(port);
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (bind(listener.fd(), reinterpret_cast<sockaddr*>(&address), sizeof address) < 0) {
        fail("bind");
    }
    if (listen(listener.fd(), SOMAXCONN) < 0) {
        fail("listen");
    }
    return listener;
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

std::optional<std::string> readHead(const Socket& conn, std::string& buffer) {
    char chunk[65536];
    while (true) {
        size_t at = buffer.find("\r\n\r\n");
        if (at != std::string::npos) {
            std::string head = buffer.substr(0, at + 4);
            buffer.erase(0, at + 4);
            return head;
        }
        ssize_t n = read(conn.fd(), chunk, sizeof chunk);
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

std::mutex tableLock;
std::unordered_map<std::string, long> table;

long valueFor(std::string_view path) {
    std::lock_guard<std::mutex> guard(tableLock);
    if (path.rfind("/get/", 0) == 0) {
        auto found = table.find(std::string(path.substr(5)));
        return found == table.end() ? 0 : found->second;
    }
    return ++table[std::string(path)];
}

void handle(const Socket& conn) {
    if (!setNoDelay(conn)) {
        return;
    }
    std::string buffer;
    while (std::optional<std::string> head = readHead(conn, buffer)) {
        std::string_view path = requestPath(*head);
        std::string body = "{\"ok\": true, \"value\": ";
        body += std::to_string(valueFor(path));
        body += "}";
        std::string response = "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: ";
        response += std::to_string(body.size());
        response += "\r\n\r\n";
        response += body;
        if (!writeAll(conn, response)) {
            return;
        }
    }
}

int main() {
    std::signal(SIGPIPE, SIG_IGN);
    int port = 0;
    std::cin >> port;
    Socket listener = listenOnLoopback(port);
    while (true) {
        if (std::optional<Socket> conn = acceptFrom(listener)) {
            std::thread([conn = std::move(*conn)] { handle(conn); }).detach();
        }
    }
}
