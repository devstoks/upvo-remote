/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "room.h"
#include "vpad.h"
#include <errno.h>
#include <poll.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

#ifndef ROOM_WAIT
#define ROOM_WAIT 15        /* seconds without a word before a request is dropped */
#endif
#ifndef ROOM_PAD_KEPT
#define ROOM_PAD_KEPT 20    /* a controller outlives its connection this long */
#endif
#ifndef ROOM_KEPT
#define ROOM_KEPT 600       /* and the permission to come back, this long */
#endif
#ifndef ROOM_CARRY_WAIT
#define ROOM_CARRY_WAIT 12  /* seconds the first controller waits for the screen to start */
#endif
#define REFUSED_FOR 30
#define SOURCES 3           /* controller, keyboard, mouse */

struct person {
    int id, state, allowed, pad, step, fd;
    bool own;
    unsigned connection;    /* counts them: a newer connection replaces the older one */
    double seen;
    char name[ROOM_NAME * 4 + 1], ticket[65];
    vpad_state input[SOURCES];
};
/* people_lock guards who is here and what they press; pads_lock, held around it when both are
 * needed, guards every vpad call. A pad's slot is its person's index. */
static pthread_mutex_t people_lock = PTHREAD_MUTEX_INITIALIZER, pads_lock = PTHREAD_MUTEX_INITIALIZER;
static struct person people[ROOM_PEOPLE];
static struct { char name[ROOM_NAME * 4 + 1]; double until; } refused[4];
static int next_id = 1, next_refused, threads;
static bool feeding, closing;
_Static_assert(ROOM_GUESTS <= VPAD_MAX, "a slot for each guest");
static int pad_owner[ROOM_GUESTS];  /* the person each pad belongs to, 0 for none */
static int carried;                 /* who plays with Remote Play's own controller, 0 for nobody */

static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (double)t.tv_sec + (double)t.tv_nsec / 1e9; }
static vpad_state neutral(void) { return (vpad_state){0, 128, 128, 128, 128, 0, 0}; }
static void rest(struct person *p) { for (int i = 0; i < SOURCES; i++) p->input[i] = neutral(); }

/* A name is what everyone reads on the TV: valid UTF-8, one line, up to ROOM_NAME characters. */
static bool clean_name(const char *raw, char out[ROOM_NAME * 4 + 1]) {
    unsigned char text[ROOM_NAME * 4 + 1]; size_t n = 0, kept = 0; int characters = 0;
    for (; *raw; raw++) {
        unsigned value = (unsigned char)*raw;
        if (value == '%') {
            char hex[3] = {raw[1], raw[1] ? raw[2] : 0, 0}, *end;
            value = (unsigned)strtoul(hex, &end, 16);
            if (end != hex + 2) return false;
            raw += 2;
        }
        if (n == sizeof text - 1 || value < 32 || value == 127) return false;
        text[n++] = (unsigned char)value;
    }
    text[n] = 0;
    for (size_t i = 0; i < n;) {
        unsigned char c = text[i];
        int more = c < 0x80 ? 0 : c >= 0xc2 && c < 0xe0 ? 1 : (c & 0xf0) == 0xe0 ? 2 : c >= 0xf0 && c < 0xf5 ? 3 : -1;
        if (more < 0 || i + (size_t)more >= n) return false;
        uint32_t point = more ? c & (0x3fu >> more) : c;
        for (int k = 1; k <= more; k++) { if ((text[i + (size_t)k] & 0xc0) != 0x80) return false; point = point << 6 | (text[i + (size_t)k] & 0x3f); }
        /* No surrogates, control characters, or marks that turn or hide the text around them. */
        if ((point >= 0xd800 && point < 0xe000) || (point >= 0x80 && point < 0xa0) || (point >= 0x200b && point < 0x2010) || (point >= 0x2028 && point < 0x202f) ||
            (point >= 0x2060 && point < 0x2070) || point == 0xfeff || point > 0x10ffff || (more == 2 && point < 0x800) || (more == 3 && point < 0x10000)) return false;
        if (!(point == ' ' && (!kept || out[kept - 1] == ' '))) { memcpy(out + kept, text + i, (size_t)more + 1); kept += (size_t)more + 1; characters++; }
        i += (size_t)more + 1;
    }
    while (kept && out[kept - 1] == ' ') { kept--; characters--; }
    out[kept] = 0;
    return kept && characters <= ROOM_NAME;
}

static struct person *by_id(int id) {
    for (int i = 0; id > 0 && i < ROOM_PEOPLE; i++) if (people[i].state != ROOM_FREE && people[i].id == id) return &people[i];
    return NULL;
}
static struct person *by_ticket(const char *ticket) {
    struct person *found = NULL;
    if (strlen(ticket) != 64) return NULL;
    for (int i = 0; i < ROOM_PEOPLE; i++) {
        unsigned char different = people[i].state == ROOM_FREE;
        for (int k = 0; k < 64; k++) different |= (unsigned char)(people[i].ticket[k] ^ ticket[k]);
        if (!different) found = &people[i];
    }
    return found;
}
static void tell(const struct person *p, struct room_person *out) {
    *out = (struct room_person){.id = p->id, .state = p->state, .allowed = p->allowed, .pad = p->pad, .step = p->step, .here = p->fd >= 0 && p->state == ROOM_IN};
    memcpy(out->name, p->name, sizeof out->name);
}
/* Ends a person's connection; its thread notices and closes it. */
static void hang_up(struct person *p) { if (p->fd >= 0) shutdown(p->fd, SHUT_RDWR); p->fd = -1; rest(p); }

int room_ask(const char *raw, char ticket[65], struct room_person *who) {
    char name[ROOM_NAME * 4 + 1];
    if (!clean_name(raw, name)) return 0;
    double moment = now();
    int id = -1;
    pthread_mutex_lock(&people_lock);
    for (int i = 0; i < 4; i++) if (refused[i].until > moment && !strcmp(refused[i].name, name)) id = -2;
    for (int i = 0; id == -1 && i < ROOM_PEOPLE; i++) {
        struct person *p = &people[i];
        if (p->state != ROOM_FREE) continue;
        *p = (struct person){.id = next_id++, .state = ROOM_WAITING, .allowed = ROOM_ALL, .fd = -1, .seen = moment};
        memcpy(p->name, name, sizeof name);
        rest(p);
        unsigned char random[32];
        arc4random_buf(random, sizeof random);
        for (int k = 0; k < 32; k++) snprintf(p->ticket + 2 * k, 3, "%02x", random[k]);
        memcpy(ticket, p->ticket, 65);
        tell(p, who);
        id = p->id;
    }
    pthread_mutex_unlock(&people_lock);
    return id;
}

bool room_ticket(const char *ticket, struct room_person *who, bool polling) {
    pthread_mutex_lock(&people_lock);
    struct person *p = by_ticket(ticket);
    if (p) { if (polling) p->seen = now(); tell(p, who); }
    pthread_mutex_unlock(&people_lock);
    return p != NULL;
}
bool room_inside(int id) {
    pthread_mutex_lock(&people_lock);
    struct person *p = by_id(id); bool inside = p && p->state == ROOM_IN;
    pthread_mutex_unlock(&people_lock);
    return inside;
}
int room_list(struct room_person list[ROOM_PEOPLE]) {
    int count = 0;
    pthread_mutex_lock(&people_lock);
    for (int i = 0; i < ROOM_PEOPLE; i++) if (people[i].state != ROOM_FREE) tell(&people[i], &list[count++]);
    pthread_mutex_unlock(&people_lock);
    /* In the order they came. */
    for (int i = 1; i < count; i++) for (int k = i; k && list[k].id < list[k - 1].id; k--) { struct room_person t = list[k]; list[k] = list[k - 1]; list[k - 1] = t; }
    return count;
}
int room_allow(int id) {
    int inside = 0;
    pthread_mutex_lock(&people_lock);
    struct person *p = by_id(id);
    for (int i = 0; i < ROOM_PEOPLE; i++) inside += people[i].state == ROOM_IN;
    bool allowed = p && (p->state == ROOM_IN || inside < ROOM_GUESTS);
    if (allowed && p->state == ROOM_WAITING) { p->state = ROOM_IN; p->seen = now(); }
    pthread_mutex_unlock(&people_lock);
    return allowed ? 0 : -1;
}
void room_own(int id) {
    pthread_mutex_lock(&people_lock);
    struct person *p = by_id(id); if (p) p->own = true;
    pthread_mutex_unlock(&people_lock);
}
int room_remove(int id) {
    pthread_mutex_lock(&people_lock);
    struct person *p = by_id(id);
    if (p) {
        /* The same name can't ask again at once: a refusal is not a doorbell. */
        memcpy(refused[next_refused].name, p->name, sizeof p->name);
        refused[next_refused].until = now() + REFUSED_FOR;
        next_refused = (next_refused + 1) % 4;
        hang_up(p);
        p->state = ROOM_FREE;
    }
    pthread_mutex_unlock(&people_lock);
    return p ? 0 : -1;
}
/* By their own wish: they may ask again at once. */
void room_leave(const char *ticket) {
    pthread_mutex_lock(&people_lock);
    struct person *p = by_ticket(ticket);
    if (p) { hang_up(p); p->state = ROOM_FREE; }
    pthread_mutex_unlock(&people_lock);
}
int room_permit(int id, int allowed) {
    pthread_mutex_lock(&people_lock);
    struct person *p = by_id(id);
    if (p) p->allowed = allowed & ROOM_ALL;
    pthread_mutex_unlock(&people_lock);
    return p ? 0 : -1;
}

/* What the PS5 gets: everything this person may use, held together. */
static vpad_state together(const struct person *p) {
    vpad_state all = neutral();
    for (int i = 0; i < SOURCES; i++) {
        if (!(p->allowed & 1 << i)) continue;
        const vpad_state *s = &p->input[i];
        all.buttons |= s->buttons;
        uint8_t *to[] = {&all.lx, &all.ly, &all.rx, &all.ry};
        const uint8_t from[] = {s->lx, s->ly, s->rx, s->ry};
        for (int a = 0; a < 4; a++) if (abs(from[a] - 128) > abs(*to[a] - 128)) *to[a] = from[a];
        if (s->l2 > all.l2) all.l2 = s->l2;
        if (s->r2 > all.r2) all.r2 = s->r2;
    }
    return all;
}

static int slot_of(int id) { for (int i = 0; i < ROOM_GUESTS; i++) if (pad_owner[i] == id) return i; return -1; }

static void *another_pad(void *id);
/* 125 times a second, as a controller reports: every pad gets its person's state. */
static void *feed(void *unused) {
    (void)unused;
    for (;;) {
        pthread_mutex_lock(&pads_lock);
        if (closing) { pthread_mutex_unlock(&pads_lock); return NULL; }
        for (int slot = 0; slot < ROOM_GUESTS; slot++) {
            if (!pad_owner[slot]) continue;
            pthread_mutex_lock(&people_lock);
            struct person *p = by_id(pad_owner[slot]);
            bool keep = p && p->state == ROOM_IN && (p->fd >= 0 || now() - p->seen < ROOM_PAD_KEPT);
            vpad_state state = keep ? together(p) : neutral();
            pthread_mutex_unlock(&people_lock);
            int code = keep ? vpad_feed(slot, &state) : 0;
            if (keep && !code) continue;
            if (!keep) { vpad_feed(slot, &state); vpad_remove(slot); }
            pthread_mutex_lock(&people_lock);
            if ((p = by_id(pad_owner[slot]))) p->pad = code ? ROOM_FAILED : ROOM_MAKING;
            pthread_mutex_unlock(&people_lock);
            room_log(code ? "the PS5 stopped taking a friend's controller" : "a friend's controller was removed", pad_owner[slot], 0, code);
            pad_owner[slot] = 0;
        }
        int moved = 0;
        bool starting;
        if (!carried && room_carrier(&starting)) {
            /* The screen opened after everyone had a controller: its own would sit in the game with
             * nobody holding it. The first of them takes it and leaves the other. */
            int best = -1; bool best_own = false;
            pthread_mutex_lock(&people_lock);
            for (int slot = 0; slot < ROOM_GUESTS; slot++) {
                struct person *p = pad_owner[slot] ? by_id(pad_owner[slot]) : NULL;
                if (!p || p->state != ROOM_IN || p->fd < 0) continue;
                if (best < 0 || (p->own && !best_own) || (p->own == best_own && p->id < pad_owner[best])) { best = slot; best_own = p->own; }
            }
            pthread_mutex_unlock(&people_lock);
            if (best >= 0) {
                vpad_state still = neutral();
                vpad_feed(best, &still); vpad_remove(best);
                carried = pad_owner[best]; pad_owner[best] = 0;
                room_log("plays with the screen's own controller now", carried, 0, 0);
            }
        }
        if (carried) {
            pthread_mutex_lock(&people_lock);
            struct person *p = by_id(carried);
            bool keep = p && p->state == ROOM_IN && (p->fd >= 0 || now() - p->seen < ROOM_PAD_KEPT), here = keep && p->fd >= 0;
            vpad_state state = keep ? together(p) : neutral();
            pthread_mutex_unlock(&people_lock);
            if (!room_carry(&state) && here) moved = carried;       /* the screen ended: a controller of the other kind */
            if (!keep || moved) carried = 0;
        }
        pthread_mutex_unlock(&pads_lock);
        if (moved) { pthread_t thread; if (!pthread_create(&thread, NULL, another_pad, (void *)(intptr_t)moved)) pthread_detach(thread); }
        usleep(8000);
    }
}

/* Whether the controller Remote Play brings is for this person: an owner's device before a friend. */
static bool may_carry(int id) {
    bool own_waits = false, own = false;
    pthread_mutex_lock(&people_lock);
    for (int i = 0; i < ROOM_PEOPLE; i++) if (people[i].state == ROOM_IN && people[i].own) { if (people[i].id == id) own = true; else if (people[i].fd >= 0 && people[i].pad == ROOM_MAKING) own_waits = true; }
    pthread_mutex_unlock(&people_lock);
    return own || !own_waits;
}
static void start_feeding(void) {
    pthread_t thread;
    if (!feeding && !pthread_create(&thread, NULL, feed, NULL)) { pthread_detach(thread); feeding = true; }
}
/* The screen's stream already takes one of the PS5's four controllers, so somebody plays with it. */
static bool carry(int id) {
    for (int i = 0; i < 10 * ROOM_CARRY_WAIT; i++) {
        bool starting, live = room_carrier(&starting);
        pthread_mutex_lock(&pads_lock);
        bool already = carried == id, mine = already || (live && !carried && slot_of(id) < 0 && !closing && may_carry(id));
        bool taken = (carried && !already) || slot_of(id) >= 0 || closing;
        if (mine) { carried = id; start_feeding(); }
        pthread_mutex_unlock(&pads_lock);
        if (mine) {
            pthread_mutex_lock(&people_lock);
            struct person *p = by_id(id); if (p) { p->pad = ROOM_LIVE; p->step = 0; }
            pthread_mutex_unlock(&people_lock);
            if (!already) room_log("plays with the screen's own controller", id, 0, 0);
            return true;
        }
        if (taken || (!live && !starting)) return false;
        usleep(100000);
    }
    return false;
}
static void make_pad(int id, bool may) {
    vpad_result result;
    int failed = -1;
    if (may && carry(id)) return;
    pthread_mutex_lock(&pads_lock);
    int slot = slot_of(id) >= 0 ? slot_of(id) : slot_of(0);
    if (closing || slot < 0) { pthread_mutex_unlock(&pads_lock); return; }
    if (pad_owner[slot] == id) failed = 0;
    else {
        /* No profile: the PS5 asks who is using the controller, as with a real one. */
        failed = vpad_start(&result) || vpad_add(slot, VPAD_NO_USER, &result);
        room_log(failed ? "a friend's controller could not be made" : "a friend's controller is ready", id, result.step, result.code);
        if (!failed) pad_owner[slot] = id;
        if (!failed) start_feeding();
    }
    pthread_mutex_lock(&people_lock);
    struct person *p = by_id(id);
    if (p) { p->pad = failed ? ROOM_FAILED : ROOM_LIVE; p->step = failed ? result.step : 0; }
    pthread_mutex_unlock(&people_lock);
    pthread_mutex_unlock(&pads_lock);
}

static void *another_pad(void *id) { make_pad((int)(intptr_t)id, false); return NULL; }

struct joined { int fd, id; unsigned connection; };

/* A friend's connection. They send 12 bytes for each change: 'U', where it comes from, the
 * buttons and the axes. They get 4 bytes when something changes and twice a second: 'U', what
 * they may use, and how their controller is. */
static void *play(void *argument) {
    struct joined me = *(struct joined *)argument;
    free(argument);
    unsigned char frame[12]; size_t have = 0;
    unsigned char last[4] = {0};
    double heard = now(), told = 0;
    make_pad(me.id, true);
    for (;;) {
        struct pollfd wait = {me.fd, POLLIN, 0};
        int ready = poll(&wait, 1, 100);
        if (ready < 0 && errno != EINTR) break;
        if (ready > 0) {
            ssize_t n = recv(me.fd, frame + have, sizeof frame - have, 0);
            if (n <= 0) break;
            heard = now(); have += (size_t)n;
        }
        pthread_mutex_lock(&people_lock);
        struct person *p = by_id(me.id);
        bool mine = p && p->state == ROOM_IN && p->connection == me.connection && !closing;
        unsigned char say[4] = {'U'};
        if (mine) {
            p->seen = now();
            if (have == sizeof frame) {
                if (frame[0] != 'U' || frame[1] >= SOURCES) mine = false;
                else p->input[frame[1]] = (vpad_state){((uint32_t)frame[2] | (uint32_t)frame[3] << 8 | (uint32_t)frame[4] << 16 | (uint32_t)frame[5] << 24) & 0x11ffff,
                                                       frame[6], frame[7], frame[8], frame[9], frame[10], frame[11]};
                have = 0;
            }
            /* Nothing for two seconds: let go of everything rather than run on. */
            if (now() - heard > 2) rest(p);
            say[1] = (unsigned char)p->allowed; say[2] = (unsigned char)p->pad; say[3] = (unsigned char)p->step;
        }
        pthread_mutex_unlock(&people_lock);
        if (!mine || now() - heard > 10) break;
        if (memcmp(say, last, sizeof say) || now() - told > .5) {
            if (send(me.fd, say, sizeof say, 0) != sizeof say) break;
            memcpy(last, say, sizeof say); told = now();
        }
    }
    pthread_mutex_lock(&people_lock);
    struct person *p = by_id(me.id);
    if (p && p->connection == me.connection) { p->fd = -1; p->seen = now(); rest(p); }
    close(me.fd);               /* under the lock: hang_up never sees a number already reused */
    threads--;
    pthread_mutex_unlock(&people_lock);
    return NULL;
}

int room_play(int fd, const char *ticket) {
    struct joined *mine = malloc(sizeof *mine);
    pthread_t thread; pthread_attr_t attributes;
    int failed = -1;
    if (!mine) return -1;
    pthread_mutex_lock(&people_lock);
    struct person *p = by_ticket(ticket);
    if (p && p->state == ROOM_IN && threads < 2 * ROOM_GUESTS && (mine->fd = dup(fd)) >= 0) {
        hang_up(p);
        p->fd = mine->fd; mine->id = p->id; mine->connection = ++p->connection; p->seen = now();
        if (p->pad == ROOM_FAILED) p->pad = ROOM_MAKING;
        pthread_attr_init(&attributes);
        pthread_attr_setdetachstate(&attributes, PTHREAD_CREATE_DETACHED);
        pthread_attr_setstacksize(&attributes, 1 << 18);
        failed = pthread_create(&thread, &attributes, play, mine);
        pthread_attr_destroy(&attributes);
        if (failed) { close(p->fd); p->fd = -1; } else threads++;
    }
    pthread_mutex_unlock(&people_lock);
    if (failed) free(mine);
    return failed ? -1 : 0;
}

void room_tick(void) {
    pthread_mutex_lock(&people_lock);
    for (int i = 0; i < ROOM_PEOPLE; i++) {
        struct person *p = &people[i];
        double silent = now() - p->seen;
        if ((p->state == ROOM_WAITING && silent > ROOM_WAIT) || (p->state == ROOM_IN && p->fd < 0 && silent > ROOM_KEPT)) p->state = ROOM_FREE;
    }
    pthread_mutex_unlock(&people_lock);
}

void room_stop(void) {
    pthread_mutex_lock(&pads_lock);
    closing = true;
    vpad_stop();
    pthread_mutex_unlock(&pads_lock);
    for (int i = 0; i < 40; i++) {
        pthread_mutex_lock(&people_lock);
        for (int k = 0; k < ROOM_PEOPLE; k++) if (people[k].state != ROOM_FREE) { hang_up(&people[k]); people[k].state = ROOM_FREE; }
        int left = threads;
        pthread_mutex_unlock(&people_lock);
        if (!left) break;
        usleep(50000);
    }
}
