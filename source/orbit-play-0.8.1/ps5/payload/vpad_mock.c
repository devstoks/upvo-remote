/* SPDX-License-Identifier: GPL-3.0-or-later */
/* Fixture only: never linked into the PS5 payload. Virtual controllers that write down what
 * they were given: pad-<slot> holds "live buttons lx ly rx ry l2 r2". */
#include "vpad.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static int live[VPAD_MAX]; static vpad_state last[VPAD_MAX];
static void note(int slot) {
    const char *root = getenv("SF_TEST_ROOT"); char path[1024], temporary[1040];
    if (!root) return;
    snprintf(path, sizeof path, "%s/pad-%d", root, slot); snprintf(temporary, sizeof temporary, "%s.new", path);
    FILE *f = fopen(temporary, "w"); if (!f) return;
    const vpad_state *s = &last[slot];
    fprintf(f, "%d %x %d %d %d %d %d %d", live[slot], s->buttons, s->lx, s->ly, s->rx, s->ry, s->l2, s->r2);
    fclose(f); rename(temporary, path);
}
int vpad_start(vpad_result *r) { memset(r, 0, sizeof *r); return 0; }
int vpad_add(int slot, int32_t user, vpad_result *r) {
    memset(r, 0, sizeof *r);
    if (user != VPAD_NO_USER || live[slot] || getenv("SF_TEST_PAD_FAIL")) { r->step = VPAD_NOT_FOUND; return -1; }
    live[slot] = 1; last[slot] = (vpad_state){0, 128, 128, 128, 128, 0, 0}; note(slot); return 0;
}
int vpad_live(int slot) { return live[slot]; }
int vpad_feed(int slot, const vpad_state *s) { if (memcmp(&last[slot], s, sizeof *s)) { last[slot] = *s; note(slot); } return 0; }
void vpad_remove(int slot) { live[slot] = 0; note(slot); }
void vpad_stop(void) { for (int i = 0; i < VPAD_MAX; i++) if (live[i]) vpad_remove(i); }
