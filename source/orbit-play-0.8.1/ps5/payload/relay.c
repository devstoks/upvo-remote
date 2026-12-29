/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "relay.h"
#include <errno.h>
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
#define BEHIND (1200 * 1024)    /* a viewer this far behind skips to a whole picture */

/* One piece of the stream, shared by every viewer's queue. */
struct packet { int users; size_t size; uint8_t data[]; };
struct item { struct packet *packet; struct item *next; };
struct viewer { bool used, closing, waiting_key, fresh; double since; int fd, id; size_t queued; struct item *first, *last; pthread_cond_t wake; };

static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static struct viewer viewers[VIEWERS];
static struct packet *header, *sound;       /* what a decoder needs before anything else */
static int state, reason, watching;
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
    p->users = 1; p->size = 5 + length;
    p->data[0] = (uint8_t)type;
    for (int i = 0; i < 4; i++) p->data[1 + i] = (uint8_t)(length >> (24 - 8 * i));
    if (extra) memcpy(p->data + 5, before, extra);
    if (size) memcpy(p->data + 5 + extra, data, size);
    return p;
}
static void drop(struct packet *p) { if (p && !--p->users) free(p); }
static void push(struct viewer *v, struct packet *p) {
    struct item *item = p ? malloc(sizeof *item) : NULL;
    if (!item) return;
    p->users++;
    *item = (struct item){p, NULL};
    if (v->last) v->last->next = item; else v->first = item;
    v->last = item; v->queued += p->size;
    pthread_cond_signal(&v->wake);
}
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

/* The kinds of NAL units at the start of a picture: a parameter set, or a whole picture. */
static void look(const uint8_t *data, size_t size, bool *set, bool *key) {
    *set = *key = false;
    size_t end = size < 512 ? size : 512;
    for (size_t i = 0; i + 3 < end; i++) {
        if (data[i] || data[i + 1] || data[i + 2] != 1) continue;
        int kind = data[i + 3] & 31;
        if (kind == 7) *set = true;
        if (kind == 5) { *key = true; return; }
        if (kind == 1) return;
    }
}

void relay_live(void) {
    pthread_mutex_lock(&lock);
    if (running && state == RELAY_STARTING) { live_since = now(); become(RELAY_LIVE, RELAY_OK); relay_log("screen: live", 0); }
    pthread_mutex_unlock(&lock);
    relay_worked();
}
bool relay_video(const uint8_t *data, size_t size) {
    bool set, key;
    look(data, size, &set, &key);
    pthread_mutex_lock(&lock);
    if (set && !key) {              /* the header alone, before the first picture */
        drop(header); header = make('H', NULL, 0, data, size);
        if (header) to_all(header);
        pthread_mutex_unlock(&lock);
        return false;
    }
    uint8_t flag = key;
    struct packet *p = make('V', &flag, 1, data, size);
    for (int i = 0; p && i < VIEWERS; i++) {
        struct viewer *v = &viewers[i];
        if (!v->used || v->closing) continue;
        if (v->queued > BEHIND) { clear(v); v->waiting_key = true; push(v, header); if (sound) push(v, sound); }
        if (v->waiting_key && !key) { want_key = true; continue; }
        v->waiting_key = v->fresh = false;
        push(v, p);
    }
    drop(p);
    if (key) want_key = false;
    int took = key && asked_at ? (int)((now() - asked_at) * 1000) + 1 : 0;
    if (key) asked_at = 0;
    bool ask = want_key && now() - last_key > .7;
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
    if (p) to_all(p);
    drop(p);
    pthread_mutex_unlock(&lock);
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
            now() - viewers[i].since > 4 && now() - live_since > 4 && now() - last_renewed > 30) { again = true; last_renewed = now(); }
        bool renew = again; again = false;
        if (renew) renewing = true;
        pthread_mutex_unlock(&lock);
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
            bool back = !leaving && !stopping && (changed || (why == RELAY_ENDED && worked && ++tries <= AGAIN));
            pthread_mutex_unlock(&lock);
            /* Not when somebody at the TV took the screen's own profile: opening it again would
             * turn their controller off again. */
            if (back && !changed && !relay_dropped()) back = false;
            pthread_mutex_lock(&lock);
            if (back) {
                drop(header); drop(sound); header = sound = NULL;
                for (int i = 0; i < VIEWERS; i++) if (viewers[i].used) { clear(&viewers[i]); viewers[i].waiting_key = true; viewers[i].since = now(); }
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
        bool sent = send_whole(v->fd, item->packet->data, item->packet->size);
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
    running = true; leaving = again = renewing = false; state = RELAY_STARTING; reason = RELAY_OK; want_key = false; last_key = 0;
    last_viewer = asked_at = now();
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

int relay_watch(int fd, int id) {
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
        *v = (struct viewer){.used = true, .waiting_key = true, .fresh = true, .since = now(), .fd = copy, .id = id};
        pthread_cond_init(&v->wake, NULL);
        last_viewer = now();
        begin();
        say_state(v);
        if (header) push(v, header);
        if (sound) push(v, sound);
        want_key = true;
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
