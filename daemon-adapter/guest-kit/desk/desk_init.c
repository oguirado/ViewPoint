/* Firecracker desk guest: PID 1 with a guest-rendered editor and a vsock
 * frame-and-input bridge. Protocol: FC_DESK_BRIDGE_PROTOCOL.md (VPD1).
 *
 * The guest renders note.txt into a packed RGB24 framebuffer in its own
 * memory. Firecracker has no display device, so the frame leaves the guest
 * only through the VPD1 bridge on vsock port 19002. Port 19001 keeps the R7
 * line protocol (HELLO, PING, UNAME, STOP) and adds DESK readiness.
 *
 * Built with -DFC_DESK_HOST_TEST the same code listens on two AF_UNIX paths
 * so the protocol can be tested on the host without a VM. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/vm_sockets.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <sys/utsname.h>
#include <time.h>
#include <unistd.h>

#include "desk_font.h"

#define CTL_PORT 19001
#define DESK_PORT 19002
#define WIDTH 640
#define HEIGHT 400
#define FRAME_BYTES (WIDTH * HEIGHT * 3)
#define SCALE 2
#define CELL_W 12
#define CELL_H 18
#define GLYPH_X 1
#define GLYPH_Y 2
#define TEXT_X 8
#define TEXT_Y 32
#define COLS 52
#define ROWS 19
#define DOC_MAX 4096
#define TEXT_MAX 2000
#define REQ_MAX 8192
#define LINE 256
#define CACHE 64
#define HDR 13
#define FRAME_HDR 88
#define ID_MAX 64

enum {
    T_HELLO = 0x01, T_FRAME = 0x02, T_INPUT = 0x03, T_CONTROL = 0x04, T_DOCUMENT = 0x05,
    T_REFUSAL = 0x8F, T_FATAL = 0x7F,
};

static unsigned char fb[FRAME_BYTES];
static unsigned char frame_msg[HDR + FRAME_HDR + FRAME_BYTES];

static struct {
    char nonce[65];
    char incarnation[33];
    char surface[48];
    char doc[DOC_MAX + 1];
    size_t len, caret;
    char saved[DOC_MAX + 1];
    size_t saved_len;
    int has_saved, focused, human;
    uint64_t generation;
    const char *save_path;
} S;

struct cached {
    char id[ID_MAX + 1];
    unsigned char action[32];
    char result[512];
};
static struct cached cache[CACHE];
static unsigned cache_next;

/* ---- SHA-256 (FIPS 180-4) ---- */
static const uint32_t K256[64] = {
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
};

#define ROR(x, n) (((x) >> (n)) | ((x) << (32 - (n))))

static void sha256_block(uint32_t h[8], const unsigned char *p)
{
    uint32_t w[64];
    for (int i = 0; i < 16; i++)
        w[i] = (uint32_t)p[4 * i] << 24 | (uint32_t)p[4 * i + 1] << 16 | (uint32_t)p[4 * i + 2] << 8 | p[4 * i + 3];
    for (int i = 16; i < 64; i++) {
        uint32_t s0 = ROR(w[i - 15], 7) ^ ROR(w[i - 15], 18) ^ (w[i - 15] >> 3);
        uint32_t s1 = ROR(w[i - 2], 17) ^ ROR(w[i - 2], 19) ^ (w[i - 2] >> 10);
        w[i] = w[i - 16] + s0 + w[i - 7] + s1;
    }
    uint32_t a = h[0], b = h[1], c = h[2], d = h[3], e = h[4], f = h[5], g = h[6], k = h[7];
    for (int i = 0; i < 64; i++) {
        uint32_t t1 = k + (ROR(e, 6) ^ ROR(e, 11) ^ ROR(e, 25)) + ((e & f) ^ (~e & g)) + K256[i] + w[i];
        uint32_t t2 = (ROR(a, 2) ^ ROR(a, 13) ^ ROR(a, 22)) + ((a & b) ^ (a & c) ^ (b & c));
        k = g; g = f; f = e; e = d + t1; d = c; c = b; b = a; a = t1 + t2;
    }
    h[0] += a; h[1] += b; h[2] += c; h[3] += d; h[4] += e; h[5] += f; h[6] += g; h[7] += k;
}

static void sha256(const unsigned char *data, size_t size, unsigned char out[32])
{
    uint32_t h[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
                     0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
    size_t full = size / 64 * 64;
    for (size_t i = 0; i < full; i += 64)
        sha256_block(h, data + i);
    unsigned char tail[128] = {0};
    size_t rest = size - full;
    memcpy(tail, data + full, rest);
    tail[rest] = 0x80;
    size_t blocks = rest + 9 <= 64 ? 1 : 2;
    uint64_t bits = (uint64_t)size * 8;
    for (int i = 0; i < 8; i++)
        tail[blocks * 64 - 1 - i] = (unsigned char)(bits >> (8 * i));
    for (size_t i = 0; i < blocks; i++)
        sha256_block(h, tail + 64 * i);
    for (int i = 0; i < 8; i++) {
        out[4 * i] = (unsigned char)(h[i] >> 24);
        out[4 * i + 1] = (unsigned char)(h[i] >> 16);
        out[4 * i + 2] = (unsigned char)(h[i] >> 8);
        out[4 * i + 3] = (unsigned char)h[i];
    }
}

/* ---- rendering ---- */
static void fill(int x, int y, int w, int h, unsigned char r, unsigned char g, unsigned char b)
{
    for (int j = y; j < y + h && j < HEIGHT; j++)
        for (int i = x; i < x + w && i < WIDTH; i++) {
            unsigned char *p = fb + 3 * ((size_t)j * WIDTH + i);
            p[0] = r; p[1] = g; p[2] = b;
        }
}

static void glyph(int x, int y, char c, unsigned char r, unsigned char g, unsigned char b)
{
    if (c < 32 || c > 126)
        c = '?';
    const unsigned char *rows = FONT[c - 32];
    for (int j = 0; j < FONT_H; j++)
        for (int i = 0; i < FONT_W; i++)
            if (rows[j] & (0x10 >> i))
                fill(x + i * SCALE, y + j * SCALE, SCALE, SCALE, r, g, b);
}

static void label(int x, int y, const char *text, unsigned char r, unsigned char g, unsigned char b)
{
    for (; *text && x + CELL_W <= WIDTH; text++, x += CELL_W)
        glyph(x + GLYPH_X, y, *text, r, g, b);
}

static void render(void)
{
    char line[96];
    fill(0, 0, WIDTH, HEIGHT, 222, 226, 232);
    fill(0, 0, WIDTH, 26, 38, 62, 96);
    int modified = !S.has_saved || S.saved_len != S.len || memcmp(S.saved, S.doc, S.len) != 0;
    snprintf(line, sizeof line, "note.txt%s - vp-fc-note", modified ? " *" : "");
    label(TEXT_X, 6, line, 250, 250, 250);
    fill(TEXT_X - 4, TEXT_Y - 4, COLS * CELL_W + 8, ROWS * CELL_H + 8, 120, 130, 145);
    fill(TEXT_X - 2, TEXT_Y - 2, COLS * CELL_W + 4, ROWS * CELL_H + 4, 255, 255, 255);

    size_t row = 0, col = 0, caret_row = 0, caret_col = 0;
    for (size_t i = 0; i <= S.len; i++) {
        if (i == S.caret) {
            caret_row = row;
            caret_col = col;
        }
        if (i == S.len)
            break;
        if (S.doc[i] == '\n' || ++col == COLS) {
            row++;
            col = 0;
        }
    }
    if (caret_col == COLS) {
        caret_row++;
        caret_col = 0;
    }
    size_t first = caret_row >= ROWS ? caret_row - ROWS + 1 : 0;
    row = col = 0;
    for (size_t i = 0; i < S.len; i++) {
        if (S.doc[i] == '\n') {
            row++;
            col = 0;
            continue;
        }
        if (row >= first && row < first + ROWS)
            glyph(TEXT_X + (int)col * CELL_W + GLYPH_X, TEXT_Y + (int)(row - first) * CELL_H + GLYPH_Y,
                  S.doc[i], 16, 18, 24);
        if (++col == COLS) {
            row++;
            col = 0;
        }
    }
    /* The caret occupies the cell's left pixel column, which glyphs never use. */
    if (S.focused)
        fill(TEXT_X + (int)caret_col * CELL_W, TEXT_Y + (int)(caret_row - first) * CELL_H, 1, CELL_H,
             200, 40, 40);

    fill(0, HEIGHT - 24, WIDTH, 24, 200, 205, 212);
    snprintf(line, sizeof line, "inc %.8s gen %llu %s %s", S.incarnation,
             (unsigned long long)S.generation, S.human ? "HUMAN" : "AGENT", S.focused ? "FOCUS" : "IDLE");
    label(TEXT_X, HEIGHT - 20, line, 30, 34, 40);
}

static void changed(void)
{
    S.generation++;
    render();
}

/* ---- transport ---- */
static int64_t millis(void)
{
    struct timespec now;
    if (clock_gettime(CLOCK_MONOTONIC, &now) != 0)
        return -1;
    return (int64_t)now.tv_sec * 1000 + now.tv_nsec / 1000000;
}

static int wait_fd(int fd, short events, int64_t deadline)
{
    int64_t now = millis();
    if (now < 0 || now >= deadline)
        return -1;
    struct pollfd p = {.fd = fd, .events = events};
    int ready = poll(&p, 1, (int)(deadline - now));
    return ready == 1 && (p.revents & events) ? 0 : -1;
}

static int read_full(int fd, unsigned char *out, size_t size, int64_t deadline)
{
    size_t got = 0;
    while (got < size) {
        if (wait_fd(fd, POLLIN, deadline) != 0)
            return -1;
        ssize_t n = recv(fd, out + got, size - got, MSG_DONTWAIT);
        if (n <= 0) {
            if (n < 0 && (errno == EAGAIN || errno == EINTR))
                continue;
            return -1;
        }
        got += (size_t)n;
    }
    return 0;
}

static int write_full(int fd, const unsigned char *data, size_t size, int64_t deadline)
{
    size_t sent = 0;
    while (sent < size) {
        if (wait_fd(fd, POLLOUT, deadline) != 0)
            return -1;
        ssize_t n = send(fd, data + sent, size - sent, MSG_NOSIGNAL | MSG_DONTWAIT);
        if (n <= 0) {
            if (n < 0 && (errno == EAGAIN || errno == EINTR))
                continue;
            return -1;
        }
        sent += (size_t)n;
    }
    return 0;
}

static void put32(unsigned char *p, uint32_t v)
{
    p[0] = (unsigned char)(v >> 24); p[1] = (unsigned char)(v >> 16);
    p[2] = (unsigned char)(v >> 8); p[3] = (unsigned char)v;
}

static void header(unsigned char *out, int type, uint32_t seq, uint32_t size)
{
    memcpy(out, "VPD1", 4);
    out[4] = (unsigned char)type;
    put32(out + 5, seq);
    put32(out + 9, size);
}

static int send_msg(int fd, int type, uint32_t seq, const void *payload, size_t size)
{
    unsigned char head[HDR];
    header(head, type, seq, (uint32_t)size);
    int64_t deadline = millis() + 5000;
    return write_full(fd, head, HDR, deadline) == 0 && write_full(fd, payload, size, deadline) == 0 ? 0 : -1;
}

static int send_json(int fd, int type, uint32_t seq, const char *json)
{
    return send_msg(fd, type, seq, json, strlen(json));
}

static int refuse(int fd, uint32_t seq, const char *code, const char *proposal)
{
    char out[256];
    if (proposal != NULL)
        snprintf(out, sizeof out, "{\"schema\":\"vp.fc_desk_refusal/v1\",\"code\":\"%s\",\"dispatches\":0,"
                 "\"undelivered\":true,\"proposal_id\":\"%.64s\"}", code, proposal);
    else
        snprintf(out, sizeof out, "{\"schema\":\"vp.fc_desk_refusal/v1\",\"code\":\"%s\",\"dispatches\":0,"
                 "\"undelivered\":true,\"proposal_id\":null}", code);
    return send_json(fd, T_REFUSAL, seq, out);
}

static void fatal(int fd, uint32_t seq, const char *code)
{
    char out[96];
    snprintf(out, sizeof out, "{\"schema\":\"vp.fc_desk_fatal/v1\",\"code\":\"%s\"}", code);
    send_json(fd, T_FATAL, seq, out);
}

/* ---- editor actions ---- */
static int printable(const char *s, size_t size)
{
    for (size_t i = 0; i < size; i++)
        if (s[i] < 32 || s[i] > 126)
            return 0;
    return 1;
}

static int insert(const char *text, size_t size)
{
    if (S.len + size > DOC_MAX)
        return -1;
    memmove(S.doc + S.caret + size, S.doc + S.caret, S.len - S.caret);
    memcpy(S.doc + S.caret, text, size);
    S.len += size;
    S.caret += size;
    S.doc[S.len] = '\0';
    return 0;
}

static int save_document(void)
{
    int fd = open(S.save_path, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (fd < 0)
        return -1;
    int ok = write(fd, S.doc, S.len) == (ssize_t)S.len && fsync(fd) == 0;
    ok = close(fd) == 0 && ok;
    if (!ok)
        return -1;
    memcpy(S.saved, S.doc, S.len);
    S.saved_len = S.len;
    S.has_saved = 1;
    return 0;
}

enum { K_NONE, K_CHAR, K_SAVE, K_RETURN, K_BACKSPACE, K_DELETE, K_LEFT, K_RIGHT, K_HOME, K_END, K_TAB,
       K_ESCAPE, K_UP, K_DOWN };

struct key { int kind; char ch; };

/* xdotool key names, as srf-guest-agent forwards them. */
static int parse_keys(const char *spec, struct key *out)
{
    char copy[40];
    size_t size = strlen(spec);
    if (size == 0 || size > 32)
        return -1;
    memcpy(copy, spec, size + 1);
    int ctrl = 0, shift = 0, count = 0, keys = 0;
    const char *last = NULL;
    char *save = NULL;
    for (char *tok = strtok_r(copy, "+", &save); tok != NULL; tok = strtok_r(NULL, "+", &save)) {
        if (++count > 8 || strspn(tok, "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_") != strlen(tok))
            return -1;
        if (!strcmp(tok, "ctrl") || !strcmp(tok, "Control_L") || !strcmp(tok, "Control_R"))
            ctrl = 1;
        else if (!strcmp(tok, "shift") || !strcmp(tok, "Shift_L") || !strcmp(tok, "Shift_R"))
            shift = 1;
        else {
            keys++;
            last = spec + (tok - copy);
        }
    }
    if (count == 0 || keys != 1 || spec[size - 1] == '+')
        return -1;
    char name[40];
    size_t n = strcspn(last, "+");
    memcpy(name, last, n);
    name[n] = '\0';
    out->ch = 0;
    if (ctrl) {
        if (shift || strcmp(name, "s") != 0)
            return -1;
        out->kind = K_SAVE;
        return 0;
    }
    static const struct { const char *name; int kind; char ch; } named[] = {
        {"Return", K_RETURN, 0}, {"BackSpace", K_BACKSPACE, 0}, {"Delete", K_DELETE, 0},
        {"Left", K_LEFT, 0}, {"Right", K_RIGHT, 0}, {"Home", K_HOME, 0}, {"End", K_END, 0},
        {"Tab", K_TAB, 0}, {"Escape", K_ESCAPE, 0}, {"Up", K_UP, 0}, {"Down", K_DOWN, 0},
        {"space", K_CHAR, ' '}, {"period", K_CHAR, '.'}, {"comma", K_CHAR, ','}, {"minus", K_CHAR, '-'},
    };
    for (size_t i = 0; i < sizeof named / sizeof named[0]; i++)
        if (!strcmp(name, named[i].name)) {
            out->kind = named[i].kind;
            out->ch = named[i].ch;
            return 0;
        }
    if (n == 1 && ((name[0] >= 'a' && name[0] <= 'z') || (name[0] >= 'A' && name[0] <= 'Z') ||
                   (name[0] >= '0' && name[0] <= '9'))) {
        out->kind = K_CHAR;
        out->ch = shift && name[0] >= 'a' && name[0] <= 'z' ? (char)(name[0] - 32) : name[0];
        return 0;
    }
    return -1;
}

static int apply_key(const struct key *k)
{
    switch (k->kind) {
    case K_CHAR:
        return insert(&k->ch, 1);
    case K_RETURN:
        return insert("\n", 1);
    case K_TAB:
        return insert("    ", 4);
    case K_SAVE:
        return save_document();
    case K_BACKSPACE:
        if (S.caret > 0) {
            memmove(S.doc + S.caret - 1, S.doc + S.caret, S.len - S.caret);
            S.caret--;
            S.doc[--S.len] = '\0';
        }
        return 0;
    case K_DELETE:
        if (S.caret < S.len) {
            memmove(S.doc + S.caret, S.doc + S.caret + 1, S.len - S.caret - 1);
            S.doc[--S.len] = '\0';
        }
        return 0;
    case K_LEFT:
        if (S.caret > 0)
            S.caret--;
        return 0;
    case K_RIGHT:
        if (S.caret < S.len)
            S.caret++;
        return 0;
    case K_HOME:
        while (S.caret > 0 && S.doc[S.caret - 1] != '\n')
            S.caret--;
        return 0;
    case K_END:
        while (S.caret < S.len && S.doc[S.caret] != '\n')
            S.caret++;
        return 0;
    default:
        return 0;
    }
}

static int valid_id(const char *s)
{
    size_t n = strlen(s);
    return n >= 1 && n <= ID_MAX &&
           strspn(s, "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._-") == n;
}

static int handle_input(int fd, uint32_t seq, char *payload, size_t size)
{
    char *parts[4];
    if (memchr(payload, '\0', size) != NULL)
        return refuse(fd, seq, "policy_denied", NULL);
    parts[0] = payload;
    for (int i = 1; i < 4; i++) {
        char *nl = memchr(parts[i - 1], '\n', size - (size_t)(parts[i - 1] - payload));
        if (nl == NULL)
            return refuse(fd, seq, "policy_denied", NULL);
        *nl = '\0';
        parts[i] = nl + 1;
    }
    payload[size] = '\0';
    const char *id = parts[0], *inc = parts[1], *kind = parts[2], *arg = parts[3];
    size_t arg_size = strlen(arg);
    if (!valid_id(id) || strchr(arg, '\n') != NULL || arg + arg_size != payload + size)
        return refuse(fd, seq, "policy_denied", NULL);
    struct key key = {K_NONE, 0};
    int action;
    if (!strcmp(kind, "focus") && arg_size == 0)
        action = 0;
    else if (!strcmp(kind, "text") && arg_size >= 1 && arg_size <= TEXT_MAX && printable(arg, arg_size))
        action = 1;
    else if (!strcmp(kind, "keys") && parse_keys(arg, &key) == 0)
        action = 2;
    else
        return refuse(fd, seq, "policy_denied", id);
    if (strcmp(inc, S.incarnation) != 0)
        return refuse(fd, seq, "DESK_REPLACED", id);

    unsigned char digest[32];
    sha256((const unsigned char *)parts[2], size - (size_t)(parts[2] - payload), digest);
    for (unsigned i = 0; i < CACHE; i++)
        if (cache[i].id[0] && !strcmp(cache[i].id, id)) {
            if (memcmp(cache[i].action, digest, 32) != 0)
                return refuse(fd, seq, "REQUEST_ID_CONFLICT", id);
            return send_json(fd, T_INPUT | 0x80, seq, cache[i].result);
        }
    if (S.human)
        return refuse(fd, seq, "CONTROL_REVOKED", id);
    if (action == 1 && S.len + arg_size > DOC_MAX)
        return refuse(fd, seq, "DOCUMENT_FULL", id);
    if (action == 2 && (key.kind == K_CHAR || key.kind == K_RETURN || key.kind == K_TAB) && S.len + 4 > DOC_MAX)
        return refuse(fd, seq, "DOCUMENT_FULL", id);

    /* Delivery: the receiver focuses the editor before any keystroke. */
    S.focused = 1;
    int rc = action == 1 ? insert(arg, arg_size) : action == 2 ? apply_key(&key) : 0;
    changed();
    if (rc != 0)
        return refuse(fd, seq, key.kind == K_SAVE ? "DOCUMENT_SAVE_FAILED" : "DOCUMENT_FULL", id);
    struct cached *slot = &cache[cache_next++ % CACHE];
    memcpy(slot->id, id, strlen(id) + 1);
    memcpy(slot->action, digest, 32);
    snprintf(slot->result, sizeof slot->result,
             "{\"schema\":\"vp.fc_desk_input_result/v1\",\"proposal_id\":\"%.64s\",\"incarnation\":\"%.32s\","
             "\"surface_id\":\"%.47s\",\"action\":\"%.5s\",\"dispatches\":1,\"focus_verified\":%s,"
             "\"generation\":%llu}",
             id, S.incarnation, S.surface, kind, S.focused ? "true" : "false",
             (unsigned long long)S.generation);
    return send_json(fd, T_INPUT | 0x80, seq, slot->result);
}

static int handle_frame(int fd, uint32_t seq)
{
    unsigned char *p = frame_msg + HDR;
    memcpy(p, S.incarnation, 32);
    for (int i = 0; i < 8; i++)
        p[32 + i] = (unsigned char)(S.generation >> (56 - 8 * i));
    put32(p + 40, WIDTH);
    put32(p + 44, HEIGHT);
    memcpy(p + 48, "rgb24\0\0\0", 8);
    memcpy(p + 88, fb, FRAME_BYTES);
    sha256(fb, FRAME_BYTES, p + 56);
    header(frame_msg, T_FRAME | 0x80, seq, FRAME_HDR + FRAME_BYTES);
    return write_full(fd, frame_msg, sizeof frame_msg, millis() + 10000);
}

static int handle_document(int fd, uint32_t seq)
{
    static unsigned char out[1 + 32 + DOC_MAX];
    if (!S.has_saved) {
        out[0] = 0;
        return send_msg(fd, T_DOCUMENT | 0x80, seq, out, 1);
    }
    out[0] = 1;
    sha256((const unsigned char *)S.saved, S.saved_len, out + 1);
    memcpy(out + 33, S.saved, S.saved_len);
    return send_msg(fd, T_DOCUMENT | 0x80, seq, out, 33 + S.saved_len);
}

/* Return -1 to drop the bridge connection. */
static int serve_desk_message(int fd, int *greeted)
{
    unsigned char head[HDR];
    static char payload[REQ_MAX + 1];
    int64_t deadline = millis() + 3000;
    if (read_full(fd, head, HDR, deadline) != 0)
        return -1;
    uint32_t seq = (uint32_t)head[5] << 24 | (uint32_t)head[6] << 16 | (uint32_t)head[7] << 8 | head[8];
    uint32_t size = (uint32_t)head[9] << 24 | (uint32_t)head[10] << 16 | (uint32_t)head[11] << 8 | head[12];
    int type = head[4];
    if (memcmp(head, "VPD1", 4) != 0 || size > REQ_MAX || type < T_HELLO || type > T_DOCUMENT) {
        fatal(fd, seq, "MALFORMED");
        return -1;
    }
    if (read_full(fd, (unsigned char *)payload, size, deadline) != 0)
        return -1;
    payload[size] = '\0';
    if (!*greeted) {
        char expected[98];
        snprintf(expected, sizeof expected, "%s %s", S.nonce, S.incarnation);
        if (type != T_HELLO || size != 97 || memcmp(payload, expected, 97) != 0) {
            fatal(fd, seq, "HELLO_REQUIRED");
            return -1;
        }
        *greeted = 1;
        char out[384];
        snprintf(out, sizeof out,
                 "{\"schema\":\"vp.fc_desk_hello/v1\",\"incarnation\":\"%s\",\"surface_id\":\"%s\","
                 "\"width\":%d,\"height\":%d,\"format\":\"rgb24\",\"editor\":\"vp-fc-note\","
                 "\"document\":\"note.txt\",\"generation\":%llu}",
                 S.incarnation, S.surface, WIDTH, HEIGHT, (unsigned long long)S.generation);
        return send_json(fd, T_HELLO | 0x80, seq, out);
    }
    if (type == T_HELLO) {
        fatal(fd, seq, "MALFORMED");
        return -1;
    }
    if (type == T_INPUT)
        return handle_input(fd, seq, payload, size);
    if (size != (type == T_CONTROL ? 38u : 32u))
        return refuse(fd, seq, "policy_denied", NULL);
    if (memcmp(payload, S.incarnation, 32) != 0)
        return refuse(fd, seq, "DESK_REPLACED", NULL);
    if (type == T_FRAME)
        return handle_frame(fd, seq);
    if (type == T_DOCUMENT)
        return handle_document(fd, seq);
    /* CONTROL: "<incarnation>\n<agent|human>" */
    int human;
    if (!memcmp(payload + 32, "\nhuman", 6))
        human = 1;
    else if (!memcmp(payload + 32, "\nagent", 6))
        human = 0;
    else
        return refuse(fd, seq, "policy_denied", NULL);
    if (human != S.human) {
        S.human = human;
        changed();
    }
    char out[256];
    snprintf(out, sizeof out, "{\"schema\":\"vp.fc_desk_control/v1\",\"incarnation\":\"%s\","
             "\"controller\":\"%s\",\"generation\":%llu}",
             S.incarnation, human ? "human" : "agent", (unsigned long long)S.generation);
    return send_json(fd, T_CONTROL | 0x80, seq, out);
}

/* ---- R7 line protocol on the control port ---- */
static int read_line(int fd, char out[LINE])
{
    int64_t deadline = millis() + 3000;
    for (size_t i = 0; i < LINE; i++) {
        char byte;
        if (wait_fd(fd, POLLIN, deadline) != 0 || recv(fd, &byte, 1, MSG_DONTWAIT) != 1)
            return -1;
        if (byte == '\n') {
            out[i] = '\0';
            return 0;
        }
        if (byte < 32 || byte > 126)
            return -1;
        out[i] = byte;
    }
    return -1;
}

static int serve_control(int fd)
{
    char line[LINE], out[LINE];
    int greeted = 0;
    while (read_line(fd, line) == 0) {
        char *token = strchr(line, ' ');
        if (token == NULL)
            break;
        *token++ = '\0';
        if (strcmp(token, S.nonce) != 0)
            break;
        int length;
        if (!greeted) {
            if (strcmp(line, "HELLO") != 0)
                break;
            length = snprintf(out, sizeof out, "HELLO %s\n", S.nonce);
            greeted = 1;
        } else if (!strcmp(line, "PING")) {
            length = snprintf(out, sizeof out, "PONG %s\n", S.nonce);
        } else if (!strcmp(line, "UNAME")) {
            struct utsname host;
            if (uname(&host) != 0)
                break;
            length = snprintf(out, sizeof out, "UNAME %s %s %s %s\n", S.nonce, host.sysname, host.release,
                              host.machine);
        } else if (!strcmp(line, "DESK")) {
            length = snprintf(out, sizeof out, "DESK %s %s ready %dx%d rgb24 %d\n", S.nonce, S.incarnation,
                              WIDTH, HEIGHT, DESK_PORT);
        } else if (!strcmp(line, "STOP")) {
            length = snprintf(out, sizeof out, "STOPPING %s\n", S.nonce);
            return length > 0 && length < LINE &&
                   write_full(fd, (const unsigned char *)out, (size_t)length, millis() + 3000) == 0;
        } else {
            break;
        }
        if (length <= 0 || length >= LINE ||
            write_full(fd, (const unsigned char *)out, (size_t)length, millis() + 3000) != 0)
            break;
    }
    return 0;
}

static void serve(int ctl, int desk)
{
    int conn = -1, greeted = 0;
    for (;;) {
        struct pollfd p[3] = {{.fd = ctl, .events = POLLIN}, {.fd = desk, .events = POLLIN},
                              {.fd = conn, .events = POLLIN}};
        if (poll(p, conn >= 0 ? 3 : 2, -1) < 0) {
            if (errno == EINTR)
                continue;
            return;
        }
        if (p[0].revents & POLLIN) {
            int c = accept4(ctl, NULL, NULL, SOCK_CLOEXEC);
            if (c >= 0) {
                int stop = serve_control(c);
                close(c);
                if (stop)
                    return;
            }
        }
        if (p[1].revents & POLLIN) {
            int c = accept4(desk, NULL, NULL, SOCK_CLOEXEC);
            if (c >= 0) {
                /* A new bridge connection replaces the old one. */
                if (conn >= 0)
                    close(conn);
                conn = c;
                greeted = 0;
                continue;
            }
        }
        if (conn >= 0 && p[2].revents) {
            if (!(p[2].revents & POLLIN) || serve_desk_message(conn, &greeted) != 0) {
                close(conn);
                conn = -1;
            }
        }
    }
}

static void init_state(const char *save_path)
{
    snprintf(S.surface, sizeof S.surface, "fc-desk-%s", S.incarnation);
    S.save_path = save_path;
    S.generation = 1;
    render();
}

#ifdef FC_DESK_HOST_TEST
static int unix_listener(const char *path)
{
    struct sockaddr_un address = {.sun_family = AF_UNIX};
    if (strlen(path) >= sizeof address.sun_path)
        return -1;
    strcpy(address.sun_path, path);
    int fd = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (fd < 0 || bind(fd, (struct sockaddr *)&address, sizeof address) != 0 || listen(fd, 4) != 0)
        return -1;
    return fd;
}

int main(int argc, char **argv)
{
    if (argc != 6 || strlen(argv[3]) != 64 || strspn(argv[3], "0123456789abcdef") != 64 ||
        strlen(argv[4]) != 32 || strspn(argv[4], "0123456789abcdef") != 32)
        return 64;
    memcpy(S.nonce, argv[3], 65);
    memcpy(S.incarnation, argv[4], 33);
    init_state(argv[5]);
    int ctl = unix_listener(argv[1]), desk = unix_listener(argv[2]);
    if (ctl < 0 || desk < 0)
        return 71;
    puts("READY");
    fflush(stdout);
    serve(ctl, desk);
    return 0;
}
#else
__attribute__((noreturn)) static void halt_guest(void)
{
    sync();
    reboot(RB_POWER_OFF);
    for (;;)
        pause();
}

static int read_cmdline(void)
{
    FILE *file = fopen("/proc/cmdline", "r");
    if (file == NULL)
        return -1;
    char cmdline[4096];
    int complete = fgets(cmdline, sizeof cmdline, file) != NULL && strchr(cmdline, '\n') != NULL;
    fclose(file);
    if (!complete)
        return -1;
    int nonce = 0, incarnation = 0;
    char *save = NULL;
    for (char *arg = strtok_r(cmdline, " \n", &save); arg != NULL; arg = strtok_r(NULL, " \n", &save)) {
        if (!strncmp(arg, "mv_nonce=", 9)) {
            const char *v = arg + 9;
            if (nonce++ || strlen(v) != 64 || strspn(v, "0123456789abcdef") != 64)
                return -1;
            memcpy(S.nonce, v, 65);
        } else if (!strncmp(arg, "mv_incarnation=", 15)) {
            const char *v = arg + 15;
            if (incarnation++ || strlen(v) != 32 || strspn(v, "0123456789abcdef") != 32)
                return -1;
            memcpy(S.incarnation, v, 33);
        }
    }
    return nonce == 1 && incarnation == 1 ? 0 : -1;
}

static int vsock_listener(unsigned port)
{
    struct sockaddr_vm address = {.svm_family = AF_VSOCK, .svm_cid = VMADDR_CID_ANY, .svm_port = port};
    int fd = socket(AF_VSOCK, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (fd < 0 || bind(fd, (struct sockaddr *)&address, sizeof address) != 0 || listen(fd, 2) != 0)
        return -1;
    return fd;
}

int main(void)
{
    if (getpid() != 1)
        return 70;
    if (mount("proc", "/proc", "proc", MS_NOSUID | MS_NODEV | MS_NOEXEC, NULL) != 0 || read_cmdline() != 0)
        halt_guest();
    init_state("/note.txt");
    int ctl = vsock_listener(CTL_PORT), desk = vsock_listener(DESK_PORT);
    if (ctl < 0 || desk < 0)
        halt_guest();
    serve(ctl, desk);
    halt_guest();
}
#endif
