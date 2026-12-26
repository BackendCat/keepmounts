// The marker for each probe has a distinct name, even across aliases.
#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static const char *paths[] = {"/d", "/d/a", "/d/a/b", "/d/c", "/d/log", "/d/ab"};

static void stop(int sig) {
    (void)sig;
    _exit(0);
}

int main(int argc, char **argv) {
    if (argc == 1) {
        signal(SIGTERM, stop);
        for (;;) pause();
    }
    if (argc != 3) return 2;
    if (!strcmp(argv[1], "seed")) {
        if (mkdir("/d/blue", 0755) && errno != EEXIST) return 3;
        if (mkdir("/d/green", 0755) && errno != EEXIST) return 3;
        return 0;
    }
    for (int i = 0; i < 6; i++) {
        char file[256];
        if (mkdir(paths[i], 0755) && errno != EEXIST) return 4;
        snprintf(file, sizeof file, "%s/mark-%s-%d", paths[i], argv[2], i);
        if (!strcmp(argv[1], "write")) {
            FILE *out = fopen(file, "wx");
            if (!out || fputs(argv[2], out) < 0 || fclose(out)) return 5;
        } else {
            char line[64];
            FILE *in = fopen(file, "r");
            if (!in && errno != ENOENT) return 6;
            putchar(in && fgets(line, sizeof line, in) && !strcmp(line, argv[2]) ? '1' : '0');
            if (in) fclose(in);
        }
    }
    return 0;
}
