/* SPDX-License-Identifier: GPL-3.0-or-later */
/* Fixture only: never linked into the PS5 payload. A Remote Play picture read from the file
 * "screen" in the test's folder: records of a type (H, V, I or A), a 32-bit length and content, in
 * a circle, at 60 a second. Without the file it can't connect. */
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
int source_run(void) {
    char path[1024]; uint32_t pin = 0; char identity[65], who[65], keys[300]; uint8_t account[8]; bool paired = false;
    stop = false;
    relay_user(identity, account); relay_keys_path(keys);
    FILE *saved = fopen(keys, "r");
    while (saved && !paired && fscanf(saved, "%64s %*s %*s", who) == 1) paired = !strcmp(who, identity);
    if (saved) fclose(saved);
    if (!paired) {
        int why = relay_profile(); if (why) return why;
        if ((why = relay_pin(&pin))) return why;
        if (!pin) return RELAY_PAIRING;
        relay_pin_done();
        if ((saved = fopen(keys, "a"))) { fprintf(saved, "%s 0 0\n", identity); fclose(saved); }
    }
    snprintf(path, sizeof path, "%s/screen", getenv("SF_TEST_ROOT"));
    FILE *file = fopen(path, "rb");
    if (!file) return RELAY_CONNECTION;
    static uint8_t data[1 << 20]; bool began = false;
    char cut[1040]; snprintf(cut, sizeof cut, "%s-cut", path);
    while (!stop) {
        if (!access(cut, F_OK)) { unlink(cut); break; }          /* as when the PS5 ends it */
        int type = fgetc(file); uint8_t length[4];
        if (type == EOF) { rewind(file); if (!began) break; continue; }
        if (fread(length, 1, 4, file) != 4) break;
        size_t size = (size_t)length[0] << 24 | (size_t)length[1] << 16 | (size_t)length[2] << 8 | length[3];
        if (size > sizeof data || fread(data, 1, size, file) != size) break;
        if (!began) { relay_live(); began = true; }
        if (type == 'I') relay_audio_info((uint32_t)data[0] << 24 | (uint32_t)data[1] << 16 | (uint32_t)data[2] << 8 | data[3], data[4]);
        else if (type == 'A') relay_audio(data, size);
        else { relay_video(data, size); if (type == 'V') usleep(16000); }
    }
    fclose(file);
    return began ? RELAY_ENDED : RELAY_CONNECTION;
}
