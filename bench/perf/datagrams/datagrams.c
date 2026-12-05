#include <arpa/inet.h>
#include <netinet/in.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

static int udp_bound(struct sockaddr_in *at) {
    int fd = socket(AF_INET, SOCK_DGRAM, 0);
    struct sockaddr_in a = {.sin_family = AF_INET, .sin_port = 0};
    a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (bind(fd, (struct sockaddr *)&a, sizeof a) != 0) exit(1);
    socklen_t n = sizeof *at;
    getsockname(fd, (struct sockaddr *)at, &n);
    return fd;
}

static void pair(int *service, int *peer) {
    struct sockaddr_in s, p;
    *service = udp_bound(&s);
    *peer = udp_bound(&p);
    if (connect(*peer, (struct sockaddr *)&s, sizeof s) != 0) exit(1);
}

static void udp_rtt(long rounds) {
    int service, peer;
    pair(&service, &peer);
    char data[64] = {0}, buffer[65536];
    long ok = 0;
    for (long i = 0; i < rounds; i++) {
        send(peer, data, sizeof data, 0);
        struct sockaddr_in from;
        socklen_t n = sizeof from;
        ssize_t got = recvfrom(service, buffer, sizeof buffer, 0, (struct sockaddr *)&from, &n);
        sendto(service, buffer, got, 0, (struct sockaddr *)&from, n);
        if (recv(peer, buffer, sizeof buffer, 0) == 64) ok++;
    }
    printf("%ld\n", ok);
}

static void udp_send(long rounds) {
    int service, peer;
    pair(&service, &peer);
    char data[64] = {0};
    long ok = 0;
    for (long i = 0; i < rounds; i++) if (send(peer, data, sizeof data, 0) == 64) ok++;
    printf("%ld\n", ok);
}

static void udp_recv(long rounds) {
    int service, peer;
    pair(&service, &peer);
    char data[64] = {0}, buffer[65536];
    long bytes = 0;
    for (long i = 0; i < rounds; i++) {
        send(peer, data, sizeof data, 0);
        struct sockaddr_in from;
        socklen_t n = sizeof from;
        bytes += recvfrom(service, buffer, sizeof buffer, 0, (struct sockaddr *)&from, &n);
    }
    printf("%ld\n", bytes);
}

static void unix_rtt(long rounds) {
    char path[] = "/tmp/datagrams-c.sock";
    unlink(path);
    struct sockaddr_un a = {.sun_family = AF_UNIX};
    strcpy(a.sun_path, path);
    int listener = socket(AF_UNIX, SOCK_STREAM, 0);
    if (bind(listener, (struct sockaddr *)&a, sizeof a) != 0 || listen(listener, 16) != 0) exit(1);
    int client = socket(AF_UNIX, SOCK_STREAM, 0);
    if (connect(client, (struct sockaddr *)&a, sizeof a) != 0) exit(1);
    int server = accept(listener, NULL, NULL);
    char data[64] = {0}, buffer[65536];
    long ok = 0;
    for (long i = 0; i < rounds; i++) {
        write(client, data, sizeof data);
        ssize_t got = read(server, buffer, sizeof buffer);
        write(server, buffer, got);
        if (read(client, buffer, sizeof buffer) == 64) ok++;
    }
    unlink(path);
    printf("%ld\n", ok);
}

int main(int argc, char **argv) {
    long n = atol(argv[2]);
    if (!strcmp(argv[1], "udp_rtt")) udp_rtt(n);
    else if (!strcmp(argv[1], "udp_send")) udp_send(n);
    else if (!strcmp(argv[1], "udp_recv")) udp_recv(n);
    else unix_rtt(n);
    return 0;
}
