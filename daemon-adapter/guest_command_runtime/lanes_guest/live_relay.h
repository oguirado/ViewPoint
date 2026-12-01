/* Fixed Atalaya fixture relay, compiled only into the separately pinned image. */
#include <sys/wait.h>

#define LANE_COUNT 2

struct lanes {
    pid_t worker[LANE_COUNT];
    int prepared;
    int finished;
};

static pid_t lane_phase(const char *phase, const char *first, const char *second)
{
    pid_t pid = fork();
    if (pid == 0) {
        execl("/sbin/lane-live", "lane-live", phase, first, second, (char *)NULL);
        _exit(126);
    }
    return pid;
}

static int lane_wait(pid_t pid)
{
    if (pid <= 0)
        return -1;
    int status;
    pid_t observed;
    do {
        observed = waitpid(pid, &status, 0);
    } while (observed < 0 && errno == EINTR);
    return observed == pid && WIFEXITED(status) ? WEXITSTATUS(status) : -1;
}

static void serve_lane(int fd, const char *nonce, unsigned int lane, int ready, struct lanes *state)
{
    char line[LIMIT], out[LIMIT];
    snprintf(out, sizeof out, "HELLO %s", nonce);
    if (read_line(fd, line) != 0 || strcmp(line, out) != 0)
        return;
    snprintf(out, sizeof out, "HELLO %s\n", nonce);
    if (reply(fd, out) != 0 || read_line(fd, line) != 0)
        return;

    snprintf(out, sizeof out, "RUN %s", nonce);
    const char *answer = "LANE_DENIED";
    if (strcmp(line, out) == 0 && ready && !state->finished && state->worker[lane] == 0) {
        if (state->prepared == 0)
            state->prepared = lane_wait(lane_phase("prepare", NULL, NULL)) == 0 ? 1 : -1;
        if (state->prepared == 1) {
            char number[2] = {(char)('0' + lane), 0};
            state->worker[lane] = lane_phase("run", number, NULL);
            if (state->worker[lane] > 0)
                answer = "LANE_STARTED";
        }
    }
    snprintf(out, sizeof out, "%s %s %u\n", answer, nonce, lane);
    reply(fd, out);
}

static const char *finish_lanes(struct lanes *state)
{
    if (state->finished || state->worker[0] <= 0 || state->worker[1] <= 0)
        return "FAILED";
    state->finished = 1;
    char first[32], second[32];
    snprintf(first, sizeof first, "%ld", (long)state->worker[0]);
    snprintf(second, sizeof second, "%ld", (long)state->worker[1]);
    int overlap = lane_wait(lane_phase("release", first, second));
    int first_rc = lane_wait(state->worker[0]);
    int second_rc = lane_wait(state->worker[1]);
    if (overlap != 0 || first_rc != 0 || second_rc != 0)
        return "FAILED";
    switch (lane_wait(lane_phase("finish", NULL, NULL))) {
    case 0:
        return "2 PASS";
    case 21:
        return "2 LIVE-ONLY LOOP_UNAVAILABLE";
    case 22:
        return "2 LIVE-ONLY EXT4_UNAVAILABLE";
    default:
        return "FAILED";
    }
}
