#include <getopt.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int is_integer(const char *text) {
    if (*text == '+' || *text == '-') text++;
    if (*text == '\0') return 0;
    for (; *text; text++) if (*text < '0' || *text > '9') return 0;
    return 1;
}

static void print_list(const char *label, char **items, int count) {
    printf(" %s=", label);
    for (int i = 0; i < count; i++) printf("[%s]", items[i]);
}

static void run_one(char *line) {
    char *argv[64];
    int argc = 0;
    argv[argc++] = "prog";
    char *field = line;
    while ((field = strchr(field, '\t')) != NULL && argc < 63) {
        *field++ = '\0';
        argv[argc++] = field;
    }
    argv[argc] = NULL;
    const char *ext = ".txt";
    long top = 3;
    int verbose = 0, quiet = 0, skips = 0;
    char *skip[64];
    static struct option longs[] = {
        {"ext", required_argument, 0, 'e'}, {"top", required_argument, 0, 'n'},
        {"verbose", no_argument, 0, 'v'}, {"quiet", no_argument, 0, 'q'},
        {"skip", required_argument, 0, 's'}, {"help", no_argument, 0, 'h'}, {0, 0, 0, 0}};
    optind = 0;
    opterr = 0;
    int c;
    while ((c = getopt_long(argc, argv, "e:n:vqs:h", longs, NULL)) != -1) {
        if (c == '?') { puts("usage error"); return; }
        if (c == 'h') { puts("help"); return; }
        if (c == 'e') ext = optarg;
        if (c == 'n') {
            if (!is_integer(optarg)) { puts("usage error"); return; }
            top = strtol(optarg, NULL, 10);
        }
        if (c == 'v') verbose = 1;
        if (c == 'q') quiet = 1;
        if (c == 's') skip[skips++] = optarg;
    }
    int left = argc - optind;
    if (left < 2) { puts("usage error"); return; }
    printf("ext=[%s] top=%ld verbose=%d quiet=%d", ext, top, verbose, quiet);
    print_list("skip", skip, skips);
    printf(" dir=[%s] name=[%s]", argv[optind], argv[optind + 1]);
    print_list("files", argv + optind + 2, left - 2);
    putchar('\n');
}

int main(int argc, char **argv) {
    FILE *in = fopen(argv[1], "r");
    char *line = NULL;
    size_t size = 0;
    ssize_t length;
    while ((length = getline(&line, &size, in)) != -1) {
        if (length > 0 && line[length - 1] == '\n') line[length - 1] = '\0';
        run_one(line);
    }
    return 0;
}
