/* SPDX-License-Identifier: GPL-3.0-or-later */
/* The screen for everyone. The PS5 gives its Remote Play picture to one device at a time, so the
 * helper is that device (relay_chiaki.c), inside the console, and passes the picture and sound on
 * to each friend as they came: compressed once by the PS5, never again. */
#ifndef UPVO_RELAY_H
#define UPVO_RELAY_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "vpad.h"
enum { RELAY_OFF, RELAY_STARTING, RELAY_LIVE, RELAY_FAILED };
/* Why it failed, as the apps are told. */
enum { RELAY_OK, RELAY_BUSY, RELAY_SETUP, RELAY_PASSCODE, RELAY_PAIRING, RELAY_CONNECTION, RELAY_ENDED };

/* Sends the screen over a copy of fd until the viewer leaves. id: a friend's number, 0 for an owner's device. */
int  relay_watch(int fd, int id, bool datagrams, bool hevc);
/* What the owner chose for everyone's picture: as much as any connection takes, or more. A lower
 * one is used while the connections here can't take it. */
enum { QUALITY_AUTO, QUALITY_HIGH, QUALITY_BEST, QUALITY_LEAST, QUALITIES };
int  relay_quality(void);
bool relay_choose(int quality);
/* The picture as it is now. */
void relay_picture(int *kbps, int *height, bool *hevc);
/* The picture and sound go in datagrams from this port to viewers who can take them (relay.c). */
void relay_open_port(int port, bool only_here);
void relay_drop(int id);
int  relay_viewers(void);
bool relay_watching(int id);
void relay_status(int *state, int *reason);
void relay_stop(void);
/* Starts the stream before anybody watches, so the screen is there when they do. */
void relay_warm(void);
/* Pairs with the profile in front on the TV, for a later stream. False while a stream runs. */
bool relay_prepare(void);
/* Keeps a stream that is open ready a while longer, though nobody watches it now. */
void relay_keep(void);
/* Remote Play brings a controller of its own, one of the PS5's four: this plays with it. False
 * when there is no stream to carry it. */
bool relay_pad(const vpad_state *state);
bool relay_carries(bool *starting);
/* Ends this stream and begins another, as after a change of profile. */
void relay_again(void);

/* What relay_chiaki.c (or a test's stand-in) does: runs the stream until it ends or source_stop
 * is called, giving what arrives to the functions below. Returns why it ended. */
int  source_run(void);
int  source_pair(void);                /* only pairs, with the profile in front on the TV */
void source_stop(void);
void source_pad(const vpad_state *state);
void relay_live(void);
/* What the PS5 is asked for. hevc: only where every viewer said it can show it (relay.c). */
struct relay_ask { int kbps, width, height; bool hevc; };
struct relay_ask relay_wanted(void);
double relay_pressure(void);            /* the part to report as lost, so the PS5 sends less */
/* True when somebody needs a whole picture: the source asks the PS5 for one. */
bool relay_video(const uint8_t *data, size_t size);
void relay_audio_info(uint32_t rate, uint8_t channels);
void relay_audio(const uint8_t *data, size_t size);

/* Supplied by the helper. */
void relay_log(const char *text, int code);
int  relay_lease_here(void);           /* the same, for the profile in front, to pair it */
void relay_prepared(int why);
int  relay_lease(void);                 /* takes Remote Play for the relay: RELAY_OK, or why not */
void relay_guard(bool on);          /* on while a crash would be the screen's doing */
bool relay_lease_kept(void);            /* renewed; false once the PS5 or its user ended it */
void relay_release(void);
bool relay_dropped(void);              /* the PS5 ended a stream that was working: whether to open it again */
int  relay_profile(void);              /* RELAY_OK, or why its profile can't be used now */
int  relay_pin(uint32_t *pin);          /* opens the PS5's own pairing: RELAY_OK with its PIN */
void relay_pin_done(void);
void relay_user(char identity[65], uint8_t account[8]);
void relay_keys_path(char path[300]);
void relay_way_path(char path[300]);
void relay_quality_path(char path[300]);
void relay_worked(void);               /* the stream opened */
void relay_address(char address[16]);
#endif
