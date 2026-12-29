/* SPDX-License-Identifier: GPL-3.0-or-later */
/* The helper as a Remote Play device of its own console, with Chiaki's library (../../chiaki,
 * AGPL-3.0-only with the OpenSSL exception): it pairs once by itself, connects inside the PS5
 * and hands on what it receives. Nothing is decoded here. */
#include "relay.h"
#include <netinet/in.h>
#include <chiaki/regist.h>
#include <chiaki/session.h>
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <sys/socket.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#define FPS 60

struct keys { char regist[16]; uint8_t morning[16]; };
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static ChiakiSession *session;
static bool cancelled, connected, quit, passcode, fresh_pad;
static ChiakiQuitReason quit_reason;
static int registered;      /* 0 waiting, 1 done, -1 refused */
static struct keys fresh;
static bool measure;        /* the PS5 would not stream without Chiaki's network test first */
/* When each step of a connection was reached, in milliseconds, for the log. */
static double step_from; static int steps[3];
static double clock_ms(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (double)t.tv_sec * 1e3 + (double)t.tv_nsec / 1e6; }

/* Only failures, and only plain words: never a key, a header or an address. */
static void log_line(ChiakiLogLevel level, const char *text, void *user) {
    char line[110]; size_t n = snprintf(line, sizeof line, "screen: "); int run = 0;
    (void)user;
    if (level == CHIAKI_LOG_INFO) {
        static const char *const reached[] = {"Session request successful", "Senkusha", "StreamConnection sending big"};
        for (int i = 0; i < 3; i++) if (!steps[i] && strstr(text, reached[i])) steps[i] = (int)(clock_ms() - step_from);
        return;
    }
    if (level != CHIAKI_LOG_ERROR) return;
    for (; *text && *text != '\n' && n < sizeof line - 1; text++) {
        bool digit = (*text >= '0' && *text <= '9') || (*text >= 'a' && *text <= 'f');
        run = digit ? run + 1 : 0;
        line[n++] = run > 10 ? '-' : (*text >= 'A' && *text <= 'Z') || (*text >= 'a' && *text <= 'z') || (*text >= '0' && *text <= '9') || *text == ' ' ? *text : ' ';
    }
    line[n] = 0;
    relay_log(line, 0);
}
static ChiakiLog chatter = {CHIAKI_LOG_ERROR | CHIAKI_LOG_INFO, log_line, NULL};

static bool wait_for(bool (*ready)(void), int seconds) {
    bool yes;
    pthread_mutex_lock(&lock);
    for (int i = 0; !(yes = ready()) && !cancelled && i < seconds * 10; i++) { pthread_mutex_unlock(&lock); usleep(100000); pthread_mutex_lock(&lock); }
    pthread_mutex_unlock(&lock);
    return yes;
}

/* The pairing, kept for each PS5 profile: "<identity> <regist key> <morning>" in hex. */
static bool load(const char *identity, struct keys *keys) {
    char path[300], who[65], a[33], b[33]; bool found = false;
    relay_keys_path(path);
    FILE *file = fopen(path, "r");
    if (!file) return false;
    while (!found && fscanf(file, "%64s %32s %32s", who, a, b) == 3) {
        if (strcmp(who, identity) || strlen(a) != 32 || strlen(b) != 32) continue;
        found = true;
        for (int i = 0; i < 16; i++) {
            unsigned x, y;
            if (sscanf(a + 2 * i, "%2x", &x) != 1 || sscanf(b + 2 * i, "%2x", &y) != 1) { found = false; break; }
            keys->regist[i] = (char)x; keys->morning[i] = (uint8_t)y;
        }
    }
    fclose(file);
    return found;
}
/* Every profile keeps its own pairing. keys: NULL to forget this one. */
static void store(const char *identity, const struct keys *keys) {
    char path[300], others[8][160]; int count = 0;
    char who[65], a[33], b[33];
    relay_keys_path(path);
    FILE *old = fopen(path, "r");
    while (old && count < 7 && fscanf(old, "%64s %32s %32s", who, a, b) == 3)
        if (strcmp(who, identity)) snprintf(others[count++], sizeof others[0], "%s %s %s\n", who, a, b);
    if (old) fclose(old);
    if (!keys && !count) { unlink(path); return; }
    int fd = open(path, O_WRONLY | O_CREAT | O_TRUNC | O_NOFOLLOW, 0600);
    FILE *file = fd >= 0 ? fdopen(fd, "w") : NULL;
    if (!file) { if (fd >= 0) close(fd); return; }
    if (keys) {
        fprintf(file, "%s ", identity);
        for (int i = 0; i < 16; i++) fprintf(file, "%02x", (unsigned char)keys->regist[i]);
        fputc(' ', file);
        for (int i = 0; i < 16; i++) fprintf(file, "%02x", keys->morning[i]);
        fputc('\n', file);
    }
    for (int i = 0; i < count; i++) fputs(others[i], file);
    fclose(file);
}

static void on_regist(ChiakiRegistEvent *event, void *user) {
    (void)user;
    pthread_mutex_lock(&lock);
    if (event->type == CHIAKI_REGIST_EVENT_TYPE_FINISHED_SUCCESS) {
        memcpy(fresh.regist, event->registered_host->rp_regist_key, 16);
        memcpy(fresh.morning, event->registered_host->rp_key, 16);
        registered = 1;
    } else registered = -1;
    pthread_mutex_unlock(&lock);
}
static bool regist_over(void) { return registered != 0; }
static int pair(const char *host, const char *identity, const uint8_t account[8], struct keys *keys) {
    uint32_t pin = 0;
    int why = relay_pin(&pin);
    if (why != RELAY_OK) return why;
    ChiakiRegist regist;
    ChiakiRegistInfo info = {.target = CHIAKI_TARGET_PS5_1, .host = host, .pin = pin};
    memcpy(info.psn_account_id, account, 8);
    pthread_mutex_lock(&lock); registered = 0; pthread_mutex_unlock(&lock);
    if (chiaki_regist_start(&regist, &chatter, &info, on_regist, NULL) != CHIAKI_ERR_SUCCESS) { relay_pin_done(); return RELAY_PAIRING; }
    bool over = wait_for(regist_over, 25);
    if (!over) chiaki_regist_stop(&regist);
    chiaki_regist_fini(&regist);
    relay_pin_done();
    pthread_mutex_lock(&lock); bool done = registered == 1; *keys = fresh; pthread_mutex_unlock(&lock);
    relay_log(done ? "screen: paired" : "screen: pairing refused", 0);
    if (!done) return RELAY_PAIRING;
    store(identity, keys);
    return RELAY_OK;
}

static void on_event(ChiakiEvent *event, void *user) {
    (void)user;
    if (event->type == CHIAKI_EVENT_CONNECTED) { pthread_mutex_lock(&lock); connected = fresh_pad = true; pthread_mutex_unlock(&lock); relay_live(); }
    if (event->type == CHIAKI_EVENT_LOGIN_PIN_REQUEST) { pthread_mutex_lock(&lock); passcode = true; pthread_mutex_unlock(&lock); }
    if (event->type == CHIAKI_EVENT_QUIT) { pthread_mutex_lock(&lock); quit_reason = event->quit.reason; quit = true; pthread_mutex_unlock(&lock); if (event->quit.reason_str) log_line(CHIAKI_LOG_ERROR, event->quit.reason_str, NULL); }
}
static ChiakiSession *session_in_use(void);
static bool on_video(uint8_t *data, size_t size, int32_t lost, bool recovered, void *user) { (void)lost; (void)recovered; (void)user; session_in_use()->stream_connection.congestion_control.extra = relay_pressure(); if (relay_video(data, size)) stream_connection_send_idr_request(&session_in_use()->stream_connection); return true; }
static void on_sound_format(ChiakiAudioHeader *h, void *user) { (void)user; relay_audio_info(h->rate, h->channels); }
static void on_sound(uint8_t *data, size_t size, void *user) { (void)user; relay_audio(data, size); }
static bool settled(void) { return connected || quit || passcode; }

static ChiakiSession made;
static ChiakiSession *session_in_use(void) { return &made; }
/* One connection, from start to end. */
static int stream(const char *host, const struct keys *keys, bool *began) {
    ChiakiConnectInfo info = {.ps5 = true, .host = host, .packet_loss_max = .05};
    memcpy(info.regist_key, keys->regist, 16);
    memcpy(info.morning, keys->morning, 16);
    struct relay_ask ask = relay_wanted();
    info.video_profile = (ChiakiConnectVideoProfile){.width = (unsigned)ask.width, .height = (unsigned)ask.height, .max_fps = FPS, .bitrate = (unsigned)ask.kbps, .codec = ask.hevc ? CHIAKI_CODEC_H265 : CHIAKI_CODEC_H264};
    pthread_mutex_lock(&lock); connected = quit = passcode = false; quit_reason = CHIAKI_QUIT_REASON_NONE; pthread_mutex_unlock(&lock);
    *began = false;
    if (chiaki_session_init(&made, &info, &chatter) != CHIAKI_ERR_SUCCESS) return RELAY_CONNECTION;
    made.skip_senkusha = !measure;
    step_from = clock_ms(); memset(steps, 0, sizeof steps);
    ChiakiAudioSink sink = {NULL, on_sound_format, on_sound};
    chiaki_session_set_event_cb(&made, on_event, NULL);
    chiaki_session_set_video_sample_cb(&made, on_video, NULL);
    chiaki_session_set_audio_sink(&made, &sink);
    if (chiaki_session_start(&made) != CHIAKI_ERR_SUCCESS) { chiaki_session_fini(&made); return RELAY_CONNECTION; }
    pthread_mutex_lock(&lock); session = &made; pthread_mutex_unlock(&lock);
    bool answered = wait_for(settled, measure ? 25 : 15);
    pthread_mutex_lock(&lock);
    *began = connected;
    int took = (int)(clock_ms() - step_from), asked = steps[0], signed_in = steps[1], open_way = steps[2];
    pthread_mutex_unlock(&lock);
    char line[110];
    snprintf(line, sizeof line, "screen: %s in %d ms (asked %d, signed in %d, stream %d)", *began ? "connected" : "did not connect", took, asked, signed_in, open_way);
    relay_log(line, 0);
    pthread_mutex_lock(&lock);
    while (answered && connected && !quit && !cancelled) { pthread_mutex_unlock(&lock); usleep(100000); pthread_mutex_lock(&lock); }
    pthread_mutex_unlock(&lock);
    chiaki_session_stop(&made);
    chiaki_session_join(&made);
    pthread_mutex_lock(&lock);
    session = NULL;
    int why = passcode ? RELAY_PASSCODE : *began ? RELAY_ENDED : quit_reason == CHIAKI_QUIT_REASON_SESSION_REQUEST_RP_IN_USE ? RELAY_BUSY : RELAY_CONNECTION;
    int code = quit_reason;
    pthread_mutex_unlock(&lock);
    chiaki_session_fini(&made);
    relay_log(*began ? "screen: the stream ended" : "screen: no stream", code);
    return why;
}

/* The same, where trying again helps: Remote Play still closing the last connection, or a PS5 that
 * wants the network test after all. */
static int open_stream(const char *host, const struct keys *keys, bool *began) {
    int why = stream(host, keys, began);
    for (int i = 0; why == RELAY_BUSY && i < 6 && !cancelled; i++) { usleep(1000000); why = stream(host, keys, began); }
    if (!*began && !cancelled && !measure && (quit_reason == CHIAKI_QUIT_REASON_STREAM_CONNECTION_UNKNOWN || quit_reason == CHIAKI_QUIT_REASON_STREAM_CONNECTION_REMOTE_DISCONNECTED)) {
        relay_log("screen: again, with the network test", 0);
        measure = true;
        why = stream(host, keys, began);
        if (!*began) measure = false;
    }
    return why;
}

static int16_t stick(uint8_t value) { int v = (value - 128) * 32767 / 127; return (int16_t)(v < -32767 ? -32767 : v); }
/* The controller that Remote Play itself is on the PS5. */
void source_pad(const vpad_state *pad) {
    static const uint32_t bits[][2] = {
        {VPAD_CROSS, CHIAKI_CONTROLLER_BUTTON_CROSS}, {VPAD_CIRCLE, CHIAKI_CONTROLLER_BUTTON_MOON}, {VPAD_SQUARE, CHIAKI_CONTROLLER_BUTTON_BOX},
        {VPAD_TRIANGLE, CHIAKI_CONTROLLER_BUTTON_PYRAMID}, {VPAD_LEFT, CHIAKI_CONTROLLER_BUTTON_DPAD_LEFT}, {VPAD_RIGHT, CHIAKI_CONTROLLER_BUTTON_DPAD_RIGHT},
        {VPAD_UP, CHIAKI_CONTROLLER_BUTTON_DPAD_UP}, {VPAD_DOWN, CHIAKI_CONTROLLER_BUTTON_DPAD_DOWN}, {VPAD_L1, CHIAKI_CONTROLLER_BUTTON_L1},
        {VPAD_R1, CHIAKI_CONTROLLER_BUTTON_R1}, {VPAD_L3, CHIAKI_CONTROLLER_BUTTON_L3}, {VPAD_R3, CHIAKI_CONTROLLER_BUTTON_R3},
        {VPAD_OPTIONS, CHIAKI_CONTROLLER_BUTTON_OPTIONS}, {VPAD_CREATE, CHIAKI_CONTROLLER_BUTTON_SHARE},
        {VPAD_TOUCHPAD, CHIAKI_CONTROLLER_BUTTON_TOUCHPAD}, {VPAD_PS, CHIAKI_CONTROLLER_BUTTON_PS}};
    static vpad_state sent;
    ChiakiControllerState state;
    pthread_mutex_lock(&lock);
    if (session && connected && !quit && (fresh_pad || memcmp(&sent, pad, sizeof sent))) {
        chiaki_controller_state_set_idle(&state);
        for (size_t i = 0; i < sizeof bits / sizeof *bits; i++) if (pad->buttons & bits[i][0]) state.buttons |= bits[i][1];
        state.l2_state = pad->l2; state.r2_state = pad->r2;
        state.left_x = stick(pad->lx); state.left_y = stick(pad->ly);
        state.right_x = stick(pad->rx); state.right_y = stick(pad->ry);
        chiaki_session_set_controller_state(session, &state);
        sent = *pad; fresh_pad = false;
    }
    pthread_mutex_unlock(&lock);
}

void source_stop(void) { pthread_mutex_lock(&lock); cancelled = true; pthread_mutex_unlock(&lock); }

/* Whether Remote Play listens on this address, without waiting long for it. */
static bool answers(const char *host) {
    struct sockaddr_in at = {.sin_family = AF_INET, .sin_port = htons(9295)};
    int fd = socket(AF_INET, SOCK_STREAM, 0), error = 0; socklen_t size = sizeof error;
    if (fd < 0 || inet_pton(AF_INET, host, &at.sin_addr) != 1) { if (fd >= 0) close(fd); return false; }
    fcntl(fd, F_SETFL, fcntl(fd, F_GETFL) | O_NONBLOCK);
    bool yes = !connect(fd, (struct sockaddr *)&at, sizeof at);
    if (!yes && errno == EINPROGRESS) {
        struct pollfd p = {fd, POLLOUT, 0};
        yes = poll(&p, 1, 800) == 1 && !getsockopt(fd, SOL_SOCKET, SO_ERROR, &error, &size) && !error;
    }
    close(fd);
    return yes;
}
/* Which address worked last, so the next time begins there. */
static int way(int worked) {
    char path[300]; int last = -1;
    relay_way_path(path);
    FILE *file = fopen(path, worked < 0 ? "r" : "w");
    if (!file) return -1;
    if (worked < 0) { if (fscanf(file, "%d", &last) != 1 || last < 0 || last > 1) last = -1; } else fprintf(file, "%d\n", worked);
    fclose(file);
    return last;
}

/* Only the pairing, with the profile in front on the TV. */
int source_pair(void) {
    char identity[65], outside[16]; uint8_t account[8]; struct keys keys;
    static bool ready;
    pthread_mutex_lock(&lock); cancelled = false; pthread_mutex_unlock(&lock);
    if (!ready) { if (chiaki_lib_init() != CHIAKI_ERR_SUCCESS) return RELAY_CONNECTION; ready = true; }
    relay_user(identity, account);
    if (load(identity, &keys)) return RELAY_OK;
    relay_address(outside);
    const char *const hosts[] = {"127.0.0.1", outside};
    int first = way(-1), why = RELAY_PAIRING;
    if (first < 0) first = !answers(hosts[0]) && outside[0] && answers(outside) ? 1 : 0;
    for (int n = 0; n < 2 && !cancelled; n++) {
        int i = n ? !first : first;
        if (hosts[i][0] && ((why = pair(hosts[i], identity, account, &keys)) == RELAY_OK || why == RELAY_BUSY)) break;
    }
    return why;
}

int source_run(void) {
    char identity[65], outside[16]; uint8_t account[8]; struct keys keys; bool began = false;
    static bool ready;
    pthread_mutex_lock(&lock); cancelled = false; pthread_mutex_unlock(&lock);
    if (!ready) { if (chiaki_lib_init() != CHIAKI_ERR_SUCCESS) return RELAY_CONNECTION; ready = true; }
    relay_user(identity, account);
    relay_address(outside);
    /* The console answers itself on one of these; which one is what a real PS5 decides. */
    const char *const hosts[] = {"127.0.0.1", outside};
    int last = way(-1), first = last;
    if (first < 0) first = !answers(hosts[0]) && outside[0] && answers(outside) ? 1 : 0;
    int why = RELAY_CONNECTION, reason = CHIAKI_QUIT_REASON_NONE;
    bool known = load(identity, &keys);
    /* With a pairing: the address that worked, then the other. The pairing is only given up when
     * the PS5 answered and would not take it. */
    for (int n = 0; known && n < 2 && !began && !cancelled; n++) {
        int i = n ? !first : first;
        if (!hosts[i][0]) continue;
        relay_log("screen: trying address", i + 1);
        why = open_stream(hosts[i], &keys, &began);
        if (quit_reason != CHIAKI_QUIT_REASON_NONE) reason = quit_reason;
        if (began && i != last) way(i);
        if (began || why == RELAY_PASSCODE || why == RELAY_BUSY) return cancelled && !began ? RELAY_ENDED : why;
    }
    if (!known && (why = relay_profile()) != RELAY_OK) return why;
    if (known && reason != CHIAKI_QUIT_REASON_SESSION_REQUEST_UNKNOWN && reason != CHIAKI_QUIT_REASON_CTRL_UNKNOWN && reason != CHIAKI_QUIT_REASON_SESSION_REQUEST_RP_VERSION_MISMATCH)
        return cancelled ? RELAY_ENDED : why;
    for (int n = 0; n < 2 && !began && !cancelled; n++) {
        int i = n ? !first : first;
        if (!hosts[i][0]) continue;
        relay_log("screen: pairing on address", i + 1);
        if ((why = pair(hosts[i], identity, account, &keys)) != RELAY_OK) { if (why == RELAY_BUSY || why == RELAY_SETUP) return why; continue; }
        why = open_stream(hosts[i], &keys, &began);
        if (began && i != last) way(i);
        if (why == RELAY_PASSCODE || why == RELAY_BUSY) break;
    }
    return cancelled && !began ? RELAY_ENDED : why;
}
