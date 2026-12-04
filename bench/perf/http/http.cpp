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
#include <initializer_list>
#include <iostream>
#include <map>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <system_error>
#include <utility>

constexpr int64_t MODULUS = 1000000007;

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

Socket acceptFrom(const Socket& listener) {
    int fd = accept(listener.fd(), nullptr, nullptr);
    if (fd < 0) {
        fail("accept");
    }
    return Socket(fd);
}

void setNoDelay(const Socket& conn) {
    int yes = 1;
    if (setsockopt(conn.fd(), IPPROTO_TCP, TCP_NODELAY, &yes, sizeof yes) < 0) {
        fail("setsockopt");
    }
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

size_t readSome(const Socket& conn, char* buffer, size_t capacity) {
    ssize_t n = read(conn.fd(), buffer, capacity);
    if (n < 0) {
        fail("read");
    }
    return n;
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

std::string lowercase(std::string_view text) {
    std::string result(text);
    for (char& c : result) {
        c = asciiLower(c);
    }
    return result;
}

bool startsWithIgnoreCase(std::string_view text, std::string_view prefix) {
    return text.size() >= prefix.size() &&
           std::equal(prefix.begin(), prefix.end(), text.begin(), [](char a, char b) { return a == asciiLower(b); });
}

int64_t codePointCount(std::string_view text) {
    return std::count_if(text.begin(), text.end(), [](char c) { return (static_cast<unsigned char>(c) & 0xC0) != 0x80; });
}

template <class Integer>
std::optional<Integer> parseNumber(std::string_view text, int base = 10) {
    Integer value{};
    auto [end, error] = std::from_chars(text.data(), text.data() + text.size(), value, base);
    if (error != std::errc{} || end != text.data() + text.size()) {
        return std::nullopt;
    }
    return value;
}

std::string toHex(size_t value) {
    char digits[16];
    auto result = std::to_chars(digits, digits + sizeof digits, value, 16);
    return std::string(digits, result.ptr);
}

std::string_view between(const std::string& text, size_t from, size_t to) {
    return std::string_view(text).substr(from, to - from);
}

struct Response {
    int64_t status = 0;
    std::map<std::string, std::string, std::less<>> headers;
    std::string body;
};

void writeRequest(const Socket& conn, std::string_view method, std::string_view url, std::initializer_list<std::string_view> headers,
                  std::string_view body) {
    std::string_view rest = url.substr(std::string_view("http://").size());
    size_t slash = std::min(rest.find('/'), rest.size());
    std::string_view host = rest.substr(0, slash);
    std::string_view path = slash == rest.size() ? "/" : rest.substr(slash);
    std::string text;
    text += method;
    text += ' ';
    text += path;
    text += " HTTP/1.1\r\nHost: ";
    text += host;
    text += "\r\n";
    for (std::string_view header : headers) {
        size_t colon = header.find(':');
        text += header.substr(0, colon);
        text += ": ";
        text += trim(header.substr(colon + 1));
        text += "\r\n";
    }
    text += "Content-Length: ";
    text += std::to_string(body.size());
    text += "\r\n\r\n";
    text += body;
    writeAll(conn, text);
}

struct Line {
    size_t start;
    size_t end;
    size_t next;
};

struct Incoming {
    const Socket& conn;
    std::string buffer;

    explicit Incoming(const Socket& conn) : conn(conn) { buffer.reserve(4096); }

    bool receive() {
        char chunk[4096];
        size_t n = readSome(conn, chunk, sizeof chunk);
        buffer.append(chunk, n);
        return n > 0;
    }

    void receiveMore() {
        if (!receive()) {
            throw std::runtime_error("connection closed");
        }
    }

    Line line(size_t from) {
        size_t searchFrom = from;
        while (true) {
            size_t newline = buffer.find('\n', searchFrom);
            if (newline != std::string::npos) {
                size_t end = newline > from && buffer[newline - 1] == '\r' ? newline - 1 : newline;
                return {from, end, newline + 1};
            }
            searchFrom = buffer.size();
            receiveMore();
        }
    }

    void received(size_t end) {
        while (buffer.size() < end) {
            receiveMore();
        }
    }
};

Response readResponse(const Socket& conn) {
    Incoming incoming(conn);
    Line statusLine = incoming.line(0);
    Response response;
    response.status = parseNumber<int64_t>(between(incoming.buffer, statusLine.start + 9, statusLine.start + 12)).value();
    size_t next = statusLine.next;
    while (true) {
        Line headerLine = incoming.line(next);
        next = headerLine.next;
        if (headerLine.end == headerLine.start) {
            break;
        }
        std::string_view line = between(incoming.buffer, headerLine.start, headerLine.end);
        size_t colon = line.find(':');
        std::string key = lowercase(line.substr(0, colon));
        std::string_view value = trim(line.substr(colon + 1));
        auto [entry, inserted] = response.headers.try_emplace(std::move(key), value);
        if (!inserted) {
            entry->second += ", ";
            entry->second += value;
        }
    }
    auto encoding = response.headers.find("transfer-encoding");
    if (encoding != response.headers.end() && lowercase(encoding->second).ends_with("chunked")) {
        while (true) {
            Line sizeLine = incoming.line(next);
            std::string_view digits = between(incoming.buffer, sizeLine.start, sizeLine.end);
            size_t size = parseNumber<size_t>(trim(digits.substr(0, digits.find(';'))), 16).value();
            if (size == 0) {
                Line trailer = incoming.line(sizeLine.next);
                while (trailer.end > trailer.start) {
                    trailer = incoming.line(trailer.next);
                }
                break;
            }
            incoming.received(sizeLine.next + size);
            response.body.append(incoming.buffer, sizeLine.next, size);
            Line ending = incoming.line(sizeLine.next + size);
            next = ending.next;
        }
    } else {
        auto lengthHeader = response.headers.find("content-length");
        if (lengthHeader == response.headers.end()) {
            throw std::runtime_error("missing content-length");
        }
        size_t length = parseNumber<size_t>(lengthHeader->second).value();
        incoming.received(next + length);
        response.body = incoming.buffer.substr(next, length);
    }
    return response;
}

struct Request {
    std::string method;
    std::string path;
    std::string body;
};

std::optional<size_t> headEnd(std::string_view text) {
    size_t at = text.find("\r\n\r\n");
    if (at == std::string_view::npos) {
        return std::nullopt;
    }
    return at + 4;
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

std::string readText(const Socket& server) {
    char chunk[65536];
    size_t n = readSome(server, chunk, sizeof chunk);
    return std::string(chunk, n);
}

Request nextRequest(const Socket& server) {
    std::string text = readText(server);
    while (!headEnd(text)) {
        text += readText(server);
    }
    size_t end = headEnd(text).value();
    size_t wanted = end + contentLength(std::string_view(text).substr(0, end));
    while (text.size() < wanted) {
        text += readText(server);
    }
    std::string_view first = std::string_view(text).substr(0, text.find("\r\n"));
    size_t methodEnd = first.find(' ');
    size_t pathEnd = first.find(' ', methodEnd + 1);
    return Request{std::string(first.substr(0, methodEnd)), std::string(first.substr(methodEnd + 1, pathEnd - methodEnd - 1)),
                   text.substr(end, wanted - end)};
}

std::string reply(const Request& request, int64_t i) {
    std::string body = "{\"ok\": true, \"method\": \"";
    body += request.method;
    body += "\", \"path\": \"";
    body += request.path;
    body += "\", \"received\": ";
    body += std::to_string(request.body.size());
    body += '}';
    std::string response;
    if (i % 3 == 0) {
        size_t half = body.size() / 2;
        std::string_view first = std::string_view(body).substr(0, half);
        std::string_view second = std::string_view(body).substr(half);
        response += "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nTransfer-Encoding: chunked\r\n\r\n";
        response += toHex(first.size());
        response += "\r\n";
        response += first;
        response += "\r\n";
        response += toHex(second.size());
        response += "\r\n";
        response += second;
        response += "\r\n0\r\n\r\n";
        return response;
    }
    response += "HTTP/1.1 201 Created\r\nContent-Type: application/json\r\nContent-Length: ";
    response += std::to_string(body.size());
    response += "\r\n\r\n";
    response += body;
    return response;
}

int64_t run(int64_t n) {
    Socket listener = listenOnAnyPort();
    uint16_t port = boundPort(listener);
    std::string url = "http://127.0.0.1:" + std::to_string(port) + "/items";
    Socket client = connectTo(port);
    setNoDelay(client);
    Socket server = acceptFrom(listener);
    setNoDelay(server);
    int64_t checksum = 0;
    for (int64_t i = 0; i < n; i++) {
        std::string body = "{\"id\": " + std::to_string(i) + ", \"name\": \"item " + std::to_string(i) + "\", \"tags\": [\"a\", \"b\"]}";
        writeRequest(client, "POST", url + "/" + std::to_string(i % 100), {"Content-Type: application/json", "Accept: application/json"},
                     body);
        Request request = nextRequest(server);
        writeAll(server, reply(request, i));
        Response response = readResponse(client);
        auto contentType = response.headers.find("content-type");
        int64_t kind = contentType == response.headers.end() ? 0 : codePointCount(contentType->second);
        checksum = (checksum * 31 + response.status + static_cast<int64_t>(response.body.size()) + kind) % MODULUS;
    }
    return checksum;
}

int main() {
    std::signal(SIGPIPE, SIG_IGN);
    std::ios::sync_with_stdio(false);
    int64_t n = 0;
    std::cin >> n;
    try {
        std::cout << run(n) << '\n';
    } catch (const std::exception& error) {
        std::cerr << "Error: " << error.what() << '\n';
        return 1;
    }
    return 0;
}
