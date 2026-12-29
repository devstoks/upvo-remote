/* SPDX-License-Identifier: GPL-3.0-or-later */
/* Fixture only: never linked into the PS5 payload. A Remote Play picture read from the file
 * "screen" in the test's folder: records of a type (H, V, I or A), a 32-bit length and content, in
 * a circle, at 60 a second. Without the file it can't connect. */
#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#include "relay.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
void source_pad(const vpad_state *s) {
    char path[1024], temporary[1040]; static vpad_state last; static bool any;
    if (any && !memcmp(&last, s, sizeof last)) return;
    last = *s; any = true;
    snprintf(path, sizeof path, "%s/pad-remote", getenv("SF_TEST_ROOT")); snprintf(temporary, sizeof temporary, "%s.new", path);
    FILE *f = fopen(temporary, "w"); if (!f) return;
    fprintf(f, "%x %d %d %d %d %d %d", s->buttons, s->lx, s->ly, s->rx, s->ry, s->l2, s->r2);
    fclose(f); rename(temporary, path);
}
static _Atomic bool stop;
void source_stop(void) { stop = true; }
static int pair_now(const char *identity, const char *keys) {
    uint32_t pin = 0; int why;
    if ((why = relay_pin(&pin))) return why;
    if (!pin) return RELAY_PAIRING;
    relay_pin_done();
    FILE *saved = fopen(keys, "a");
    if (saved) { fprintf(saved, "%s 0 0\n", identity); fclose(saved); }
    return RELAY_OK;
}
int source_pair(void) {
    char identity[65], keys[300]; uint8_t account[8];
    relay_user(identity, account); relay_keys_path(keys);
    return pair_now(identity, keys);
}
/* SF_TEST_SCREEN_ONCE: whole pictures only at the start, and when asked ("ask") or not even then ("deaf"). */
int source_run(void) {
    const char *once = getenv("SF_TEST_SCREEN_ONCE"); bool round = false, wanted = false;
    char path[1024]; char identity[65], who[65], keys[300]; uint8_t account[8]; bool paired = false;
    stop = false;
    relay_user(identity, account); relay_keys_path(keys);
    FILE *saved = fopen(keys, "r");
    while (saved && !paired && fscanf(saved, "%64s %*s %*s", who) == 1) paired = !strcmp(who, identity);
    if (saved) fclose(saved);
    if (!paired) {
        int why = relay_profile(); if (why) return why;
        if ((why = pair_now(identity, keys))) return why;
    }
    snprintf(path, sizeof path, "%s/screen", getenv("SF_TEST_ROOT"));
    FILE *file = fopen(path, "rb");
    if (!file) return RELAY_CONNECTION;
    static uint8_t data[1 << 20]; bool began = false;
    const char *made_for = getenv("SF_TEST_SCREEN_KBPS"); struct relay_ask ask = relay_wanted(); int kbps = ask.kbps;
    if (ask.hevc) { fclose(file); strcat(path, "-hevc"); if (!(file = fopen(path, "rb"))) return RELAY_CONNECTION; }
    if (made_for) { char seen[1040]; snprintf(seen, sizeof seen, "%s/asked-kbps", getenv("SF_TEST_ROOT")); FILE *f = fopen(seen, "a"); if (f) { fprintf(f, "%d\n", kbps); fclose(f); } }
    { char seen[1040]; snprintf(seen, sizeof seen, "%s/asked", getenv("SF_TEST_ROOT")); FILE *f = fopen(seen, "a"); if (f) { fprintf(f, "%d %d %s\n", kbps, ask.height, ask.hevc ? "hevc" : "h264"); fclose(f); } }
    char cut[1040]; snprintf(cut, sizeof cut, "%s-cut", path);
    while (!stop) {
        if (!access(cut, F_OK)) { unlink(cut); break; }          /* as when the PS5 ends it */
        int type = fgetc(file); uint8_t length[4];
        if (type == EOF) { rewind(file); round = true; if (!began) break; continue; }
        if (fread(length, 1, 4, file) != 4) break;
        size_t size = (size_t)length[0] << 24 | (size_t)length[1] << 16 | (size_t)length[2] << 8 | length[3];
        if (size > sizeof data || fread(data, 1, size, file) != size) break;
        if (once && round && (type == 'H' || (type == 'V' && memmem(data, size, "\0\0\1\x65", 4) && !(wanted && !strcmp(once, "ask"))))) { usleep(16000); continue; }
        if (made_for && type == 'V' && size > 200) {
            size = size * (size_t)kbps / (size_t)atoi(made_for);
            if (wanted && data[4] == 0x41) { data[4] = 0x65; memset(data + size, 0x55, size * 4); size *= 5; }      /* as a PS5 does when asked */
        }
        if (!began) { relay_live(); began = true; }
        if (type == 'I') relay_audio_info((uint32_t)data[0] << 24 | (uint32_t)data[1] << 16 | (uint32_t)data[2] << 8 | data[3], data[4]);
        else if (type == 'A') relay_audio(data, size);
        else { if (type == 'V' && memmem(data, size, "\0\0\1\x65", 4)) wanted = false; wanted |= relay_video(data, size); if (type == 'V') usleep(16000); }
    }
    fclose(file);
    return began ? RELAY_ENDED : RELAY_CONNECTION;
}
