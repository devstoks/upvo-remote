/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "relay.h"
#include "fec.h"
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <stdio.h>
#include <poll.h>
#include <pthread.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>
#ifndef RELAY_LINGER
#define RELAY_LINGER 45     /* seconds the picture stays ready after the last viewer left */
#endif
#define VIEWERS 6
#define AGAIN 3                 /* times in a row a stream the PS5 ended is opened again */
#define BEHIND (200 * 1024)     /* a viewer this far behind skips to a whole picture: about half a second */
/* Datagrams. Over a connection (TCP) one lost piece holds back every picture after it. A viewer
 * that says X-Upvo-Picture: datagrams is given a secret in a 'U' packet, and shows it from the
 * address where it wants the picture. If nothing comes through, the connection carries it as before.
 *   to a viewer    V, block, piece, k, picture, blocks, whole, size, number, sent (ms), content
 *                  A, 0, 0, 0, sound, ... , then the last two sounds, each with its length
 *   from a viewer  U, secret, flags, lost (per thousand; 65535: only asks for pieces), late (ms), n, n of: picture, block, piece */
#define PIECE 1180
#define HEAD 22
#define KEPT 64                 /* pictures that can still be sent again: about a second */
#define NEED_WHOLE 1
#define NOTHING_CAME 4
#define ALL_PIECES 255

/* One piece of the stream, shared by every viewer's queue. */
struct packet { int users; size_t size; uint32_t id; int blocks, k, m; size_t piece, whole; uint8_t *pieces; uint8_t data[]; };
struct item { struct packet *packet; struct item *next; bool datagrams; };
struct viewer { bool used, closing, waiting_key, fresh, hevc; double since; int fd, id;
    /* Datagrams: asked for, being changed to, in use, or given up. */
    bool offered, turning, direct, refused; uint8_t secret[8]; struct sockaddr_in at; uint32_t number;
    double heard, direct_since, whole_at, quiet_until, full_since, full_at, lost, alive, hold; int unheard; size_t queued; struct item *first, *last; pthread_cond_t wake; };

static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static struct viewer viewers[VIEWERS];
static struct packet *header, *sound;       /* what a decoder needs before anything else */
static int state, reason, watching;
static struct packet *kept[KEPT];
static uint32_t pictures, sounds;
static struct packet *last_sound;
static int port_fd = -1;
/* How much the PS5 is asked for. Lower ones are for connections that can't take the first. */
static const struct { int kbps, height; } levels[] = {{10000, 1080}, {6000, 720}, {3000, 720}, {2000, 720}, {1300, 720}, {900, 720}};
#define LEVELS (int)(sizeof levels / sizeof *levels)
#define USUAL 2                 /* the level any connection is expected to take: where QUALITY_AUTO begins */
static const int begins_at[QUALITIES] = {USUAL, 1, 0, 4};
static int level = -1, lowered, quality;
/* The least is a smaller picture as well: 540 lines look cleaner than 720 with so little to draw them. */
static int height_of(int at) { return quality == QUALITY_LEAST ? 540 : levels[at].height; }
/* The better ones are HEVC, which shows more with as much, unless a viewer can't take it. */
static bool hevc_now, no_hevc;
static double pressed_since, pressed_at, calm_since, received_since; static bool pressed; static size_t received;
static bool running, want_key, stopping, risky, leaving, again, renewing, only_pair;
static double asked_at;        /* when this stream was wanted, until its first picture */
static double last_renewed = -60;
static double last_viewer, last_key, live_since, last_pad;

static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (double)t.tv_sec + (double)t.tv_nsec / 1e9; }

/* A type, the length and the content. Types: S state, H decoder header, V picture (a byte that is
 * 1 for a whole one, then the picture), I sound format, A sound. */
static struct packet *make(char type, const void *before, size_t extra, const void *data, size_t size) {
    size_t length = extra + size;
    struct packet *p = malloc(sizeof *p + 5 + length);
    if (!p) return NULL;
    *p = (struct packet){.users = 1, .size = 5 + length};
    p->data[0] = (uint8_t)type;
    for (int i = 0; i < 4; i++) p->data[1 + i] = (uint8_t)(length >> (24 - 8 * i));
    if (extra) memcpy(p->data + 5, before, extra);
    if (size) memcpy(p->data + 5 + extra, data, size);
    return p;
}
static void drop(struct packet *p) { if (p && !--p->users) { free(p->pieces); free(p); } }
static void push_as(struct viewer *v, struct packet *p, bool datagrams) {
    struct item *item = p ? malloc(sizeof *item) : NULL;
    if (!item) return;
    p->users++;
    *item = (struct item){p, NULL, datagrams};
    if (v->last) v->last->next = item; else v->first = item;
    v->last = item; v->queued += p->size;
    pthread_cond_signal(&v->wake);
}
static void push(struct viewer *v, struct packet *p) { push_as(v, p, false); }
static void clear(struct viewer *v) {
    while (v->first) { struct item *i = v->first; v->first = i->next; drop(i->packet); free(i); }
    v->last = NULL; v->queued = 0;
}
static void to_all(struct packet *p) { for (int i = 0; i < VIEWERS; i++) if (viewers[i].used && !viewers[i].closing) push(&viewers[i], p); }
static void say_state(struct viewer *only) {
    uint8_t body[2] = {(uint8_t)state, (uint8_t)reason};
    struct packet *p = make('S', NULL, 0, body, 2);
    if (only) push(only, p); else if (p) to_all(p);
    drop(p);
}
static void become(int next, int why) { state = next; reason = why; say_state(NULL); }

/* Whether this viewer can show the picture as it comes now. */
static bool fits(const struct viewer *v) { return !hevc_now || v->hevc; }

/* The kinds of NAL units at the start of a picture: a parameter set, or a whole picture. */
static void look(const uint8_t *data, size_t size, bool *set, bool *key) {
    *set = *key = false;
    size_t end = size < 512 ? size : 512;
    for (size_t i = 0; i + 3 < end; i++) {
        if (data[i] || data[i + 1] || data[i + 2] != 1) continue;
        int kind = data[i + 3] & 31;
        if (hevc_now) { int k = data[i + 3] >> 1 & 63; kind = k >= 32 && k <= 34 ? 7 : k >= 16 && k <= 21 ? 5 : k < 16 ? 1 : 0; }
        if (kind == 7) *set = true;
        if (kind == 5) { *key = true; return; }
        if (kind == 1) return;
    }
}

/* Cuts a picture into pieces, with m spare ones for each block. The content follows the 6 bytes of its own header. */
static int spare_pieces(int k, int spare) { return spare == 3 ? 1 + (k * 20 + 99) / 100 : spare == 2 ? (k * 15 + 99) / 100 : spare; }
static void cut(struct packet *p, int spare) {
    /* A whole picture brings the decoder's header: the connection's own may still be on its way. */
    size_t before = p->data[5] && header ? header->size - 5 : 0, size = before + p->size - 6, count = (size + PIECE - 1) / PIECE;
    if (!count) return;
    int blocks = (int)((count + FEC_DATA - 1) / FEC_DATA), k = (int)((count + (size_t)blocks - 1) / (size_t)blocks);
    size_t piece = (size + (size_t)(blocks * k) - 1) / (size_t)(blocks * k);
    int m = spare_pieces(k, spare);
    if (blocks > 200 || m > FEC_SPARE) return;
    p->pieces = calloc((size_t)(blocks * (k + m)), piece);
    if (!p->pieces) return;
    for (int b = 0; b < blocks; b++) {
        uint8_t *start = p->pieces + (size_t)(b * (k + m)) * piece; size_t from = (size_t)(b * k) * piece, to = from + (size_t)k * piece;
        if (to > size) to = size;
        if (from < before) memcpy(start, header->data + 5 + from, (to < before ? to : before) - from);
        if (to > before) { size_t at = from > before ? from : before; if (to > at) memcpy(start + (at - from), p->data + 6 + (at - before), to - at); }
        for (int i = 0; i < m; i++) fec_spare(start, k, piece, i, start + (size_t)(k + i) * piece);
    }
    p->whole = size; p->blocks = blocks; p->k = k; p->m = m; p->piece = piece;
}
static void put32(uint8_t *to, uint32_t n) { for (int i = 0; i < 4; i++) to[i] = (uint8_t)(n >> (24 - 8 * i)); }
/* number: the next datagram's, as this viewer counts them. The lock need not be held. */
static void send_datagram(const struct sockaddr_in *at, uint32_t number, uint8_t *buffer, size_t size) {
    uint16_t stamp = (uint16_t)(uint64_t)(now() * 1000);
    put32(buffer + 14, number); buffer[18] = (uint8_t)(stamp >> 8); buffer[19] = (uint8_t)stamp;
    sendto(port_fd, buffer, size, 0, (const struct sockaddr *)at, sizeof *at);
}
static void send_piece(const struct sockaddr_in *at, uint32_t number, const struct packet *p, int block, int piece) {
    uint8_t buffer[HEAD + PIECE] = {'V', (uint8_t)block, (uint8_t)piece, (uint8_t)p->k};
    put32(buffer + 4, p->id); buffer[8] = (uint8_t)p->blocks; buffer[9] = p->data[5];
    put32(buffer + 10, (uint32_t)p->whole);
    memcpy(buffer + HEAD, p->pieces + (size_t)(block * (p->k + p->m) + piece) * p->piece, p->piece);
    send_datagram(at, number, buffer, HEAD + p->piece);
}
/* The spare pieces each viewer gets: none while its connection is full, as they would only fill it
 * more; otherwise more where pieces get lost. */
static int spare_for(const struct viewer *v) { return v->full_since ? 0 : v->lost > 30 ? 3 : v->lost > 4 ? 2 : 1; }

/* "how much below the usual, the quality, the level": helpers before 1.0 read only the first. */
static void read_level(void) {
    char path[300]; int below = 0, chosen = 0, saved = -1, found = 0;
    if (level < 0) {
        relay_quality_path(path);
        FILE *file = fopen(path, "r");
        if (file) { found = fscanf(file, "%d %d %d", &below, &chosen, &saved); fclose(file); }
        quality = found == 3 && chosen >= 0 && chosen < QUALITIES ? chosen : QUALITY_AUTO;
        level = found == 3 ? saved : found >= 1 ? USUAL + below : USUAL;
        if (level < begins_at[quality] || level >= LEVELS) level = begins_at[quality];
    }
}
struct relay_ask relay_wanted(void) {
    pthread_mutex_lock(&lock);
    read_level();
    hevc_now = level < USUAL && !no_hevc;
    for (int i = 0; i < VIEWERS; i++) if (viewers[i].used && !viewers[i].closing && !viewers[i].hevc) hevc_now = false;
    struct relay_ask ask = {levels[level].kbps, height_of(level) * 16 / 9, height_of(level), hevc_now};
    pthread_mutex_unlock(&lock);
    if (ask.kbps != levels[USUAL].kbps) relay_log(ask.hevc ? "screen: asking for HEVC, kbps" : "screen: asking for H.264, kbps", ask.kbps);
    return ask;
}
int relay_quality(void) { pthread_mutex_lock(&lock); read_level(); int chosen = quality; pthread_mutex_unlock(&lock); return chosen; }
void relay_picture(int *kbps, int *height, bool *hevc) {
    pthread_mutex_lock(&lock); read_level();
    *kbps = levels[level].kbps; *height = height_of(level); *hevc = hevc_now;
    pthread_mutex_unlock(&lock);
}
double relay_pressure(void) { pthread_mutex_lock(&lock); double part = pressed ? .1 : 0; pthread_mutex_unlock(&lock); return part; }
static void save_level(int kept_level) {
    char path[300];
    relay_quality_path(path);
    FILE *file = fopen(path, "w");
    if (file) { fprintf(file, "%d %d %d\n", kept_level > USUAL ? kept_level - USUAL : 0, quality, kept_level); fclose(file); }
}
bool relay_choose(int chosen) {
    if (chosen < 0 || chosen >= QUALITIES) return false;
    pthread_mutex_lock(&lock);
    read_level();
    int before = level, lines = height_of(level);
    /* Chosen again, it is tried again from the top. */
    quality = chosen; level = begins_at[chosen]; lowered = 0; no_hevc = false;
    if (running && (level != before || height_of(level) != lines)) again = true;
    int now_at = level;
    pthread_mutex_unlock(&lock);
    save_level(now_at);
    relay_log("screen: the owner chose a quality, kbps", levels[now_at].kbps);
    return true;
}
/* With the lock held. When most viewers' connections are full it is the owner's that is: the PS5
 * is told to send less, and if that is not enough the stream begins again with a lower quality. */
static bool too_much(void) {
    double t = now(); int direct = 0, full = 0;
    for (int i = 0; i < VIEWERS; i++) if (viewers[i].used && !viewers[i].closing) { direct++; full += viewers[i].full_since && t - viewers[i].full_since > .6; }
    bool before = pressed;
    /* Above the usual level, one connection that can't take it is enough: nobody plays worse for it. */
    pressed = state == RELAY_LIVE && full && (level < USUAL || full * 2 >= direct);
    if (pressed) { if (t - pressed_at > 3) pressed_since = t; pressed_at = t; calm_since = t; }
    int kbps = t - received_since > 1 ? (int)((double)received * 8 / 1000 / (t - received_since)) : 0;
    static double told; if (pressed && !before && t - told > 10 && (told = t) > 0) relay_log("screen: the connection is full, kbps now", kbps);
    if (t - received_since > 5) { received_since = t; received = 0; }
    if (!(pressed && t - pressed_since > (t - live_since > 30 ? 10 : 3) && t - live_since > 3 && level >= 0 && level < LEVELS - 1 && lowered < LEVELS)) return false;
    level++; lowered++; pressed = false; pressed_at = 0;
    relay_log("screen: lower quality from now on, kbps", levels[level].kbps);
    return true;
}

void relay_live(void) {
    pthread_mutex_lock(&lock);
    if (running && state == RELAY_STARTING) { live_since = now();
        for (int i = 0; i < VIEWERS; i++) if (viewers[i].used && viewers[i].offered && !viewers[i].refused) viewers[i].hold = now() + 2.5;
        become(RELAY_LIVE, RELAY_OK); relay_log("screen: live", 0); }
    pthread_mutex_unlock(&lock);
    relay_worked();
}
bool relay_video(const uint8_t *data, size_t size) {
    bool set, key;
    look(data, size, &set, &key);
    pthread_mutex_lock(&lock);
    if (set && !key) {              /* the header alone, before the first picture */
        drop(header); header = make('H', NULL, 0, data, size);
        for (int i = 0; header && i < VIEWERS; i++) if (viewers[i].used && !viewers[i].closing && fits(&viewers[i])) push(&viewers[i], header);
        pthread_mutex_unlock(&lock);
        return false;
    }
    uint8_t flag = key;
    struct packet *p = make('V', &flag, 1, data, size);
    double t = now(); int spare = -1;
    received += size;
    size_t behind = (size_t)levels[level < 0 ? USUAL : level].kbps * 1000 / 16;
    if (behind < BEHIND) behind = BEHIND;
    for (int i = 0; i < VIEWERS; i++) if (viewers[i].used && !viewers[i].closing && (viewers[i].direct || viewers[i].turning) && spare_for(&viewers[i]) > spare) spare = spare_for(&viewers[i]);
    if (p) {
        p->id = ++pictures;
        if (spare >= 0) cut(p, spare);
        drop(kept[p->id % KEPT]); kept[p->id % KEPT] = p; p->users++;
    }
    for (int i = 0; p && i < VIEWERS; i++) {
        struct viewer *v = &viewers[i];
        if (!v->used || v->closing || !fits(v)) continue;
        if (v->queued > behind) { clear(v); v->waiting_key = true; push(v, header); if (sound) push(v, sound); if (!v->full_since) v->full_since = t; v->full_at = t; }
        else if (!v->direct && v->full_since && t - v->full_at > 3) v->full_since = 0;
        if (v->direct && t - v->heard > 2) { v->direct = false; v->waiting_key = true; clear(v); push(v, header); if (sound) push(v, sound); }
        if (t < v->quiet_until) continue;       /* what it is behind arrives first */
        if (key && v->turning) { v->turning = false; v->direct = true; v->direct_since = t; }
        if (v->turning) want_key = true;
        if (!v->direct && t < v->hold) continue;    /* its datagrams are about to begin: nothing piles up before them */
        if (key) v->whole_at = t;
        if (v->direct && t - v->alive > 5) { struct packet *k = make('K', NULL, 0, NULL, 0); push(v, k); drop(k); v->alive = t; }    /* the connection isn't idle for long */
        if (v->waiting_key && !key) { want_key = true; continue; }
        v->waiting_key = v->fresh = false;
        push_as(v, p, v->direct && p->pieces);
        if (v->direct) v->unheard++;
    }
    drop(p);
    if (key) want_key = false;
    int took = key && asked_at ? (int)((now() - asked_at) * 1000) + 1 : 0;
    if (key) asked_at = 0;
    bool ask = want_key && now() - last_key > (pressed ? 1.2 : .5);
    if (ask) last_key = now();
    pthread_mutex_unlock(&lock);
    if (took) relay_log("screen: first picture, milliseconds after it was wanted", took);
    return ask;
}
void relay_audio_info(uint32_t rate, uint8_t channels) {
    uint8_t body[5] = {(uint8_t)(rate >> 24), (uint8_t)(rate >> 16), (uint8_t)(rate >> 8), (uint8_t)rate, channels};
    pthread_mutex_lock(&lock);
    drop(sound); sound = make('I', NULL, 0, body, sizeof body);
    if (sound) to_all(sound);
    pthread_mutex_unlock(&lock);
}
void relay_audio(const uint8_t *data, size_t size) {
    pthread_mutex_lock(&lock);
    struct packet *p = make('A', NULL, 0, data, size);
    if (p && size < 2000) {
        /* Each datagram has the sound before as well, so one that is lost is not missed. */
        size_t before = last_sound && last_sound->id == sounds ? last_sound->size - 5 : 0;
        p->id = ++sounds;
        p->pieces = before + size + 4 <= PIECE ? malloc(before + size + 4) : NULL;
        if (p->pieces) {
            p->pieces[0] = (uint8_t)(size >> 8); p->pieces[1] = (uint8_t)size; memcpy(p->pieces + 2, data, size);
            p->pieces[size + 2] = (uint8_t)(before >> 8); p->pieces[size + 3] = (uint8_t)before;
            if (before) memcpy(p->pieces + size + 4, last_sound->data + 5, before);
            p->piece = before + size + 4;
        }
        drop(last_sound); last_sound = p; p->users++;
    }
    for (int i = 0; p && i < VIEWERS; i++) if (viewers[i].used && !viewers[i].closing && now() >= viewers[i].quiet_until) if (viewers[i].direct || now() >= viewers[i].hold) push_as(&viewers[i], p, viewers[i].direct && p->pieces);
    drop(p);
    pthread_mutex_unlock(&lock);
}

static uint32_t get32(const uint8_t *from) { return (uint32_t)from[0] << 24 | (uint32_t)from[1] << 16 | (uint32_t)from[2] << 8 | from[3]; }
/* What viewers say back: how it arrives, and which pieces are missing. */
static void heard(const uint8_t *data, size_t size, const struct sockaddr_in *from) {
    struct { struct packet *packet; int block, piece; uint32_t number; } again_now[48]; int count = 0;
    struct sockaddr_in at = *from;
    if (size < 15 || data[0] != 'U' || size != 15 + 6 * (size_t)data[14]) return;
    pthread_mutex_lock(&lock);
    struct viewer *v = NULL;
    for (int i = 0; i < VIEWERS; i++) if (viewers[i].used && !viewers[i].closing && viewers[i].offered && !memcmp(viewers[i].secret, data + 1, 8)) v = &viewers[i];
    if (v && !v->refused) {
        double t = now(); int flags = data[9], lost = data[10] << 8 | data[11], late = data[12] << 8 | data[13];
        v->heard = t; v->at = at;
        if (!v->direct && !v->turning) { v->turning = true; want_key = true; }
        if (v->direct) {
            bool measured = lost != 65535;
            if (measured) v->lost = v->lost * .8 + lost * .2; else late = 0;
            if (!measured) {}
            else if (late > 70 || v->lost > 200 || (v->lost > 30 && late > 30)) { if (!v->full_since) v->full_since = t; v->full_at = t; }
            else if (v->full_since && t - v->full_at > 1) v->full_since = 0;
            if (late > 200 && t >= v->quiet_until) {
                clear(v); v->waiting_key = true;
                v->quiet_until = t + (late > 1000 ? 1000 : late) / 1000.;
            }
            if ((flags & NEED_WHOLE) && t - v->whole_at > .4 && t >= v->quiet_until) { v->waiting_key = true; want_key = true; }
            if (!(flags & NOTHING_CAME)) v->unheard = 0;
            if ((flags & NOTHING_CAME) && v->unheard > 90 && t - v->direct_since > 2) {
                v->direct = false; v->refused = true; v->quiet_until = 0;
                clear(v); v->waiting_key = true; if (header && fits(v)) push(v, header); if (sound) push(v, sound);
                relay_log("screen: datagrams don't reach a friend, the connection carries it", 0);
            }
            for (int n = 0; v->direct && !v->waiting_key && n < data[14] && count < (v->full_since ? 12 : 48); n++) {
                const uint8_t *want = data + 15 + 6 * n; uint32_t id = get32(want);
                struct packet *p = kept[id % KEPT];
                if (!p || p->id != id || !p->pieces || want[4] >= p->blocks) continue;
                for (int piece = want[5] == ALL_PIECES ? 0 : want[5]; piece < p->k && count < 48; piece++) {
                    p->users++; again_now[count].packet = p; again_now[count].block = want[4]; again_now[count].piece = piece; again_now[count++].number = v->number++;
                    if (want[5] != ALL_PIECES) break;
                }
            }
        }
    }
    pthread_mutex_unlock(&lock);
    for (int i = 0; i < count; i++) send_piece(&at, again_now[i].number, again_now[i].packet, again_now[i].block, again_now[i].piece);
    if (count) { pthread_mutex_lock(&lock); for (int i = 0; i < count; i++) drop(again_now[i].packet); pthread_mutex_unlock(&lock); }
}
static void *listen_port(void *unused) {
    (void)unused;
    for (;;) {
        uint8_t data[1500]; struct sockaddr_in from; socklen_t length = sizeof from;
        ssize_t n = recvfrom(port_fd, data, sizeof data, 0, (struct sockaddr *)&from, &length);
        if (n > 0 && from.sin_family == AF_INET) heard(data, (size_t)n, &from);
        else if (n < 0 && errno != EINTR) usleep(10000);
    }
    return NULL;
}
void relay_open_port(int port, bool only_here) {
    pthread_attr_t attributes; pthread_t thread; int room = 1 << 20;
    struct sockaddr_in address = {.sin_family = AF_INET, .sin_port = htons((uint16_t)port), .sin_addr = {.s_addr = htonl(only_here ? INADDR_LOOPBACK : INADDR_ANY)}};
    fec_start();
    int fd = socket(AF_INET, SOCK_DGRAM, 0);
    if (fd < 0) return;
    setsockopt(fd, SOL_SOCKET, SO_SNDBUF, &room, sizeof room);
    if (bind(fd, (struct sockaddr *)&address, sizeof address)) { relay_log("screen: no port for datagrams", errno); close(fd); return; }
    port_fd = fd;
    pthread_attr_init(&attributes);
    pthread_attr_setdetachstate(&attributes, PTHREAD_CREATE_DETACHED);
    pthread_attr_setstacksize(&attributes, 1 << 18);
    if (pthread_create(&thread, &attributes, listen_port, NULL)) { port_fd = -1; close(fd); }
    pthread_attr_destroy(&attributes);
}

static int present(void) { int n = 0; for (int i = 0; i < VIEWERS; i++) n += viewers[i].used && !viewers[i].closing; return n; }

/* Ends the stream when nobody watches, or when its lease is lost. */
static void *watch_over(void *unused) {
    (void)unused;
    for (;;) {
        usleep(200000);
        pthread_mutex_lock(&lock);
        if (!watching) { pthread_mutex_unlock(&lock); return NULL; }
        if (present() || now() - last_pad < 1) last_viewer = now();
        bool leave = stopping || now() - last_viewer > RELAY_LINGER, proven = risky && state == RELAY_LIVE && now() - live_since > 10;
        if (proven) risky = false;
        if (leave) leaving = true;
        /* Asked for and never given: a new stream begins with a whole picture. */
        for (int i = 0; i < VIEWERS; i++) if (viewers[i].used && !viewers[i].closing && viewers[i].fresh && state == RELAY_LIVE &&
            now() - viewers[i].since > 4 && now() - live_since > 4 && now() - last_renewed > 30) { again = true; last_renewed = now(); if (hevc_now && fits(&viewers[i])) no_hevc = true; }
        bool renew = again; again = false;
        int keep_level = -1;
        if (!renew && too_much()) { renew = true; keep_level = level; }
        else if (state == RELAY_LIVE && level > begins_at[quality] && now() - live_since > 300 && now() - calm_since > 300) { calm_since = now(); keep_level = level - 1; }     /* tried the next time it opens */
        if (renew) renewing = true;
        pthread_mutex_unlock(&lock);
        if (keep_level >= 0) save_level(keep_level);
        if (proven) relay_guard(false);
        if (leave || renew || !relay_lease_kept()) source_stop();
    }
}
static void *run(void *unused) {
    (void)unused;
    pthread_mutex_lock(&lock); bool preparing = only_pair; only_pair = false; pthread_mutex_unlock(&lock);
    if (preparing) {
        int got = relay_lease_here();
        if (got == RELAY_OK) { relay_guard(true); got = source_pair(); relay_guard(false); relay_release(); }
        relay_prepared(got);
        pthread_mutex_lock(&lock);
        bool wanted = present() && !stopping;       /* somebody came meanwhile: on to the stream */
        if (!wanted) { state = RELAY_OFF; reason = RELAY_OK; running = false; }
        pthread_mutex_unlock(&lock);
        if (!wanted) return NULL;
    }
    int why = relay_lease();
    if (why == RELAY_OK) {
        pthread_t keeper;
        /* Until it has worked for a while, a helper that ends here starts again with the screen off. */
        relay_guard(true);
        pthread_mutex_lock(&lock); watching = 1; risky = true; pthread_mutex_unlock(&lock);
        bool kept = !pthread_create(&keeper, NULL, watch_over, NULL);
        why = RELAY_CONNECTION;
        for (int tries = 0; kept;) {
            pthread_mutex_lock(&lock); double before = live_since; pthread_mutex_unlock(&lock);
            why = source_run();
            /* The PS5 ends the stream when, for one, somebody at the TV takes its profile. Whoever
             * watches stays, and the picture comes back to them. */
            pthread_mutex_lock(&lock);
            bool worked = live_since != before, changed = renewing;
            renewing = false;
            if (worked && now() - live_since > 60) tries = 0;
            /* Someone came while it was closing for lack of viewers: it opens for them. */
            if (leaving && !stopping && present()) { leaving = false; changed = true; asked_at = now(); }
            /* Not given at all: once more, as it always was. */
            if (!worked && hevc_now && !stopping && !leaving && why == RELAY_CONNECTION) { no_hevc = true; changed = true; }
            bool back = !leaving && !stopping && (changed || (why == RELAY_ENDED && worked && ++tries <= AGAIN));
            pthread_mutex_unlock(&lock);
            /* Not when somebody at the TV took the screen's own profile: opening it again would
             * turn their controller off again. */
            if (back && !changed && !relay_dropped()) back = false;
            pthread_mutex_lock(&lock);
            if (back) {
                drop(header); drop(sound); header = sound = NULL;
                for (int i = 0; i < VIEWERS; i++) if (viewers[i].used) { clear(&viewers[i]); viewers[i].waiting_key = true; viewers[i].since = now(); viewers[i].direct = viewers[i].turning = false; viewers[i].full_since = 0; if (viewers[i].offered && !viewers[i].refused) viewers[i].hold = now() + 60; }
                become(RELAY_STARTING, RELAY_OK);
            }
            pthread_mutex_unlock(&lock);
            if (!back) break;
            relay_log("screen: opening it again", tries);
            for (int i = 0; i < 5 * (tries + 1) && !stopping; i++) usleep(100000);
            relay_release();        /* taken again, for the profile it uses now */
            if ((why = relay_lease()) != RELAY_OK) break;
        }
        pthread_mutex_lock(&lock); watching = 0; pthread_mutex_unlock(&lock);
        if (kept) pthread_join(keeper, NULL);
        relay_guard(false);
        relay_release();
    }
    pthread_mutex_lock(&lock);
    drop(header); drop(sound); header = sound = NULL;
    become(why == RELAY_OK || why == RELAY_ENDED ? RELAY_OFF : RELAY_FAILED, why);
    relay_log("screen: ended", why);
    /* Whoever still watches is told, then asks again if they want to. */
    for (int i = 0; i < VIEWERS; i++) if (viewers[i].used) { viewers[i].closing = true; pthread_cond_signal(&viewers[i].wake); }
    running = false;
    pthread_mutex_unlock(&lock);
    return NULL;
}

static bool send_whole(int fd, const uint8_t *data, size_t size) {
    while (size) {
        ssize_t n = send(fd, data, size, 0);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) return false;
        data += n; size -= (size_t)n;
    }
    return true;
}
/* A picture or a sound to one viewer. A large picture is spread out, so that the router keeps up. */
static bool send_direct(struct viewer *v, struct packet *p) {
    struct sockaddr_in at; uint32_t number; int m, count = 0;
    pthread_mutex_lock(&lock);
    int spare = spare_for(v);
    m = spare_pieces(p->k, spare);
    if (m > p->m) m = p->m;
    at = v->at; number = v->number; v->number += (uint32_t)(p->k ? p->blocks * (p->k + m) : 1);
    double per_ms = levels[level < 0 ? USUAL : level].kbps * 3.5 / 8 / 1000;     /* thousands of bytes each millisecond */
    pthread_mutex_unlock(&lock);
    if (!p->k) {
        uint8_t buffer[HEAD + PIECE] = {'A'};
        put32(buffer + 4, p->id); memcpy(buffer + HEAD, p->pieces, p->piece);
        send_datagram(&at, number, buffer, HEAD + p->piece);
        return true;
    }
    double began = now(), sent = 0;
    for (int b = 0; b < p->blocks; b++) for (int i = 0; i < p->k + m; i++) {
        send_piece(&at, number++, p, b, i);
        sent += (double)p->piece;
        if (++count > 8 && count % 3 == 0) {
            double wait = sent / 1000 / per_ms - (now() - began) * 1000;       /* milliseconds */
            if (wait > .5) usleep((useconds_t)(wait * 1000));
        }
    }
    return true;
}
static void *serve(void *argument) {
    struct viewer *v = argument;
    pthread_mutex_lock(&lock);
    for (;;) {
        while (!v->first && !v->closing) {
            struct timespec until;
            clock_gettime(CLOCK_REALTIME, &until); until.tv_sec += 1;
            pthread_cond_timedwait(&v->wake, &lock, &until);
            /* Nothing is ever said back: something to read is the viewer hanging up. */
            struct pollfd p = {v->fd, POLLIN, 0};
            if (!v->first && poll(&p, 1, 0) > 0) v->closing = true;
        }
        struct item *item = v->first;
        if (!item) break;
        v->first = item->next; if (!v->first) v->last = NULL;
        v->queued -= item->packet->size;
        pthread_mutex_unlock(&lock);
        struct pollfd gone = {v->fd, POLLIN, 0};
        bool sent = item->datagrams && poll(&gone, 1, 0) > 0 ? false : item->datagrams ? send_direct(v, item->packet) : send_whole(v->fd, item->packet->data, item->packet->size);
        pthread_mutex_lock(&lock);
        drop(item->packet); free(item);
        if (!sent) break;
    }
    clear(v);
    close(v->fd);
    pthread_cond_destroy(&v->wake);
    v->used = false;
    pthread_mutex_unlock(&lock);
    return NULL;
}

/* With the lock held. */
static bool begin(void) {
    pthread_attr_t attributes; pthread_t thread;
    if (running || stopping) return running;
    running = true; leaving = again = renewing = hevc_now = false; state = RELAY_STARTING; reason = RELAY_OK; want_key = false; last_key = 0;
    last_viewer = asked_at = calm_since = received_since = now(); received = 0; lowered = 0; pressed = false; pressed_at = 0;
    pthread_attr_init(&attributes);
    pthread_attr_setdetachstate(&attributes, PTHREAD_CREATE_DETACHED);
    pthread_attr_setstacksize(&attributes, 1 << 20);
    if (pthread_create(&thread, &attributes, run, NULL)) { running = false; state = RELAY_FAILED; reason = RELAY_CONNECTION; }
    pthread_attr_destroy(&attributes);
    return running;
}
void relay_warm(void) { pthread_mutex_lock(&lock); begin(); last_viewer = now(); pthread_mutex_unlock(&lock); }
void relay_keep(void) { pthread_mutex_lock(&lock); if (running && !leaving) last_viewer = now(); pthread_mutex_unlock(&lock); }
void relay_again(void) { pthread_mutex_lock(&lock); again = running; pthread_mutex_unlock(&lock); }
bool relay_prepare(void) {
    pthread_mutex_lock(&lock);
    bool free_now = !running && !stopping;
    if (free_now) { only_pair = true; if (!begin()) only_pair = false; }
    pthread_mutex_unlock(&lock);
    return free_now;
}
bool relay_carries(bool *starting) {
    pthread_mutex_lock(&lock); *starting = running && state == RELAY_STARTING; bool live = running && state == RELAY_LIVE; pthread_mutex_unlock(&lock);
    return live;
}
bool relay_pad(const vpad_state *pad) {
    pthread_mutex_lock(&lock);
    bool carried = running && !leaving && (state == RELAY_LIVE || state == RELAY_STARTING), live = state == RELAY_LIVE;
    if (carried) last_pad = now();
    pthread_mutex_unlock(&lock);
    if (carried && live) source_pad(pad);
    return carried;
}

int relay_watch(int fd, int id, bool datagrams, bool hevc) {
    pthread_attr_t attributes; pthread_t thread;
    int failed = -1;
    pthread_attr_init(&attributes);
    pthread_attr_setdetachstate(&attributes, PTHREAD_CREATE_DETACHED);
    pthread_mutex_lock(&lock);
    struct viewer *v = NULL;
    for (int i = 0; i < VIEWERS; i++) {
        /* A friend who comes back takes the place of their older connection. */
        if (id > 0 && viewers[i].used && viewers[i].id == id) { viewers[i].closing = true; shutdown(viewers[i].fd, SHUT_RDWR); pthread_cond_signal(&viewers[i].wake); }
        if (!viewers[i].used && !v) v = &viewers[i];
    }
    int copy = v && !stopping ? dup(fd) : -1;
    if (copy >= 0) {
        struct timeval wait = {8, 0};
        setsockopt(copy, SOL_SOCKET, SO_SNDTIMEO, &wait, sizeof wait);
        *v = (struct viewer){.used = true, .waiting_key = true, .fresh = true, .since = now(), .fd = copy, .id = id, .hevc = hevc};
        pthread_cond_init(&v->wake, NULL);
        last_viewer = now();
        begin();
        say_state(v);
        if (header && fits(v)) push(v, header);
        if (sound) push(v, sound);
        want_key = true;
        if (!fits(v)) again = true;         /* an older app: the picture begins again as H.264, for everyone */
        int random = datagrams && port_fd >= 0 ? open("/dev/urandom", O_RDONLY) : -1;
        if (random >= 0) {
            v->offered = read(random, v->secret, 8) == 8;
            if (v->offered) v->hold = now() + 2.5;
            close(random);
            struct packet *offer = v->offered ? make('U', NULL, 0, v->secret, 8) : NULL;
            if (offer) push(v, offer);
            drop(offer);
        }
        pthread_attr_setstacksize(&attributes, 1 << 18);
        failed = pthread_create(&thread, &attributes, serve, v);
        if (failed) { clear(v); close(copy); pthread_cond_destroy(&v->wake); v->used = false; }
    }
    pthread_mutex_unlock(&lock);
    pthread_attr_destroy(&attributes);
    return failed ? -1 : 0;
}
void relay_drop(int id) {
    pthread_mutex_lock(&lock);
    for (int i = 0; i < VIEWERS; i++) if (viewers[i].used && viewers[i].id == id) { viewers[i].closing = true; clear(&viewers[i]); shutdown(viewers[i].fd, SHUT_RDWR); pthread_cond_signal(&viewers[i].wake); }
    pthread_mutex_unlock(&lock);
}
int relay_viewers(void) { pthread_mutex_lock(&lock); int n = present(); pthread_mutex_unlock(&lock); return n; }
bool relay_watching(int id) {
    bool yes = false;
    pthread_mutex_lock(&lock);
    for (int i = 0; i < VIEWERS; i++) yes |= viewers[i].used && !viewers[i].closing && viewers[i].id == id && state == RELAY_LIVE;
    pthread_mutex_unlock(&lock);
    return yes;
}
void relay_status(int *current, int *why) { pthread_mutex_lock(&lock); *current = state; *why = reason; pthread_mutex_unlock(&lock); }
void relay_stop(void) {
    pthread_mutex_lock(&lock); stopping = true; pthread_mutex_unlock(&lock);
    for (int i = 0; i < 100; i++) {
        pthread_mutex_lock(&lock); bool busy = running; pthread_mutex_unlock(&lock);
        if (!busy) return;
        source_stop();
        usleep(100000);
    }
}
