/* SPDX-License-Identifier: GPL-3.0-or-later */
/* Friends: people who ask to join this PS5. Each one waits until someone here, or a trusted
 * computer, lets them in, and then plays with a virtual controller of their own (vpad.h).
 * What a friend may use is decided here, on the PS5, and never by the friend's app. */
#ifndef UPVO_ROOM_H
#define UPVO_ROOM_H
#include <stdbool.h>
#include <stddef.h>
#define ROOM_GUESTS 3   /* playing at once: with the owner, the PS5's four players */
#define ROOM_PEOPLE 6   /* those and the ones still waiting */
#define ROOM_NAME 24    /* characters in a name */
enum { ROOM_PAD = 1, ROOM_KEYS = 2, ROOM_MOUSE = 4, ROOM_ALL = 7 };
enum { ROOM_FREE, ROOM_WAITING, ROOM_IN };
enum { ROOM_MAKING, ROOM_LIVE, ROOM_FAILED };
struct room_person { int id, state, allowed, pad, step; bool here; char name[ROOM_NAME * 4 + 1]; };

/* name is as sent: percent-encoded UTF-8. The new person's id, 0 for a bad name, -1 when full,
 * -2 when this name was refused moments ago. */
int room_ask(const char *name, char ticket[65], struct room_person *who);
/* The person with this ticket. False when it was refused, removed or never given. */
bool room_ticket(const char *ticket, struct room_person *who, bool polling);
bool room_inside(int id);
int room_list(struct room_person people[ROOM_PEOPLE]);
/* 0, or -1 when there is no such person, or no place left for one more. */
int room_allow(int id);
int room_remove(int id);
void room_leave(const char *ticket);
int room_permit(int id, int allowed);
/* An owner's own device: first in line for the controller Remote Play brings. */
void room_own(int id);
/* Takes over a copy of fd: the friend's controller, until they leave. */
int room_play(int fd, const char *ticket);
/* Four times a second: forgets who went away. */
void room_tick(void);
/* Removes every controller. */
void room_stop(void);
/* Supplied by the helper: the controller Remote Play brings with the screen, one of the PS5's four.
 * False when there is none now; starting says one may come. */
bool room_carrier(bool *starting);
bool room_carry(const void *state);
/* Supplied by the helper: a line for its log, without names. */
void room_log(const char *what, int id, int step, int code);
#endif
