/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "platform.h"
#include "version.h"
#include "preparation.h"
#include "live.h"
#include "link.h"
#include "games.h"
#include "room.h"
#include "relay.h"
#include "web.h"
#include <arpa/inet.h>
#include <ctype.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <poll.h>
#include <pthread.h>
#include <signal.h>
#include <ucontext.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/socket.h>
#include <time.h>
#include <sys/stat.h>
#include <unistd.h>

/* Pages and notifications in the PS5's language. The tables come from ../i18n (web.h): the
 * English text is the key, and a phrase without a translation stays English. Pages follow the
 * browser's Accept-Language; notifications follow the system language. */
static int notify_lang;
static const char *translate(int lang, const char *english) {
    if (lang <= 0 || lang >= SF_LANGUAGES) return english;
    for (int i = 0; i < SF_PHRASES; i++)
        if (!strcmp(sf_phrases[i], english)) return sf_phrase_table[lang][i] ? sf_phrase_table[lang][i] : english;
    return english;
}
#define T(text) translate(lang, text)
#define N_(text) text              /* translated where it is shown */
/* A phrase with its one {name} filled in. */
static void fill(char *out, size_t cap, const char *phrase, const char *name, const char *value) {
    const char *at = strstr(phrase, name);
    if (!at) { snprintf(out, cap, "%s", phrase); return; }
    snprintf(out, cap, "%.*s%s%s", (int)(at - phrase), phrase, value, at + strlen(name));
}
/* The catalogue for a language tag such as de-AT, or for the first entry of an
 * Accept-Language list: Portuguese is Brazilian unless it names another country, Chinese is
 * Traditional for Taiwan, Hong Kong and Macau, any Norwegian is Bokmål. English otherwise. */
static int language_index(const char *tag) {
    char want[16] = {0}, base[8] = {0};
    size_t n = 0;
    for (; tag[n] && tag[n] != ',' && tag[n] != ';' && tag[n] != ' ' && n + 1 < sizeof want; n++)
        want[n] = tag[n] == '_' ? '-' : (char)tolower((unsigned char)tag[n]);
    size_t length = strcspn(want, "-");
    if (!length || length >= sizeof base) return 0;
    memcpy(base, want, length);
    const char *code = base;
    if (!strcmp(base, "pt")) code = !want[length] || strstr(want, "-br") ? "pt-BR" : "pt-PT";
    else if (!strcmp(base, "zh")) code = strstr(want, "hant") || strstr(want, "-tw") || strstr(want, "-hk") || strstr(want, "-mo") ? "zh-Hant" : "zh-Hans";
    else if (!strcmp(base, "no") || !strcmp(base, "nn")) code = "nb";
    for (int i = 0; i < SF_LANGUAGES; i++)
        if (!strcmp(sf_language_codes[i], code)) return i;
    return 0;
}

#ifndef SF_PORT
#define SF_PORT 34179
#endif
#ifndef SF_LIVE_TTL
#define SF_LIVE_TTL 45
#endif
/* The trust code and the token it unlocks last until the helper stops or its computers are
 * forgotten on the console page. The code is read on other threads too: copy it with current_code. */
static char trust_code[7], token[65];
static pthread_mutex_t code_lock = PTHREAD_MUTEX_INITIALIZER;
static int attempts;
static time_t attempt_window;
static pthread_mutex_t pair_lock = PTHREAD_MUTEX_INITIALIZER;
static volatile sig_atomic_t stopping;
static struct { bool active, repaired; char proof[65]; struct sf_user user; double until,check_at,started; int guest; } live_session;
/* In place of a friend's number: the helper itself, taking the picture for everyone (relay.h). */
#define RELAY (-1)
static double monotonic_seconds(void) {struct timespec t;clock_gettime(CLOCK_MONOTONIC,&t);return t.tv_sec+t.tv_nsec/1e9;}
static bool same_identity(const struct sf_user *a,const struct sf_user *b) {return a->id==b->id&&a->slot==b->slot&&a->account==b->account;}
static void stop_signal(int sig) {(void)sig;stopping=1;}
static void random_hex(char out[65]) {
    unsigned char random[32]; arc4random_buf(random, sizeof random);
    for (size_t i = 0; i < sizeof random; i++) snprintf(out + 2*i, 3, "%02x", random[i]);
}
static void current_code(char out[7]) {
    pthread_mutex_lock(&code_lock); memcpy(out, trust_code, 7); pthread_mutex_unlock(&code_lock);
}
static void new_code(void) {
    char code[7]; snprintf(code, sizeof code, "%06u", arc4random_uniform(1000000));
    pthread_mutex_lock(&code_lock); memcpy(trust_code, code, 7); pthread_mutex_unlock(&code_lock);
    random_hex(token);
}
/* The helper's own folder; Orbit Link's folder is inside it. */
static void helper_folder(char dir[256]) {
    sf_link_directory(dir);
    char *slash = strrchr(dir, '/'); if (slash) *slash = 0;
}
/* A short log of what the helper did and why, so a failed stream can be explained
 * afterwards: helper.log in the helper's folder, with the file before it kept as
 * helper.log.1, about 64 KiB in total. Every line is fixed text with numbers: never a
 * trust code, key, address, name or account ID. The trusted computer reads it for its
 * diagnostics file (GET /v1/log). */
#ifndef SF_LOG_LIMIT
#define SF_LOG_LIMIT 32768
#endif
/* Names an unofficial build in the log and notifications only. SF_VERSION stays the
 * release's: the computer app refuses a helper whose version is not its own. */
#ifndef SF_BUILD
#define SF_BUILD ""
#endif
static pthread_mutex_t log_lock = PTHREAD_MUTEX_INITIALIZER;
static void log_paths(char path[300], char old[304]) {
    char dir[256]; helper_folder(dir);
    snprintf(path, 300, "%s/helper.log", dir);
    snprintf(old, 304, "%s.1", path);
}
static void helper_log(const char *format, ...) {
    char path[300], old[304], line[256];
    log_paths(path, old);
    va_list args; va_start(args, format);
    int n = snprintf(line, sizeof line - 1, "[%ld] ", (long)time(NULL));
    if (n > 0 && (size_t)n < sizeof line - 1) vsnprintf(line + n, sizeof line - 1 - (size_t)n, format, args);
    va_end(args);
    size_t length = strlen(line); line[length++] = '\n';
    pthread_mutex_lock(&log_lock);
    struct stat st; if (!lstat(path, &st) && st.st_size > SF_LOG_LIMIT) rename(path, old);
    int fd = open(path, O_WRONLY|O_CREAT|O_APPEND|O_NOFOLLOW, 0600);
    if (fd >= 0) { if (write(fd, line, length) < 0) {} close(fd); }
    pthread_mutex_unlock(&log_lock);
}
static struct {
    bool running, cancel;
    int state; /* 0 idle, 1 initializing, 2 ready, 3 complete, 4 failed, 5 expired, 6 cancelled */
    int error;
    uint32_t pin;
    struct sf_user user;
    int guest; /* the friend it is for, 0 for a trusted computer */
} pairing;

static int send_all(int fd, const void *data, size_t size) {
    const char *p = data;
    while (size) {
        ssize_t n = send(fd, p, size, 0);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) return -1;
        p += n; size -= (size_t)n;
    }
    return 0;
}
static void response_data(int fd, int status, const char *type, const void *body, size_t size) {
    char header[768];
    int n = snprintf(header, sizeof header,
        "HTTP/1.1 %d Response\r\nContent-Type: %s\r\nContent-Length: %zu\r\n"
        "Connection: close\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\n"
        "Content-Security-Policy: default-src 'none'; img-src 'self'; font-src 'self'; style-src 'self'; script-src 'self'; connect-src 'self'; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'self'\r\n\r\n",
        status, type, size);
    if (!send_all(fd, header, (size_t)n)) send_all(fd, body, size);
}
static void response(int fd, int status, const char *type, const char *body) {
    response_data(fd, status, type, body, strlen(body));
}
static void error_response(int fd, int status, const char *code) {
    char body[128]; snprintf(body, sizeof body, "{\"code\":\"%s\"}", code);
    response(fd, status, "application/json", body);
}
/* The log for a trusted computer: the older file, then the current one. */
static void log_response(int fd) {
    char path[300], old[304];
    log_paths(path, old);
    size_t cap = 2 * (SF_LOG_LIMIT + 512), used = 0;
    char *raw = malloc(cap), *body = malloc(2 * cap + 16);
    if (!raw || !body) { free(raw); free(body); error_response(fd, 500, "log"); return; }
    const char *files[] = {old, path};
    pthread_mutex_lock(&log_lock);
    for (int i = 0; i < 2; i++) {
        int file = open(files[i], O_RDONLY|O_NOFOLLOW);
        if (file < 0) continue;
        ssize_t n;
        while (used < cap && (n = read(file, raw + used, cap - used)) > 0) used += (size_t)n;
        close(file);
    }
    pthread_mutex_unlock(&log_lock);
    size_t size = 8; memcpy(body, "{\"log\":\"", size);
    for (size_t i = 0; i < used; i++) {
        unsigned char c = (unsigned char)raw[i];
        if (c == '\n') { body[size++] = '\\'; body[size++] = 'n'; }
        else if (c >= 32 && c < 127 && c != '"' && c != '\\') body[size++] = (char)c;
    }
    memcpy(body + size, "\"}", 2); size += 2;
    response_data(fd, 200, "application/json", body, size);
    free(raw); free(body);
}
static bool equal(const char *a, const char *b) {
    size_t n = strlen(a); if (n != strlen(b)) return false;
    unsigned char diff = 0;
    for (size_t i = 0; i < n; i++) diff |= (unsigned char)a[i] ^ (unsigned char)b[i];
    return diff == 0;
}
static void base64(uint64_t id, char out[13]) {
    const char *table = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    unsigned char bytes[9] = {0};
    for (int i = 0; i < 8; i++) bytes[i] = (unsigned char)(id >> (8 * i));
    for (int i = 0, j = 0; i < 9; i += 3) {
        unsigned v = (unsigned)bytes[i] << 16 | (unsigned)bytes[i+1] << 8 | bytes[i+2];
        out[j++] = table[(v >> 18) & 63]; out[j++] = table[(v >> 12) & 63];
        out[j++] = table[(v >> 6) & 63]; out[j++] = table[v & 63];
    }
    out[11] = '='; out[12] = 0;
}
static void user_json(const struct sf_user *u, char *out, size_t cap) {
    char name[400], id[13]; size_t n = 0;
    for (size_t i = 0; u->name[i] && i < sizeof u->name; i++) {
        unsigned char c = (unsigned char)u->name[i];
        if (c == '"' || c == '\\' || c < 32)
            n += (size_t)snprintf(name+n, sizeof name-n, "\\u%04x", c);
        else name[n++] = (char)c;
    }
    name[n] = 0; base64(u->account, id);
    snprintf(out, cap, "\"user\":\"%s\",\"user_id\":%d,\"account_id\":\"%s\","
             "\"activated\":%s,\"remote_play_enabled\":%s", name, u->id, id,
             u->account ? "true" : "false", u->enabled ? "true" : "false");
}
static bool pair_cancelled(void) {
    pthread_mutex_lock(&pair_lock);
    bool cancelled=pairing.cancel;
    pthread_mutex_unlock(&pair_lock);
    return cancelled;
}
static bool pair_user_matches(void) {
    struct sf_user current;
    return !sf_user(&current) && current.id==pairing.user.id &&
        current.slot==pairing.user.slot && current.account==pairing.user.account;
}
/* The PS5's own default stack is small. */
static int roomy_thread(pthread_t *thread, void *(*work)(void *)) {
    pthread_attr_t attributes; int e = pthread_attr_init(&attributes);
    if (e) return e;
    pthread_attr_setstacksize(&attributes, 1 << 19);
    e = pthread_create(thread, &attributes, work, NULL);
    pthread_attr_destroy(&attributes);
    return e;
}
static void *pair_worker(void *unused) {
    (void)unused;
    int result = sf_pair_init();
    uint32_t pin = 0;
    bool generated=false;
    if (!result && !pair_cancelled()) {
        if(!pair_user_matches())result=-ESTALE;
        else {
            sf_pair_cancel();
            if(!pair_cancelled()) {
                result=sf_pair_generate(&pin);
                generated=!result;
                if(!result && !pair_user_matches())result=-ESTALE;
            }
        }
    }
    pthread_mutex_lock(&pair_lock);
    pairing.error = result;
    pairing.pin = pin;
    pairing.state = result ? 4 : pairing.cancel ? 6 : 2;
    pthread_mutex_unlock(&pair_lock);
    time_t until = time(NULL) + 120;
    while (!result && generated && time(NULL) < until) {
        if(pair_cancelled())break;
        int state = 0, code = 0;
        if (!pair_user_matches()) {
            result = -ESTALE;
        } else {
            result = sf_pair_confirm(&state, &code);
            if (!result && state == 2) {
                if(!pair_user_matches()){result=-ESTALE;break;}
                if(pair_cancelled())break;
                pthread_mutex_lock(&pair_lock); pairing.state = 3; pthread_mutex_unlock(&pair_lock);
                { int lang = notify_lang; sf_notify(T("Upvo remote: device paired locally.")); } break;
            }
            if (!result && (state == 3 || state == 4)) result = code ? code : -EIO;
        }
        if (result) break;
        usleep(200000);
    }
    if(generated)sf_pair_cancel();
    pthread_mutex_lock(&pair_lock);
    int restore=sf_live_end();
    if(restore){result=restore;pairing.state=4;pairing.error=restore;}
    if (pairing.state != 3) { pairing.state = result ? 4 : pairing.cancel ? 6 : 5; pairing.error = result; }
    helper_log("pairing %s (code %d)", pairing.state == 3 ? "finished" : pairing.state == 6 ? "cancelled" :
               pairing.state == 5 ? "ran out of time" : "failed", pairing.error);
    pairing.running = false;
    pthread_mutex_unlock(&pair_lock);
    return NULL;
}
/* The whole live repair covers only the verified 13.60 layout; other firmware
 * gets the Remote Play permission alone. When neither can be done, it stops
 * with nothing left changed and pairing or playback continues with the
 * console's own account state. */
static int live_acquire(const struct sf_user *user, bool *repaired) {
    int e=sf_live_begin(user);
    if(e==-ENOTSUP && !sf_live_pending()) { *repaired=false; return 0; }
    *repaired=!e;
    return e;
}
/* What a pairing or session answer says about it. */
static const char *live_fields(bool repaired) {
    return !repaired ? "\"live_repair\":false" : sf_live_mode()==2 ? "\"live_repair\":true,\"live_mode\":\"permission\""
                                                                    : "\"live_repair\":true,\"live_mode\":\"full\"";
}
static const char *live_words(void) {return sf_live_mode()==2?"Remote Play permission on, the rest as the PS5 has it":"live repair on";}
static void live_tick(void) {
    pthread_mutex_lock(&pair_lock);
    double now=monotonic_seconds();
    if(live_session.active&&now>=live_session.check_at) {
        live_session.check_at=now+1;
        struct sf_user user;
        bool silent=now>=live_session.until,removed=live_session.guest>0&&!room_inside(live_session.guest);
        /* The screen for everyone stays with its own profile, whoever is in front on the TV; the
         * stream itself says when the PS5 ends it. */
        if(live_session.guest==RELAY) {
            static int front;
            struct sf_user seen;
            if(!sf_user(&seen)&&seen.slot!=front){front=seen.slot;helper_log("screen: profile %d is in front on the PS5, the screen uses profile %d",front,live_session.user.slot);}
        }
        if(silent||removed||(live_session.guest!=RELAY&&(sf_logged_in_user(live_session.user.id,&user)||
           !same_identity(&user,&live_session.user)||!user.enabled))) {
            live_session.active=false;live_session.until=0;
            int e=sf_live_end();
            helper_log("stream ended after %d s: %s%s",(int)(now-live_session.started),
                       removed?"its friend was removed":silent?"the computer stopped answering":"its user logged out or turned Remote Play off",
                       e?" (settings not restored)":"");
        }
    }
    if(pairing.running&&pairing.guest>0&&!room_inside(pairing.guest))pairing.cancel=true;
    /* Away from home, a stream lasts as long as the helper allows it and no longer. */
    orbit_link_remote_play((live_session.active&&live_session.guest!=RELAY)||(pairing.running&&pairing.guest!=RELAY));
    pthread_mutex_unlock(&pair_lock);
}
struct request {
    char method[8], path[64], authorization[96], code[16], host[80], proof[65], origin_value[80];
    char link_server[160], link_code[32], link_network[48], guest_name[ROOM_NAME*12+1], picture[16], video[16];
    bool client, origin;
    int lang;
};
/* Bound both total bytes and elapsed time, reject ambiguous framing and duplicate fields. */
static int read_request(int fd, struct request *r) {
    char input[4096] = {0}; size_t used = 0;
    time_t deadline = time(NULL) + 4;
    while (!strstr(input, "\r\n\r\n")) {
        struct pollfd p = {.fd=fd, .events=POLLIN};
        if (time(NULL) >= deadline || poll(&p, 1, 250) < 0) return -1;
        if (!(p.revents & POLLIN)) continue;
        ssize_t n = recv(fd, input + used, sizeof input - used - 1, 0);
        if (n <= 0 || memchr(input + used, 0, (size_t)n)) return -1;
        used += (size_t)n; input[used] = 0;
        if (used == sizeof input - 1) return -1;
    }
    char *end = strstr(input, "\r\n\r\n");
    if (end + 4 != input + used) return -1;
    char *line_end = strstr(input, "\r\n"); *line_end = 0;
    char version[16], extra;
    if (sscanf(input, "%7s %63s %15s %c", r->method, r->path, version, &extra) != 3 || strcmp(version,"HTTP/1.1")) return -1;
    unsigned seen = 0;
    for (char *line = line_end + 2; line < end; line = line_end + 2) {
        line_end = strstr(line, "\r\n"); if (!line_end) return -1;
        *line_end = 0;
        char *colon = strchr(line, ':'); if (!colon || line[0] == ' ' || line[0] == '\t') return -1;
        *colon = 0; char *value = colon + 1;
        while (*value == ' ' || *value == '\t') value++;
        if (!strcasecmp(line,"Origin")) { r->origin = true; snprintf(r->origin_value, sizeof r->origin_value, "%s", value); }
        if (!strcasecmp(line,"Transfer-Encoding")) return -1;
        if (!strcasecmp(line,"Accept-Language")) r->lang = language_index(value);
        unsigned bit = 0; char *destination = NULL; size_t size = 0;
        if (!strcasecmp(line,"Authorization")) { bit=1; destination=r->authorization; size=sizeof r->authorization; }
        if (!strcasecmp(line,"X-Orbit-Play-Code")) { bit=2; destination=r->code; size=sizeof r->code; }
        if (!strcasecmp(line,"X-Orbit-Play-Client")) { bit=4; r->client=!strcmp(value,"1"); }
        if (!strcasecmp(line,"Content-Length")) { bit=8; if (strcmp(value,"0")) return -1; }
        if (!strcasecmp(line,"Host")) { bit=16; destination=r->host; size=sizeof r->host; }
        if (!strcasecmp(line,"X-Orbit-Play-Review")) { bit=32; destination=r->proof; size=sizeof r->proof; }
        if (!strcasecmp(line,"X-Orbit-Play-Link-Server")) { bit=64; destination=r->link_server; size=sizeof r->link_server; }
        if (!strcasecmp(line,"X-Orbit-Play-Link-Code")) { bit=128; destination=r->link_code; size=sizeof r->link_code; }
        if (!strcasecmp(line,"X-Orbit-Play-Link-Network")) { bit=256; destination=r->link_network; size=sizeof r->link_network; }
        if (!strcasecmp(line,"X-Upvo-Name")) { bit=512; destination=r->guest_name; size=sizeof r->guest_name; }
        if (!strcasecmp(line,"X-Upvo-Picture")) { bit=1024; destination=r->picture; size=sizeof r->picture; }
        if (!strcasecmp(line,"X-Upvo-Video")) { bit=2048; destination=r->video; size=sizeof r->video; }
        if (bit && (seen & bit)) return -1;
        seen |= bit;
        if (destination) { if (strlen(value) >= size) return -1; strcpy(destination,value); }
    }
    return 0;
}
/* Orbit Link: play away from home. Network setup changes only on request of the trusted computer. */
static pthread_mutex_t link_lock = PTHREAD_MUTEX_INITIALIZER;
static int link_jobs;
struct link_job { int fd; int lang; char action[16]; char server[160], code[32], network[48]; };
void orbit_link_notify(const char *message) { sf_notify(message); }
static bool link_saved(void) {
    char dir[256], path[300]; struct stat st;
    sf_link_directory(dir); snprintf(path,sizeof path,"%s/orbit-link.json",dir);
    return !stat(path,&st);
}
/* Saved keys outlive the helper, which a trust code and its token do not. Eight of each kind
 * are kept, the newest ones:
 *  - a home key for each computer trusted with the trust code, so it needs no new code after
 *    the helper or the PS5 restarts; it opens the helper on the home network only;
 *  - an away key for each computer that set up play away from home (the trust code can't be
 *    read from there); it opens the helper only on connections that come through Orbit Link.
 * The console page's Trusted computers forgets them all. */
#define SAVED_KEYS 8
struct key_store { const char *file; bool link_folder; int count; /* -1: not read yet */ char keys[SAVED_KEYS][65]; };
static pthread_mutex_t keys_lock = PTHREAD_MUTEX_INITIALIZER;
static struct key_store home_keys = {.file="home-keys", .count=-1};
static struct key_store away_keys = {.file="away-keys", .link_folder=true, .count=-1};
static void keys_folder(const struct key_store *store, char dir[256]) {
    if (store->link_folder) sf_link_directory(dir); else helper_folder(dir);
}
static void keys_path(const struct key_store *store, char path[300]) {
    char dir[256]; keys_folder(store,dir); snprintf(path,300,"%s/%s",dir,store->file);
}
static bool hex64(const char *text) {
    if (strlen(text) != 64) return false;
    for (const char *c = text; *c; c++) if (!strchr("0123456789abcdef", *c)) return false;
    return true;
}
static void keys_read_locked(struct key_store *store) {
    if (store->count >= 0) return;
    store->count = 0;
    char path[300]; keys_path(store, path);
    FILE *file = fopen(path, "r"); if (!file) return;
    char line[80];
    while (store->count < SAVED_KEYS && fgets(line, sizeof line, file)) {
        line[strcspn(line, "\r\n")] = 0;
        if (hex64(line)) snprintf(store->keys[store->count++], 65, "%s", line);
    }
    fclose(file);
}
static int keys_write_locked(const struct key_store *store) {
    char dir[256], path[300], temporary[310]; keys_path(store, path); snprintf(temporary,sizeof temporary,"%s.new",path);
    keys_folder(store, dir);
    if (mkdir(dir, 0700) && errno != EEXIST) return -1;
    int fd = open(temporary, O_WRONLY|O_CREAT|O_TRUNC|O_NOFOLLOW, 0600); if (fd < 0) return -1;
    int e = 0;
    for (int i = 0; i < store->count && !e; i++) {
        char line[65]; memcpy(line, store->keys[i], 64); line[64] = '\n';
        if (write(fd, line, sizeof line) != (ssize_t)sizeof line) e = -1;
    }
    if (!e) e = fsync(fd);
    close(fd);
    if (!e) e = rename(temporary, path);
    if (e) unlink(temporary);
    return e;
}
static bool keys_trusted(struct key_store *store, const char *authorization) {
    if (strncmp(authorization, "Bearer ", 7) || !hex64(authorization + 7)) return false;
    pthread_mutex_lock(&keys_lock); keys_read_locked(store);
    bool found = false;
    for (int i = 0; i < store->count; i++) found |= equal(authorization + 7, store->keys[i]);
    pthread_mutex_unlock(&keys_lock);
    return found;
}
/* The newest keys are kept; the computer with the oldest is trusted with the code again. */
static int keys_issue(struct key_store *store, char key[65]) {
    random_hex(key);
    pthread_mutex_lock(&keys_lock); keys_read_locked(store);
    if (store->count == SAVED_KEYS) { memmove(store->keys[0], store->keys[1], sizeof store->keys[0] * (SAVED_KEYS - 1)); store->count--; }
    snprintf(store->keys[store->count++], 65, "%s", key);
    int e = keys_write_locked(store);
    /* A key that could not be saved must not work until the next restart only. */
    if (e) store->count--;
    pthread_mutex_unlock(&keys_lock);
    return e;
}
/* One computer's own key, by its request. */
static int keys_remove(struct key_store *store, const char *key) {
    pthread_mutex_lock(&keys_lock); keys_read_locked(store);
    int kept = 0;
    for (int i = 0; i < store->count; i++)
        if (!equal(key, store->keys[i])) { if (kept != i) memcpy(store->keys[kept], store->keys[i], sizeof store->keys[0]); kept++; }
    store->count = kept;
    int e = keys_write_locked(store);
    pthread_mutex_unlock(&keys_lock);
    return e;
}
static int keys_count(struct key_store *store) {
    pthread_mutex_lock(&keys_lock); keys_read_locked(store);
    int count = store->count;
    pthread_mutex_unlock(&keys_lock);
    return count;
}
/* Forgets every key. A file that can't be removed is emptied, so no key returns at the next start. */
static int keys_clear(struct key_store *store) {
    char path[300]; keys_path(store, path);
    pthread_mutex_lock(&keys_lock);
    store->count = 0;
    int e = unlink(path) && errno != ENOENT ? keys_write_locked(store) : 0;
    pthread_mutex_unlock(&keys_lock);
    return e;
}
/* Boot guard: a marker exists while Orbit Link is starting. If the helper ends
 * before the marker clears (30 seconds later), the next start leaves Orbit Link
 * off instead of ending again, and says so. */
static double link_guard_until;
static void link_marker(char path[300]) { char dir[256]; sf_link_directory(dir); snprintf(path,300,"%s/starting",dir); }
static void link_guard_begin(void) {
    char dir[256], path[300]; sf_link_directory(dir); link_marker(path);
    if (mkdir(dir, 0700) && errno != EEXIST) return;
    int fd = open(path, O_WRONLY|O_CREAT|O_TRUNC, 0600); if (fd >= 0) close(fd);
    pthread_mutex_lock(&link_lock); link_guard_until = monotonic_seconds() + 30; pthread_mutex_unlock(&link_lock);
}
static void link_guard_tick(void) {
    pthread_mutex_lock(&link_lock);
    bool done = link_guard_until && monotonic_seconds() >= link_guard_until;
    if (done) link_guard_until = 0;
    pthread_mutex_unlock(&link_lock);
    if (done) { char path[300]; link_marker(path); unlink(path); }
}
static char *link_call(const struct link_job *job) {
    char dir[256]; sf_link_directory(dir);
    if (orbit_link_start(dir)) return NULL;
    const char *fields[8]; size_t pairs = 0;
#define LINK_FIELD(name, value) do { fields[2*pairs] = (name); fields[2*pairs+1] = (value); pairs++; } while (0)
    if (!strcmp(job->action,"setup")) {
        if (job->server[0]) LINK_FIELD("server", job->server); else LINK_FIELD("server_choice", "public");
        if (job->code[0]) { LINK_FIELD("mode", "join"); LINK_FIELD("code", job->code); }
        else { LINK_FIELD("mode", "create"); LINK_FIELD("create", job->network[0] ? job->network : "Home"); }
    }
#undef LINK_FIELD
    if (!strcmp(job->action,"setup") || !strcmp(job->action,"restart")) link_guard_begin();
    return orbit_link_call(job->action, fields, pairs);
}
static void link_reply(int fd, char *answer) {
    if (!answer) { error_response(fd,503,"link_unavailable"); return; }
    response(fd, strstr(answer,"\"ok\":false") ? 409 : 200, "application/json", answer);
    orbit_link_free(answer);
}
static void away_code(char *out, size_t cap, int lang);
static void away_page(int fd, int lang, const char *away);
static void code_worker(int lang);
/* Setup and invitations wait for the Orbit Link server; keep the helper answering meanwhile. */
static void *link_worker(void *argument) {
    struct link_job *job = argument;
    if (!strcmp(job->action,"away")) {
        /* The console page's Get a code: it may set up Orbit Link and waits for an invitation. */
        char away[2048]; away_code(away,sizeof away,job->lang);
        away_page(job->fd,job->lang,away);
    } else if (!strcmp(job->action,"code")) {
        code_worker(job->lang);
    } else {
        char *answer = link_call(job);
        /* Leaving the network also ends every computer's access from away. */
        if (answer && !strcmp(job->action,"leave") && !strstr(answer,"\"ok\":false")) keys_clear(&away_keys);
        link_reply(job->fd, answer);
    }
    close(job->fd); free(job);
    pthread_mutex_lock(&link_lock); link_jobs--; pthread_mutex_unlock(&link_lock);
    return NULL;
}
static bool link_start(int fd, struct link_job *job);
static bool link_code_field(const char *json, char *out, size_t cap);
static void link_route(int fd, const struct request *r, bool away_auth) {
    if (!strcmp(r->path,"/v1/link") && !strcmp(r->method,"GET")) {
        struct link_job job = {.fd=fd, .action="status"};
        link_reply(fd, link_call(&job)); return;
    }
    const char *action = r->path + strlen("/v1/link/");
    if (!strcmp(action,"key")) {
        if (strcmp(r->method,"POST")) { error_response(fd,405,"method"); return; }
        /* Only for a computer trusted at home or with the trust code: an away key alone
         * must not mint more, or one computer could push out the others. */
        if (away_auth) { error_response(fd,403,"link_home"); return; }
        char key[65], body[96];
        if (keys_issue(&away_keys,key)) { error_response(fd,500,"link_key"); return; }
        snprintf(body,sizeof body,"{\"key\":\"%s\"}",key);
        response(fd,200,"application/json",body); return;
    }
    if (strcmp(action,"setup") && strcmp(action,"invite") && strcmp(action,"leave") && strcmp(action,"restart")) {
        error_response(fd,404,"route"); return;
    }
    if (strcmp(r->method,"POST")) { error_response(fd,405,"method"); return; }
    struct link_job *job = calloc(1, sizeof *job);
    if (!job) { error_response(fd,503,"link_busy"); return; }
    snprintf(job->action,sizeof job->action,"%s",action);
    snprintf(job->server,sizeof job->server,"%s",r->link_server);
    snprintf(job->code,sizeof job->code,"%s",r->link_code);
    snprintf(job->network,sizeof job->network,"%s",r->link_network);
    if (!link_start(fd, job)) error_response(fd,503,"link_busy");
}
/* Runs a job on its own thread, which answers on a copy of fd. False (and the job freed) when
 * four are already waiting or no thread could start; the caller then answers itself. */
static bool link_start(int fd, struct link_job *job) {
    pthread_mutex_lock(&link_lock);
    bool full = link_jobs >= 4;
    if (!full) link_jobs++;
    pthread_mutex_unlock(&link_lock);
    job->fd = full ? -1 : dup(fd);
    pthread_t thread; pthread_attr_t attributes;
    if (job->fd >= 0 && !pthread_attr_init(&attributes)) {
        pthread_attr_setdetachstate(&attributes, PTHREAD_CREATE_DETACHED);
        /* Orbit Link's Rust code (TLS, JSON) needs more than a small default stack. */
        pthread_attr_setstacksize(&attributes, 1 << 20);
        int e = pthread_create(&thread, &attributes, link_worker, job);
        pthread_attr_destroy(&attributes);
        if (!e) return true;
    }
    if (job->fd >= 0) close(job->fd);
    if (!full) { pthread_mutex_lock(&link_lock); link_jobs--; pthread_mutex_unlock(&link_lock); }
    free(job);
    return false;
}
static void html_text(const char *text, char *out, size_t cap);
/* The last lines of the log, for a photo of the TV. */
static void log_page(int fd, int lang) {
    enum { LINES = 20 };
    char path[300], old[304], body[SF_PAGE_MAX + 8192], lines[8000] = {0}; size_t used = 0, size;
    log_paths(path, old);
    char *raw = calloc(1, 6001);
    int file = raw ? open(path, O_RDONLY|O_NOFOLLOW) : -1;
    if (file >= 0) {
        off_t end = lseek(file, 0, SEEK_END);
        lseek(file, end > 6000 ? end - 6000 : 0, SEEK_SET);
        ssize_t n = read(file, raw, 6000); (void)n;
        close(file);
    }
    size = raw ? strlen(raw) : 0;
    size_t from = size; int count = 0;
    while (from && !(raw[from - 1] == '\n' && from != size && ++count == LINES)) from--;
    long now = (long)time(NULL);
    for (char *line = raw ? raw + from : NULL, *next; line && *line; line = next) {
        next = strchr(line, '\n'); if (next) *next++ = 0; else next = line + strlen(line);
        long at = 0; char *words = strchr(line, ']'); char safe[1300];
        if (sscanf(line, "[%ld]", &at) != 1 || !words) continue;
        html_text(words + 2, safe, sizeof safe);
        int n = snprintf(lines + used, sizeof lines - used, "%4ld s  %s\n", now - at, safe);
        if (n < 0 || (size_t)n >= sizeof lines - used) break;
        used += (size_t)n;
    }
    free(raw);
    int written = snprintf(body, sizeof body, sf_log_pages[lang], lines, SF_VERSION);
    if (written < 0 || (size_t)written >= sizeof body) { error_response(fd,500,"page"); return; }
    response_data(fd,200,"text/html; charset=utf-8",body,(size_t)written);
}
/* The console page: address and trust code. */
static void console_page(int fd, int lang) {
    char body[SF_PAGE_MAX + 1280],address[16]={0},network[1024];
    struct in_addr parsed;
    if(!sf_local_address(address) && inet_pton(AF_INET,address,&parsed)==1)
        snprintf(network,sizeof network,"<p class='label' id='address-label'>%s</p>"
                 "<div class='address%s' aria-labelledby='address-label'>%s</div>",
                 T("Console address"),strlen(address)>12?" long":"",address);
    else
        snprintf(network,sizeof network,"<p class='label'>%s</p><p class='unavailable'>%s</p>"
                 "<p class='network-help'>%s</p>",T("Console address"),T("Local IP unavailable"),
                 T("Check PS5 Settings → Network → Connection Status, then reopen this page."));
    char code[7]; current_code(code);
    int size=snprintf(body,sizeof body,sf_web_pages[lang],network,code,SF_VERSION);
    if(size<0 || (size_t)size>=sizeof body){error_response(fd,500,"page");return;}
    response_data(fd,200,"text/html; charset=utf-8",body,(size_t)size);
}
/* The play-away-from-home page: an away code, beside the trust code. */
static void away_page(int fd, int lang, const char *away) {
    char body[SF_PAGE_MAX + 2304], code[7]; current_code(code);
    int size=snprintf(body,sizeof body,sf_away_pages[lang],away,code,SF_VERSION);
    if(size<0 || (size_t)size>=sizeof body){error_response(fd,500,"page");return;}
    response_data(fd,200,"text/html; charset=utf-8",body,(size_t)size);
}
/* The trusted computers page: how many computers connect without a new trust code, and
 * forgetting them. A computer that set up play away from home counts in both lines. */
static void computers_page(int fd, int lang, const char *notice) {
    char body[SF_PAGE_MAX + 2304], block[2048];
    int home = keys_count(&home_keys), away = keys_count(&away_keys);
    if (notice) snprintf(block, sizeof block, "<p class='away-help'>%s</p>", notice);
    else if (!home && !away)
        snprintf(block, sizeof block, "<p class='away-help'>%s</p>",
                 T("No computer is saved on this PS5. One is saved each time you trust a computer with the code."));
    else
        snprintf(block, sizeof block, "<p class='label'>%s</p>"
                 "<p class='saved'>%s: %d<br>%s: %d</p>"
                 "<form method='post' action='/forget-computers'><button type='submit'>%s</button></form>",
                 T("Saved on this PS5"), T("At home"), home, T("Away from home"), away, T("Forget computers"));
    int size=snprintf(body,sizeof body,sf_computers_pages[lang],block,SF_VERSION);
    if(size<0 || (size_t)size>=sizeof body){error_response(fd,500,"page");return;}
    response_data(fd,200,"text/html; charset=utf-8",body,(size_t)size);
}
/* The friends page: who asks to join, who is in, and how to invite. Names are the friends' own
 * words, so they are written as text and never as markup. */
static void html_text(const char *text, char *out, size_t cap) {
    size_t n = 0;
    for (; *text && n + 7 < cap; text++) {
        const char *entity = *text == '&' ? "&amp;" : *text == '<' ? "&lt;" : *text == '>' ? "&gt;" : *text == '"' ? "&quot;" : *text == '\'' ? "&#39;" : NULL;
        if (entity) n += (size_t)snprintf(out + n, cap - n, "%s", entity); else out[n++] = *text;
    }
    out[n] = 0;
}
static bool watching(int id) {
    pthread_mutex_lock(&pair_lock); bool yes = live_session.active && live_session.guest == id; pthread_mutex_unlock(&pair_lock);
    return yes || relay_watching(id);
}
/* Whether friends may see the screen, as the owner chose; each friend may still prefer the controller alone. */
static volatile bool screen_shared = true;
static int set_up;       /* a profile whose account was set up just now: the PS5 reads it after a restart */
static bool screen_user(struct sf_user *user);
static bool screen_paired(const struct sf_user *user);
static void warm_screen(void) {
#ifdef SF_TEST
    if (!getenv("SF_TEST_WARM")) return;
#endif
    /* Only where it turns nobody's controller off; otherwise once a friend asks to see it. */
    struct sf_user front, user;
    if (screen_shared && screen_user(&user) && !sf_user(&front) && front.id != user.id && screen_paired(&user)) relay_warm();
}
/* While friends are here the screen stays open between one look and the next, so seeing it again
 * takes no time. Not when it plays as the profile on the TV: its controller comes back sooner. */
static void keep_screen(void) {
    static double looked;
    struct room_person people[ROOM_PEOPLE]; struct sf_user front;
    double now = monotonic_seconds();
    if (now - looked < 1) return;
    looked = now;
#ifdef SF_TEST
    if (!getenv("SF_TEST_WARM")) return;
#endif
    int here = 0, count = screen_shared ? room_list(people) : 0;
    for (int i = 0; i < count; i++) here += people[i].here;
    if (!here || sf_user(&front)) return;
    static int last_front;
    if (front.id != last_front) { last_front = front.id; warm_screen(); }
    pthread_mutex_lock(&pair_lock);
    bool apart = live_session.active && live_session.guest == RELAY && live_session.user.id != front.id;
    pthread_mutex_unlock(&pair_lock);
    if (apart) relay_keep();
}
/* Pairs each profile once, the first time it stays open on the TV: then the screen always has one
 * that is not the TV's. Only on a PS5 where friends are used. */
static volatile bool friends_used;
static void prepare_profiles(void) {
    static double looked, since; static int front_id;
    static struct { int id, tries; double next; } tried[8];
    struct sf_user front; char keys[300];
    double now = monotonic_seconds();
    if (now - looked < 1) return;
    looked = now;
#ifdef SF_TEST
    if (!getenv("SF_TEST_PREPARE")) return;
#endif
    if (!friends_used) { relay_keys_path(keys); friends_used = !access(keys, F_OK); }
    if (!friends_used || !screen_shared || sf_user(&front)) return;
    if (front.id != front_id) { front_id = front.id; since = now; }
    if (now - since < 3 || front.id == set_up || !front.account || !front.enabled || screen_paired(&front)) return;
    pthread_mutex_lock(&pair_lock); bool busy = pairing.running || live_session.active || sf_live_pending(); pthread_mutex_unlock(&pair_lock);
    if (busy || sf_preparation_pending(&front)) return;
    int at = 0;
    for (int i = 0; i < 8; i++) if (tried[i].id == front.id || !tried[i].id) { at = i; break; }
    if (tried[at].id != front.id) { tried[at].id = front.id; tried[at].tries = 0; tried[at].next = 0; }
    if (tried[at].tries >= 3 || now < tried[at].next) return;
    if (relay_prepare()) { tried[at].tries++; tried[at].next = now + 60; helper_log("screen: preparing profile %d", front.slot); }
}
bool room_carrier(bool *starting) { return relay_carries(starting); }
bool room_carry(const void *state) { return relay_pad(state); }
/* The code a friend somewhere else types. It is always at hand while someone looks at the friends
 * page or the app: made when wanted, and again once used or about to run out. */
static struct { char code[32]; double until, retry; bool working, failed; } friend_code;
static void code_worker(int lang) {
    (void)lang;
    char code[32] = {0}; int seconds = 0;
    struct link_job status = {.fd=-1, .action="status"}, setup = {.fd=-1, .action="setup"}, invite = {.fd=-1, .action="invite"};
    char *answer = link_call(&status);
    bool configured = answer && strstr(answer, "\"configured\":true");
    if (answer) orbit_link_free(answer);
    if (!configured) { answer = link_call(&setup); if (answer) orbit_link_free(answer); }
    answer = link_call(&invite);
    const char *expires = answer ? strstr(answer, "\"expires_in\":") : NULL;
    if (expires) seconds = atoi(expires + 13);
    bool made = link_code_field(answer, code, sizeof code);
    if (answer) orbit_link_free(answer);
    double now = monotonic_seconds();
    pthread_mutex_lock(&link_lock);
    friend_code.working = false; friend_code.failed = !made; friend_code.retry = now + 15;
    if (made) { memcpy(friend_code.code, code, sizeof code); friend_code.until = now + (seconds > 120 ? seconds : 600); }
    pthread_mutex_unlock(&link_lock);
    helper_log(made ? "friends: a code is ready" : "friends: no code from the server");
}
/* Whether friends elsewhere can reach this PS5 directly, from what its router said: 1 the router
 * lets them in, 2 the provider shares one address among homes (CGNAT), 3 only if both networks
 * happen to allow it, 0 not known yet. */
static int way_in(void) {
    static int known; static double looked = -10;
    double now = monotonic_seconds();
    if (now - looked < 5) return known;
    looked = now;
    struct link_job status = {.fd=-1, .action="status"};
    char *answer = link_call(&status), mapped[24] = {0}, seen[24] = {0};
    int next = 0;
    if (answer && strstr(answer, "\"configured\":true")) {
        const char *at = strstr(answer, "\"public_endpoint\":\"");
        if (at) sscanf(at + 19, "%23[0-9.]", seen);
        if ((at = strstr(answer, "\"port_mapping\":\""))) sscanf(at + 16, "%23[0-9.]", mapped);
        if (seen[0]) next = !mapped[0] ? 3 : !strcmp(mapped, seen) ? 1 : 2;
    }
    if (answer) orbit_link_free(answer);
    if (next && next != known) helper_log("friends: from outside, %s", next == 1 ? "the router lets them in" : next == 2 ? "the provider shares its address (CGNAT)" : "the router opened no port");
    if (next) known = next;
    return known;
}
/* The code, or "" with whether it is on its way. */
static bool want_code(char out[32]) {
    double now = monotonic_seconds();
    pthread_mutex_lock(&link_lock);
    bool good = friend_code.code[0] && friend_code.until > now + 60, start = !good && !friend_code.working && now >= friend_code.retry;
    if (start) friend_code.working = true;
    if (good || friend_code.working || friend_code.until > now) snprintf(out, 32, "%s", friend_code.until > now ? friend_code.code : ""); else out[0] = 0;
    pthread_mutex_unlock(&link_lock);
    if (start) {
        struct link_job *job = calloc(1, sizeof *job);
        int none = open("/dev/null", O_RDONLY);
        if (job) snprintf(job->action, sizeof job->action, "code");
        if (!job || none < 0 || !link_start(none, job)) { pthread_mutex_lock(&link_lock); friend_code.working = false; friend_code.retry = now + 5; pthread_mutex_unlock(&link_lock); }
        if (none >= 0) close(none);
    }
    pthread_mutex_lock(&link_lock); bool failed = friend_code.failed; pthread_mutex_unlock(&link_lock);
    return !failed;
}
static void spend_code(void) { pthread_mutex_lock(&link_lock); friend_code.code[0] = 0; friend_code.until = friend_code.retry = 0; pthread_mutex_unlock(&link_lock); }
static bool friends_parts(int lang, char *list, size_t room, char *invite, size_t invite_cap) {
    friends_used = true;
    struct room_person people[ROOM_PEOPLE];
    int count = room_list(people); bool asking = false;
    size_t size = 0;
    list[0] = 0;
    for (int i = 0; i < count && size < room; i++) {
        struct room_person *p = &people[i];
        char name[ROOM_NAME * 24 + 1]; html_text(p->name, name, sizeof name);
        if (p->state == ROOM_WAITING) {
            size += (size_t)snprintf(list + size, room - size, "<div class='person asks'><p class='who'>%s<small>%s</small></p>"
                "<form method='post' action='/friends/%d/allow'><button type='submit'%s>%s</button></form>"
                "<form method='post' action='/friends/%d/remove'><button class='quiet' type='submit'>%s</button></form></div>",
                name, T("wants to join"), p->id, asking ? "" : " autofocus", T("Allow"), p->id, T("Refuse"));
            asking = true;
        } else {
            const char *how = !p->here ? T("Away for a moment") : !p->allowed ? T("Watching only") : p->pad == ROOM_FAILED ? T("The PS5 did not accept this controller")
                              : p->pad == ROOM_MAKING ? T("Connecting the controller…") : watching(p->id) ? T("Playing with the picture") : T("Playing");
            size += (size_t)snprintf(list + size, room - size, "<div class='person'><p class='who'>%s<small>%s</small></p>"
                "<form method='post' action='/friends/%d/permit-%d'><button class='quiet' type='submit'>%s</button></form>"
                "<form method='post' action='/friends/%d/remove'><button class='quiet' type='submit'>%s</button></form></div>",
                name, how, p->id, p->allowed ? 0 : ROOM_ALL, p->allowed ? T("Pause controls") : T("Give controls back"), p->id, T("Remove"));
        }
    }
    if (!count) snprintf(list, room, "<div class='box'><p class='away-help'>%s</p></div>", T("Nobody is here yet. When a friend asks to join, their name appears here."));
    if (screen_shared) {
        /* From the least to the best, and around. */
        const char *const names[] = {T("Recommended"), T("High"), T("Excellent"), T("Minimum")}; static const int after[] = {QUALITY_HIGH, QUALITY_BEST, QUALITY_LEAST, QUALITY_AUTO};
        int now_is = relay_quality(), next = after[now_is];
        size_t at = strlen(list);
        snprintf(list + at, room - at, "<div class='person'><p class='who'>%s %s</p><form method='post' action='/friends/quality-%d'><button class='quiet' type='submit'>%s %s</button></form></div>",
                 T("Picture quality:"), names[now_is], next, T("Change to:"), names[next]);
    }
    char address[16] = {0}, code[32];
    bool reachable = want_code(code), known = !sf_local_address(address), on = screen_shared;
    char outside[600]; int way = code[0] ? way_in() : 0;
    if (way == 2) snprintf(outside, sizeof outside, "%s", T("Your internet provider shares one address among several homes (CGNAT), so some friends may not get in. Ask it for a public IP."));
    else if (way == 3 && known) fill(outside, sizeof outside, T("Some friends may not get in from outside. On your router, turn on UPnP or forward UDP port 41701 to {address}. Done already? Ignore this."), "{address}", address);
    else snprintf(outside, sizeof outside, "%s", T("It works from anywhere. You still choose who comes in."));
    int used = snprintf(invite, invite_cap, "<p class='lead'>%s</p>", T("Your friend types this code in Upvo remote:"));
    used += code[0] ? snprintf(invite + used, invite_cap - (size_t)used, "<div class='code friend-code'>%s</div><form method='post' action='/friends/new-code'><button class='quiet' type='submit'>%s</button></form><p>%s</p>",
                               code, T("New code"), outside)
                    : snprintf(invite + used, invite_cap - (size_t)used, "<p>%s</p>", reachable ? T("Getting a code…") : T("This PS5 couldn't get a code. Check its internet connection."));
    used += snprintf(invite + used, invite_cap - (size_t)used, "<p class='near'>%s <b>%s</b></p>", T("Without internet, on the same network:"), known ? address : "-");
    snprintf(invite + used, invite_cap - (size_t)used, "<form method='post' action='/friends/screen-%d'><button class='%s' type='submit'>%s</button></form>",
             !on, on ? "quiet" : "", on ? T("Stop showing the screen to friends") : T("Show the screen to friends"));
    struct sf_user uses, front;
    if (on && !sf_user(&front)) {
        char name[400], here[400]; int stage, why; bool known_user = screen_user(&uses), ready = known_user && screen_paired(&uses);
        used += (int)strlen(invite + used);
        html_text(known_user ? uses.name : "", name, sizeof name); html_text(front.name, here, sizeof here);
        relay_status(&stage, &why);
        const char *say; char words[900];
        if (stage == RELAY_FAILED && why != RELAY_ENDED) { fill(words, sizeof words, T("The screen did not open (reason {number}). Open Record below and take a photo."), "{number}", (const char[]){(char)('0' + why), 0}); say = words; }
        else if (front.id == set_up) say = T("This profile is set up. Restart the PS5, load the jailbreak and this helper, then log in with it once more and wait for the notice.");
        else if (stage == RELAY_STARTING) say = T("Preparing the screen… Stay in this profile.");
        else if (ready && uses.id != front.id) { fill(words, sizeof words, T("The screen is ready with the profile {name}. On the TV, use any other."), "{name}", name); say = words; }
        else say = T("To play on this TV with friends watching: log in once with a second profile, wait for the notice, and go back to yours.");
        used += snprintf(invite + used, invite_cap - (size_t)used, "<p class='near'>%s</p>", say);
        if (stage == RELAY_STARTING || front.id == set_up || (ready && uses.id == front.id)) {}
        else if (!screen_paired(&front)) snprintf(invite + used, invite_cap - (size_t)used, "<form method='post' action='/friends/screen-here'><button class='quiet' type='submit'>%s %s</button></form>", ready ? T("Change the screen to:") : T("Use for the screen:"), here);
    }
    return asking;
}
static void friends_page(int fd, int lang) {
    size_t cap = SF_PAGE_MAX + 16384; char *body = malloc(cap), *list = malloc(8192), invite[6144];
    if (!body || !list) { free(body); free(list); error_response(fd,500,"page"); return; }
    friends_parts(lang, list, 8192, invite, sizeof invite);
    int written = snprintf(body, cap, sf_friends_pages[lang], list, invite, SF_VERSION);
    if (written < 0 || (size_t)written >= cap) error_response(fd,500,"page");
    else response_data(fd,200,"text/html; charset=utf-8",body,(size_t)written);
    free(body); free(list);
}
/* What live.js puts in the open page: the people, the invitation and whether somebody asks. */
static void friends_live(int fd, int lang) {
    char *list = malloc(8192), *body = malloc(16384), invite[6144];
    if (list && body) {
        bool asking = friends_parts(lang, list, 8192, invite, sizeof invite);
        int size = snprintf(body, 16384, "%s\x1e%s\x1e%d", list, invite, asking);
        response_data(fd,200,"text/plain; charset=utf-8",body,(size_t)size);
    } else error_response(fd,500,"page");
    free(body); free(list);
}
/* "<id>/allow", "<id>/remove" or "<id>/permit-<0 to 7>", from the console page or a trusted computer. */
static int screen_here(void);
static int room_order(const char *order) {
    if (!strncmp(order, "screen-", 7) && (order[7] == '0' || order[7] == '1') && !order[8]) {
        screen_shared = order[7] == '1';
        struct room_person people[ROOM_PEOPLE]; int count = room_list(people);
        for (int i = 0; !screen_shared && i < count; i++) relay_drop(people[i].id);
        return 0;
    }
    if (!strncmp(order, "quality-", 8) && order[8] && !order[9]) return relay_choose(order[8] - '0') ? 0 : -1;
    if (!strcmp(order, "screen-here")) return screen_here();
    if (!strcmp(order, "new-code")) {
        static double last = -10; char next[32];
        if (monotonic_seconds() - last < 3) return 0;       /* a second press while the first is on its way */
        last = monotonic_seconds();
        spend_code(); want_code(next); helper_log("friends: another code was asked for");
        return 0;
    }
    char *end; long id = strtol(order, &end, 10);
    if (end == order || *end != '/' || id < 1 || id > 0x7fffffff) return -1;
    if (!strcmp(end, "/allow")) { int e = room_allow((int)id); if (!e) { helper_log("friends: number %d was let in", (int)id); warm_screen(); } return e; }
    if (!strcmp(end, "/remove")) { int e = room_remove((int)id); relay_drop((int)id); if (!e) helper_log("friends: number %d was refused or removed", (int)id); return e; }
    if (!strncmp(end, "/permit-", 8) && end[8] >= '0' && end[8] <= '7' && !end[9]) return room_permit((int)id, end[8] - '0');
    return -1;
}
void room_log(const char *what, int id, int step, int code) { helper_log("friends: %s (number %d, step %d, code %d)", what, id, step, code); }
static void person_json(const struct room_person *p, char *out, size_t cap) {
    char name[ROOM_NAME * 8 + 1]; size_t n = 0;
    for (const char *c = p->name; *c; c++) { if (*c == '"' || *c == '\\') name[n++] = '\\'; name[n++] = *c; }
    name[n] = 0;
    snprintf(out, cap, "{\"id\":%d,\"name\":\"%s\",\"state\":\"%s\",\"here\":%s,\"allowed\":%d,\"pad\":\"%s\",\"watching\":%s,\"screen\":%s}", p->id, name,
             p->state == ROOM_IN ? "in" : "waiting", p->here ? "true" : "false", p->allowed,
             p->pad == ROOM_LIVE ? "live" : p->pad == ROOM_FAILED ? "failed" : "making", watching(p->id) ? "true" : "false", screen_shared ? "true" : "false");
}
/* The friends' side: asking, waiting for the answer, and their controller. */
static void room_route(int fd, const struct request *r, bool trusted, bool tunnel) {
    struct room_person who; char body[512], ticket[65] = {0};
    if (!strcmp(r->path,"/v1/room/ask")) {
        static double last;
        if (strcmp(r->method,"POST")) { error_response(fd,405,"method"); return; }
        if (monotonic_seconds() - last < .2) { error_response(fd,429,"room_wait"); return; }
        last = monotonic_seconds();
        int id = room_ask(r->guest_name, ticket, &who);
        if (id <= 0) { error_response(fd, id ? 429 : 400, !id ? "room_name" : id == -2 ? "room_wait" : "room_full"); return; }
        if (tunnel && !trusted) { char next[32]; spend_code(); want_code(next); }     /* the next friend's code, already on its way */
        /* An owner's own device plays along without asking. */
        if (trusted) {
            helper_log("friends: number %d is an owner's device", id);
            if (room_allow(id)) { room_remove(id); error_response(fd,409,"room_order"); return; }
            room_own(id); warm_screen();
            snprintf(body, sizeof body, "{\"ticket\":\"%s\"}", ticket);
            response(fd,200,"application/json",body); return;
        }
        helper_log("friends: number %d asks to join", id);
        char asks[512]; int lang = notify_lang;
        fill(asks, sizeof asks, T("{name} wants to join this PS5. Open Upvo remote here to answer."), "{name}", who.name);
        sf_notify(asks);
        snprintf(body, sizeof body, "{\"ticket\":\"%s\"}", ticket);
        response(fd,200,"application/json",body); return;
    }
    const char *bearer = strncmp(r->authorization,"Bearer ",7) ? "" : r->authorization + 7;
    if (!room_ticket(bearer, &who, true)) { error_response(fd,404,"room_gone"); return; }
    if (!strcmp(r->path,"/v1/room/me") && !strcmp(r->method,"GET")) {
        person_json(&who, body, sizeof body); response(fd,200,"application/json",body); return;
    }
    if (strcmp(r->method,"POST")) { error_response(fd,405,"method"); return; }
    if (!strcmp(r->path,"/v1/room/leave")) {
        room_leave(bearer); relay_drop(who.id); helper_log("friends: number %d left", who.id);
        response(fd,200,"application/json","{\"state\":\"left\"}"); return;
    }
    if (who.state != ROOM_IN) { error_response(fd,403,"room_waiting"); return; }
    static const char go[] = "HTTP/1.1 101 Switching Protocols\r\nConnection: Upgrade\r\nUpgrade: upvo\r\n\r\n";
    if (!strcmp(r->path,"/v1/room/watch")) {
        if (!screen_shared) { error_response(fd,409,"screen_off"); return; }
        if (send_all(fd, go, sizeof go - 1) || relay_watch(fd, who.id, !strcmp(r->picture,"datagrams"), !strcmp(r->video,"hevc"))) helper_log("screen: number %d could not watch", who.id);
        return;
    }
    if (send_all(fd, go, sizeof go - 1) || room_play(fd, bearer)) helper_log("friends: number %d could not start a controller", who.id);
}
static void save_trust_code(void);
/* Ends every computer's access at once: saved keys, the token of computers trusted since this
 * helper started, and the code they used. A stream in progress stops when its computer's
 * next renewal is refused. */
static int forget_computers(void) {
    int e = keys_clear(&home_keys);
    if (keys_clear(&away_keys)) e = -1;
    new_code();
    save_trust_code();
    helper_log("trusted computers: all were forgotten on the PS5, with a new trust code%s", e ? " (saved keys not removed)" : "");
    return e;
}
/* A line of help above the button that asks for an away code. */
static void away_ask(char *out, size_t cap, const char *help, const char *button) {
    snprintf(out, cap, "<p class='away-help'>%s</p><form method='post' action='/away-code'>"
             "<button type='submit' autofocus>%s</button></form>", help, button);
}
/* Copies a string field of an Orbit Link answer that holds only code characters. */
static bool link_code_field(const char *json, char *out, size_t cap) {
    const char *at = json ? strstr(json, "\"code\":\"") : NULL;
    if (!at) return false;
    at += 8; size_t n = 0;
    while (at[n] && at[n] != '"' && n + 1 < cap) {
        char c = at[n];
        if (!((c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '-')) return false;
        out[n] = c; n++;
    }
    out[n] = 0;
    return at[n] == '"' && n >= 4;
}
/* Turns on Orbit Link (Upvo remote's server) if needed and gets a one-time code for another computer. */
static void away_code(char *out, size_t cap, int lang) {
    struct link_job status = {.fd=-1, .action="status"};
    char *answer = link_call(&status);
    if (!answer) { away_ask(out, cap, T("Play away from home could not start on this PS5. Restart the helper and try again."), T("Try again")); return; }
    bool configured = strstr(answer, "\"configured\":true") != NULL;
    orbit_link_free(answer);
    if (!configured) {
        struct link_job setup = {.fd=-1, .action="setup"};
        answer = link_call(&setup);
        bool joined = answer && !strstr(answer, "\"ok\":false");
        if (answer) orbit_link_free(answer);
        if (!joined) { away_ask(out, cap, T("This PS5 couldn't reach Upvo remote's server. Check its internet connection and try again."), T("Try again")); return; }
    }
    struct link_job invite = {.fd=-1, .action="invite"};
    answer = link_call(&invite);
    char code[32];
    const char *seconds = answer ? strstr(answer, "\"expires_in\":") : NULL;
    int minutes = seconds ? (atoi(seconds + 13) + 59) / 60 : 0;
    if (!link_code_field(answer, code, sizeof code)) {
        if (answer) orbit_link_free(answer);
        away_ask(out, cap, T("This PS5 couldn't get a code from Upvo remote's server. Check its internet connection and try again."), T("Try again"));
        return;
    }
    orbit_link_free(answer);
    char number[12], works[320];
    snprintf(number, sizeof number, "%d", minutes > 0 ? minutes : 30);
    fill(works, sizeof works, T("Works once, for {minutes} minutes."), "{minutes}", number);
    snprintf(out, cap, "<p class='label'>%s</p><div class='code away-code'>%s</div>"
             "<p class='away-help'>%s</p>", T("Away code"), code, works);
}
static void handle(int fd, const struct sockaddr_in *peer) {
    struct request r = {0};
    if (read_request(fd,&r)) { error_response(fd,400,"request"); return; }
    /* Orbit Link's connections for other devices also come from loopback; they are not this console's browser.
     * Checked after the request arrived: Orbit Link registers a connection before sending anything on it. */
    bool tunnel = ntohl(peer->sin_addr.s_addr)==INADDR_LOOPBACK && orbit_link_is_tunnel(ntohs(peer->sin_port));
    bool local = ntohl(peer->sin_addr.s_addr)==INADDR_LOOPBACK && !tunnel;
    if (strcmp(r.method,"GET") && strcmp(r.method,"POST")) { error_response(fd,405,"method"); return; }
    char local_host[80]; snprintf(local_host,sizeof local_host,"127.0.0.1:%d",SF_PORT);
    if (!strcmp(r.method,"GET") && local && !strcmp(r.host,local_host)) {
        int lang = r.lang;
        if (!strcmp(r.path,"/friends-live")) { friends_live(fd, lang); return; }
        if (!strcmp(r.path,"/log")) { log_page(fd, lang); return; }
        if (!strcmp(r.path,"/") || !strcmp(r.path,"/friends") || !strncmp(r.path,"/friends/",9)) {
            /* Someone waiting for an answer comes before anything else. */
            struct room_person people[ROOM_PEOPLE]; int count = room_list(people); bool asking = false;
            for (int i = 0; i < count; i++) asking |= people[i].state == ROOM_WAITING;
            if (asking || r.path[1]) friends_page(fd, lang); else console_page(fd, lang);
            return;
        }
        if (!strcmp(r.path,"/away")) {
            char offer[1536];
            away_ask(offer, sizeof offer, T("Get a one-time code for your computer. This also turns on play away from home on this console."), T("Get a code"));
            away_page(fd, lang, offer); return;
        }
        if (!strcmp(r.path,"/computers")) { computers_page(fd, lang, NULL); return; }
        for(size_t i=0;i<sizeof sf_web_assets/sizeof sf_web_assets[0];i++) {
            if(!strcmp(r.path,sf_web_assets[i].path)) {
                response_data(fd,200,sf_web_assets[i].type,sf_web_assets[i].data,sf_web_assets[i].size);return;
            }
        }
    }
    /* The console pages' own buttons: only from this console's browser and pages. */
    bool page_post = !strcmp(r.method,"POST") && local && !strcmp(r.host,local_host);
    char origin[96]; snprintf(origin,sizeof origin,"http://%s",local_host);
    int lang = r.lang;
    if (page_post && !strcmp(r.path,"/forget-computers")) {
        if (r.origin && strcmp(r.origin_value,origin)) { error_response(fd,403,"origin"); return; }
        computers_page(fd, lang, forget_computers()
            ? T("This PS5 could not remove its saved computers. Restart the PS5 and try again.")
            : T("Every computer was forgotten. Each one needs the new trust code."));
        return;
    }
    if (page_post && !strncmp(r.path,"/friends/",9)) {
        if (r.origin && strcmp(r.origin_value,origin)) { error_response(fd,403,"origin"); return; }
        room_order(r.path + 9);
        live_tick();
        friends_page(fd, lang); return;
    }
    if (page_post && !strncmp(r.path,"/friends-live/",14)) {
        if (r.origin && strcmp(r.origin_value,origin)) { error_response(fd,403,"origin"); return; }
        room_order(r.path + 14);
        live_tick();
        friends_live(fd, lang); return;
    }
    if (page_post && !strcmp(r.path,"/away-code")) {
        if (r.origin && strcmp(r.origin_value,origin)) { error_response(fd,403,"origin"); return; }
        /* Setting up and inviting wait for the server: on a worker, so the helper keeps answering. */
        struct link_job *job = calloc(1, sizeof *job);
        if (job) { snprintf(job->action,sizeof job->action,"away"); job->lang = lang; }
        if (!job || !link_start(fd, job)) {
            char busy[1536];
            away_ask(busy, sizeof busy, T("This PS5 is busy with play away from home. Try again in a moment."), T("Try again"));
            away_page(fd, lang, busy);
        }
        return;
    }
    if (r.origin || !r.client) { error_response(fd,403,"client"); return; }
    if (!strcmp(r.path,"/v1/health") && !strcmp(r.method,"GET")) {
        char body[192];
        snprintf(body,sizeof body,"{\"app\":\"orbit-play\",\"protocol\":3,\"version\":\"" SF_VERSION "\",\"pid\":%ld,\"setup_available\":%s,\"link\":true}",(long)getpid(),sf_preparation_available()?"true":"false");
        response(fd,200,"application/json",body); return;
    }
    if (!strcmp(r.path,"/v1/unlock") && !strcmp(r.method,"POST")) {
        time_t now = time(NULL);
        if (now - attempt_window >= 60) { attempts=0; attempt_window=now; }
        if (attempts >= 5) {
            /* Logged once a minute, so guessing can't push everything else out of the log. */
            if (attempts == 5) { attempts = 6; helper_log("trust code: too many wrong tries, none accepted for a minute"); }
            error_response(fd,429,"rate_limit"); return;
        }
        attempts++;
        char code[7]; current_code(code);
        if (!equal(r.code,code)) { helper_log("trust code: a wrong code was refused"); error_response(fd,403,"code"); return; }
        helper_log("trust code: a computer was trusted%s", tunnel ? " through play away from home" : "");
        char body[128]; snprintf(body,sizeof body,"{\"token\":\"%s\"}",token);
        response(fd,200,"application/json",body); return;
    }
    bool rooms = !strcmp(r.path,"/v1/room/ask") || !strcmp(r.path,"/v1/room/me") || !strcmp(r.path,"/v1/room/leave") || !strcmp(r.path,"/v1/room/play") || !strcmp(r.path,"/v1/room/watch");
    /* Three ways in: the trust code's token, a home key (never through Orbit Link) or an
     * away key (only through Orbit Link). */
    char bearer[80]; snprintf(bearer,sizeof bearer,"Bearer %s",token);
    bool code_auth = equal(r.authorization,bearer);
    bool home_auth = !code_auth && !tunnel && keys_trusted(&home_keys,r.authorization);
    bool away_auth = !code_auth && !home_auth && tunnel && keys_trusted(&away_keys,r.authorization);
    if (rooms) { room_route(fd, &r, code_auth || home_auth || away_auth, tunnel); return; }
    /* A friend who was let in gets the picture as well: pairing and streaming, and nothing else. */
    int guest = 0;
    if (!code_auth && !home_auth && !away_auth) {
        struct room_person who;
        if (strncmp(r.authorization,"Bearer ",7) || !room_ticket(r.authorization+7,&who,true)) { error_response(fd,401,"locked"); return; }
        static const char *const open_to_friends[] = {"/v1/status","/v1/pair","/v1/cancel","/v1/session","/v1/session/end","/v1/diagnostics"};
        for (size_t i = 0; i < sizeof open_to_friends / sizeof *open_to_friends; i++) if (!strcmp(r.path,open_to_friends[i])) guest = who.id;
        if (!guest || who.state != ROOM_IN) { error_response(fd,403,"room_closed"); return; }
        /* A stream of their own would be as the profile in front, and turn its controller off. */
        struct sf_user front, uses;
        if ((!strcmp(r.path,"/v1/pair") || !strcmp(r.path,"/v1/session")) && !strcmp(r.method,"POST") && screen_shared && !sf_user(&front) && screen_user(&uses) && uses.id != front.id) { error_response(fd,409,"remote_play_disabled"); return; }
    }
    if (!strcmp(r.path,"/v1/room") && !strcmp(r.method,"GET")) {
        struct room_person people[ROOM_PEOPLE]; int count = room_list(people);
        char body[ROOM_PEOPLE * 420 + 256], code[32]; int state, why; bool reachable = want_code(code); relay_status(&state, &why);
        int kbps, height; bool hevc; relay_picture(&kbps, &height, &hevc);
        size_t size = (size_t)snprintf(body, sizeof body, "{\"screen\":%s,\"code\":\"%s\",\"code_failed\":%s,\"picture\":%d,\"picture_reason\":%d,\"viewers\":%d,\"quality\":%d,\"kbps\":%d,\"height\":%d,\"hevc\":%s,\"people\":[",
                                       screen_shared ? "true" : "false", code, reachable ? "false" : "true", state, why, relay_viewers(), relay_quality(), kbps, height, hevc ? "true" : "false");
        for (int i = 0; i < count; i++) { if (i) body[size++] = ','; person_json(&people[i], body + size, sizeof body - size); size += strlen(body + size); }
        snprintf(body + size, sizeof body - size, "]}");
        response(fd,200,"application/json",body); return;
    }
    if (!strncmp(r.path,"/v1/room/",9) && !strcmp(r.method,"POST")) {
        if (room_order(r.path + 9)) error_response(fd,409,"room_order"); else { live_tick(); response(fd,200,"application/json","{\"state\":\"done\"}"); }
        return;
    }
    if (!strcmp(r.path,"/v1/trust/key") && !strcmp(r.method,"POST")) {
        /* One key for each time the trust code is entered: a saved key can't mint more, or
         * one computer could push out the others. */
        if (!code_auth) { error_response(fd,403,"trust_code"); return; }
        char key[65], body[96];
        if (keys_issue(&home_keys,key)) { helper_log("trusted computers: a key could not be saved"); error_response(fd,500,"trust_key"); return; }
        helper_log("trusted computers: a computer was saved");
        snprintf(body,sizeof body,"{\"key\":\"%s\"}",key);
        response(fd,200,"application/json",body); return;
    }
    if (!strcmp(r.path,"/v1/trust/forget") && !strcmp(r.method,"POST")) {
        /* A computer removing its own home key, when it forgets this PS5. */
        if (away_auth) { error_response(fd,403,"link_home"); return; }
        if (home_auth) {
            if (keys_remove(&home_keys,r.authorization+7)) { error_response(fd,500,"trust_key"); return; }
            helper_log("trusted computers: a computer asked to be forgotten");
        }
        response(fd,200,"application/json","{\"state\":\"forgotten\"}"); return;
    }
    if (!strcmp(r.path,"/v1/log") && !strcmp(r.method,"GET")) { log_response(fd); return; }
    if (!strcmp(r.path,"/v1/link") || !strncmp(r.path,"/v1/link/",9)) { link_route(fd,&r,away_auth); return; }
    if (!strcmp(r.path,"/v1/diagnostics") && !strcmp(r.method,"GET")) {
        pthread_mutex_lock(&pair_lock);
        char body[512];snprintf(body,sizeof body,"{\"protocol\":3,\"pair_state\":%d,\"native_code\":%d,\"preparation_native_code\":%d,\"preparation_key\":%d,\"preparation_step\":%d,\"live_native_code\":%d,\"live_step\":%d,\"live_pending\":%s}",pairing.state,pairing.error,sf_preparation_native_error(),sf_preparation_error_key(),sf_preparation_error_step(),sf_live_error(),sf_live_step(),sf_live_pending()?"true":"false");
        pthread_mutex_unlock(&pair_lock);
        response(fd,200,"application/json",body);return;
    }
    if (!strcmp(r.path,"/v1/cancel") && !strcmp(r.method,"POST")) {
        pthread_mutex_lock(&pair_lock);if(!guest||pairing.guest==guest)pairing.cancel=true;pthread_mutex_unlock(&pair_lock);
        response(fd,202,"application/json","{\"state\":\"cancelling\"}");return;
    }
    if (!strcmp(r.path,"/v1/session/end") && !strcmp(r.method,"POST")) {
        pthread_mutex_lock(&pair_lock);
        if(!r.proof[0]||!equal(r.proof,live_session.proof)||pairing.running) {
            pthread_mutex_unlock(&pair_lock);error_response(fd,409,"session_expired");return;
        }
        bool streaming=live_session.active;
        live_session.active=false;int e=sf_live_end();
        if(streaming||e)helper_log("stream ended by the computer after %d s%s",streaming?(int)(monotonic_seconds()-live_session.started):0,
                                   e?" (settings not restored)":"");
        pthread_mutex_unlock(&pair_lock);
        if(e)error_response(fd,409,"live_recovery");
        else response(fd,200,"application/json","{\"state\":\"released\"}");
        return;
    }
    if (!strcmp(r.path,"/v1/games") && !strcmp(r.method,"GET")) {
        /* What a stream can start in: the installed games and apps, by title ID and name. */
        size_t cap=(size_t)SF_GAMES*1000;
        struct sf_game *games=malloc(SF_GAMES*sizeof *games);char *body=malloc(cap);
        int size=games&&body?sf_games_json(games,sf_games_scan(sf_games_root(),games,SF_GAMES),body,cap):-1;
        if(size<0)error_response(fd,500,"games");
        else response_data(fd,200,"application/json",body,(size_t)size);
        free(games);free(body);return;
    }
    if (!strcmp(r.path,"/v1/power/off") && !strcmp(r.method,"POST")) {
        /* Turning the PS5 off once the computer is done playing: never under a stream or pairing. */
        pthread_mutex_lock(&pair_lock);
        bool busy=pairing.running||live_session.active||sf_live_pending();
        pthread_mutex_unlock(&pair_lock);
        if(busy){error_response(fd,409,"streaming");return;}
        int e=sf_power_off();
        if(e){helper_log("the PS5 could not be turned off (code %d)",e);error_response(fd,409,"power_failed");return;}
        helper_log("turning the PS5 off for the computer");
        response(fd,202,"application/json","{\"state\":\"turning_off\"}");return;
    }
    if (!strcmp(r.path,"/v1/quit") && !strcmp(r.method,"POST")) {
        /* For the app replacing this helper with its own version: a trusted computer at home,
         * never during a stream or pairing. The usual shutdown then ends cleanly. */
        if(away_auth){error_response(fd,403,"link_home");return;}
        pthread_mutex_lock(&pair_lock);
        bool busy=pairing.running||live_session.active||sf_live_pending();
        pthread_mutex_unlock(&pair_lock);
        if(busy){error_response(fd,409,"streaming");return;}
        helper_log("stopping for a replacement helper");
        response(fd,202,"application/json","{\"state\":\"stopping\"}");
        stopping=1;
        return;
    }
    struct sf_user user;
    /* A stream in progress belongs to its user while they stay logged in, as with the
     * PS5's own Remote Play: someone else may play in the foreground meanwhile. */
    pthread_mutex_lock(&pair_lock);
    bool renewing=!strcmp(r.path,"/v1/session")&&!strcmp(r.method,"POST")&&live_session.active&&
                  r.proof[0]&&equal(r.proof,live_session.proof);
    int owner=live_session.user.id;
    pthread_mutex_unlock(&pair_lock);
    if (renewing) {
        if (sf_logged_in_user(owner,&user)) { error_response(fd,409,"session_expired"); return; }
    } else if (sf_user(&user)) { error_response(fd,409,"inactive"); return; }
    if (!strncmp(r.path,"/v1/games/",10) && !strcmp(r.method,"POST")) {
        /* A stream's game: only for the computer whose stream is running, as the user it
         * plays as while that user is in the foreground, and only a game from the list. */
        const char *rest=r.path+10;
        char id[10]={0};
        if(strlen(rest)!=16||strcmp(rest+9,"/launch")){error_response(fd,404,"route");return;}
        memcpy(id,rest,9);
        if(!sf_title_id(id)){error_response(fd,404,"game");return;}
        pthread_mutex_lock(&pair_lock);
        bool playing=live_session.active&&r.proof[0]&&equal(r.proof,live_session.proof)&&same_identity(&user,&live_session.user);
        pthread_mutex_unlock(&pair_lock);
        if(!playing){error_response(fd,409,"session_expired");return;}
        struct sf_game *games=malloc(SF_GAMES*sizeof *games);
        if(!games){error_response(fd,500,"games");return;}
        int count=sf_games_scan(sf_games_root(),games,SF_GAMES),listed=0;
        for(int i=0;i<count&&!listed;i++)listed=!strcmp(games[i].id,id);
        free(games);
        if(!listed){error_response(fd,404,"game");return;}
        int e=sf_game_launch(id,user.id);
        if(e){helper_log("a game could not be started for the stream (code %d)",e);error_response(fd,409,"game_failed");return;}
        helper_log("a game was started for the stream");
        response(fd,200,"application/json","{\"state\":\"started\"}");return;
    }
    int preparation_pending=0;
    if(!strcmp(r.path,"/v1/status") || !strcmp(r.path,"/v1/pair") || !strcmp(r.path,"/v1/session")) {
        preparation_pending=sf_preparation_pending(&user);
        if(preparation_pending<0){error_response(fd,409,"backup_invalid");return;}
    }
    if (!strcmp(r.path,"/v1/status") && !strcmp(r.method,"GET")) {
        char fields[768], body[880], firmware[8]; user_json(&user,fields,sizeof fields); sf_firmware(firmware);
        snprintf(body,sizeof body,"{%s,\"preparation_pending\":%s,\"firmware\":\"%s\"}",fields,preparation_pending?"true":"false",firmware); response(fd,200,"application/json",body); return;
    }
    if (!strcmp(r.path,"/v1/session")) {
        if(preparation_pending){helper_log("stream refused: account setup was interrupted and needs restoring");error_response(fd,409,"recovery_required");return;}
        if(!user.account||!user.enabled){helper_log("stream refused: Remote Play is off for this user");error_response(fd,409,"remote_play_disabled");return;}
        pthread_mutex_lock(&pair_lock);
        if(pairing.running){pthread_mutex_unlock(&pair_lock);error_response(fd,409,"busy");return;}
        double now=monotonic_seconds();
        if(!strcmp(r.method,"GET")) {
            if(live_session.active||sf_live_pending()) {
                bool active=live_session.active,shared=active&&live_session.guest==RELAY;pthread_mutex_unlock(&pair_lock);
                if(!active)helper_log("stream refused: settings from the last stream were not restored");
                error_response(fd,409,shared?"shared":active?"busy":"live_recovery");return;
            }
            random_hex(live_session.proof);
            live_session.user=user;live_session.until=now+30;
            char fields[768],body[950];user_json(&user,fields,sizeof fields);
            snprintf(body,sizeof body,"{%s,\"proof\":\"%s\"}",fields,live_session.proof);
            pthread_mutex_unlock(&pair_lock);response(fd,200,"application/json",body);return;
        }
        if(!r.proof[0]||!equal(r.proof,live_session.proof)||now>=live_session.until||!same_identity(&user,&live_session.user)) {
            pthread_mutex_unlock(&pair_lock);
            helper_log("stream refused: its review ran out or the PS5 user changed");
            error_response(fd,409,"session_expired");return;
        }
        bool repaired=live_session.repaired,starting=!live_session.active;
        int e=starting?live_acquire(&user,&repaired):repaired?sf_live_check():0;
        int took=(int)((monotonic_seconds()-now)*1000);
        if(e) {
            /* The step and code of what failed, before the restore below can replace them. */
            int failed_step=sf_live_step(),failed_code=sf_live_error();
            live_session.active=false;live_session.repaired=false;(void)sf_live_end();
            bool pending=sf_live_pending();live_session.until=0;
            helper_log("stream %s (step %d, code %d, %d ms)%s",starting?"could not start":"stopped at a check",
                       failed_step,failed_code,took,pending?" (settings not restored)":"");
            pthread_mutex_unlock(&pair_lock);
            error_response(fd,409,pending?"live_recovery":"live_failed");return;
        }
        if(starting) {
            live_session.started=now;
            if(repaired)helper_log("stream started (%s, %d ms)",live_words(),took);
            else helper_log("stream started (live repair not used: step %d, code %d, %d ms)",sf_live_step(),sf_live_error(),took);
        }
        live_session.active=true;live_session.guest=guest;live_session.repaired=repaired;live_session.until=now+SF_LIVE_TTL;live_session.check_at=now+1;
        char body[128];snprintf(body,sizeof body,"{\"state\":\"active\",\"renew_after\":10,%s}",live_fields(repaired));
        pthread_mutex_unlock(&pair_lock);
        response(fd,200,"application/json",body);return;
    }
    if (!strcmp(r.path,"/v1/prepare") || !strcmp(r.path,"/v1/restore")) {
        // An active stream blocks account changes even when its live repair was skipped.
        pthread_mutex_lock(&pair_lock);bool busy=pairing.running||live_session.active||sf_live_pending();pthread_mutex_unlock(&pair_lock);
        if(busy){error_response(fd,409,"busy");return;}
        int restore=!strcmp(r.path,"/v1/restore");
        const char *error;
        if(!strcmp(r.method,"GET")) {
            char proof[65],fields[768],body[1200];int new_identity=0,recovering=0;
            error=sf_prepare_review(&user,restore,proof,&new_identity,&recovering);
            if(!error) {
                user_json(&user,fields,sizeof fields);
                snprintf(body,sizeof body,"{%s,\"proof\":\"%s\",\"new_identity\":%s,\"recovering\":%s}",fields,proof,new_identity?"true":"false",recovering?"true":"false");
                response(fd,200,"application/json",body);return;
            }
        } else {
            error=sf_prepare_commit(&user,restore,r.proof);
            if(!error) {
                helper_log("account setup: %s",restore?"settings restored":"settings saved");
                response(fd,200,"application/json","{\"state\":\"settings_saved\"}");return;
            }
        }
        /* The helper's own fixed error names, with the registry key, step and code behind them. */
        helper_log("account setup: %s %s failed (%s, key %d, step %d, code %d)",restore?"restore":"setup",
                   !strcmp(r.method,"GET")?"review":"save",error,sf_preparation_error_key(),
                   sf_preparation_error_step(),sf_preparation_native_error());
        error_response(fd,409,error);return;
    }
    if (!strcmp(r.path,"/v1/pair")) {
        if (preparation_pending) { error_response(fd,409,"recovery_required"); return; }
        if (!user.account) { error_response(fd,409,"activation_required"); return; }
        if (!user.enabled) { error_response(fd,409,"remote_play_disabled"); return; }
        pthread_mutex_lock(&pair_lock);
        if (!strcmp(r.method,"POST")) {
            if (pairing.running||live_session.active) { pthread_mutex_unlock(&pair_lock); error_response(fd,409,"busy"); return; }
            if(sf_live_pending()){pthread_mutex_unlock(&pair_lock);error_response(fd,409,"live_recovery");return;}
            if(!r.proof[0]||!equal(r.proof,live_session.proof)||monotonic_seconds()>=live_session.until||!same_identity(&user,&live_session.user)) {
                pthread_mutex_unlock(&pair_lock);error_response(fd,409,"session_expired");return;
            }
            /* Invalidate an unused playback review before pairing takes ownership. */
            live_session.proof[0]=0;live_session.until=0;
            bool repaired;
            int ready=live_acquire(&user,&repaired);
            if(ready){
                pairing.state=4;pairing.error=ready;bool pending=sf_live_pending();
                helper_log("pairing could not start (step %d, code %d)%s",sf_live_step(),sf_live_error(),pending?" (settings not restored)":"");
                pthread_mutex_unlock(&pair_lock);error_response(fd,409,pending?"live_recovery":"live_failed");return;
            }
            pairing.running=true; pairing.cancel=false; pairing.error=0; pairing.pin=0; pairing.state=1; pairing.user=user; pairing.guest=guest;
            if(repaired)helper_log("pairing started (%s)",live_words());
            else helper_log("pairing started (live repair not used: step %d, code %d)",sf_live_step(),sf_live_error());
            char started[128];snprintf(started,sizeof started,"{\"state\":\"preparing\",%s}",live_fields(repaired));
            pthread_t thread;
            int e=roomy_thread(&thread,pair_worker);
            if (e) { pairing.running=false; pairing.state=4; pairing.error=e;(void)sf_live_end();helper_log("pairing failed (code %d)",e); }
            else pthread_detach(thread);
            pthread_mutex_unlock(&pair_lock);
            if (e) error_response(fd,500,"native_error");
            else response(fd,202,"application/json",started);
            return;
        }
        if ((pairing.state == 1 || pairing.state == 2 || pairing.state == 3) &&
            (pairing.user.id != user.id || pairing.user.slot != user.slot || pairing.user.account != user.account)) {
            pthread_mutex_unlock(&pair_lock); error_response(fd,409,"user_changed"); return;
        }
        char body[1024], fields[768]; user_json(&user,fields,sizeof fields);
        int state=pairing.state, error=pairing.error;
        if(state==2)snprintf(body,sizeof body,"{\"state\":\"ready\",\"pin\":\"%08u\",%s}",pairing.pin,fields);
        else snprintf(body,sizeof body,"{\"state\":\"%s\",%s}",state==3?"complete":"preparing",fields);
        pthread_mutex_unlock(&pair_lock);
        if (state==4 || state==5 || state==6 || state==0)
            error_response(fd,409,state==4?(error==-ESTALE?"user_changed":"native_error"):"expired");
        else response(fd,200,"application/json",body);
        return;
    }
    error_response(fd,404,"route");
}
/* What the relay needs of the helper (relay.h): Remote Play for itself, and the PS5's own pairing. */
static bool relay_pairing;
void relay_log(const char *text, int code) { if (code) helper_log("%s (%d)", text, code); else helper_log("%s", text); }
void relay_address(char address[16]) { if (sf_local_address(address)) address[0] = 0; }
void relay_keys_path(char path[300]) { char dir[256]; helper_folder(dir); snprintf(path, 300, "%s/screen-key", dir); }
void relay_user(char identity[65], uint8_t account[8]) {
    pthread_mutex_lock(&pair_lock); struct sf_user user = live_session.user; pthread_mutex_unlock(&pair_lock);
    snprintf(identity, 65, "%d-%016llx", user.id, (unsigned long long)user.account);
    for (int i = 0; i < 8; i++) account[i] = (uint8_t)(user.account >> (8 * i));
}
/* With pair_lock held. */
static int relay_take(const struct sf_user *user) {
    bool repaired; int e = live_acquire(user, &repaired);
    if (e) { helper_log("screen: Remote Play could not be prepared (step %d, code %d)", sf_live_step(), sf_live_error()); (void)sf_live_end(); return RELAY_CONNECTION; }
    { struct sf_user front, logged; int seen = sf_user(&front), in = sf_logged_in_user(user->id, &logged);
      helper_log("screen: signs in as profile %d (%s, %s), Remote Play permission %s (step %d, code %d)", user->slot, !seen && front.id == user->id ? "in front" : "behind",
                 in ? "logged out" : "logged in", repaired ? "on" : "not changed", sf_live_step(), sf_live_error()); }
    double now = monotonic_seconds();
    live_session.user = *user; live_session.active = true; live_session.guest = RELAY; live_session.repaired = repaired;
    live_session.started = now; live_session.until = now + SF_LIVE_TTL; live_session.check_at = now + 1; live_session.proof[0] = 0;
    return RELAY_OK;
}
/* The profile the screen for everyone plays as. It stays the same whoever is in front on the TV:
 * the one the owner chose, or else the first one used. */
static double choosing = -100;       /* when the owner chose a profile for the screen */
static void screen_profile_path(char path[300]) { char dir[256]; helper_folder(dir); snprintf(path, 300, "%s/screen-profile", dir); }
static bool screen_profile(struct sf_user *user) {
    char path[300]; int id = 0; unsigned long long account = 0;
    screen_profile_path(path);
    FILE *file = fopen(path, "r");
    if (!file) return false;
    bool read = fscanf(file, "%d %llx", &id, &account) == 2;
    fclose(file);
    return read && !sf_known_user(id, user) && user->account == account && account;
}
static bool set_screen_profile(const struct sf_user *user) {
    char path[300]; screen_profile_path(path);
    int fd = open(path, O_WRONLY|O_CREAT|O_TRUNC|O_NOFOLLOW, 0600);
    FILE *file = fd >= 0 ? fdopen(fd, "w") : NULL;
    if (!file) { if (fd >= 0) close(fd); return false; }
    fprintf(file, "%d %llx\n", user->id, (unsigned long long)user->account);
    return !fclose(file);
}
static void identity_of(const struct sf_user *user, char out[65]) { snprintf(out, 65, "%d-%016llx", user->id, (unsigned long long)user->account); }
/* Whether the screen is paired with this profile. */
static bool screen_paired(const struct sf_user *user) {
    char path[300], mine[65], who[65]; bool found = false;
    identity_of(user, mine); relay_keys_path(path);
    FILE *file = fopen(path, "r");
    while (file && !found && fscanf(file, "%64s %*s %*s", who) == 1) found = !strcmp(who, mine);
    if (file) fclose(file);
    return found;
}
/* A paired profile that is not the one in front on the TV. */
static bool other_paired(int front, struct sf_user *user) {
    char path[300], who[65]; bool found = false;
    relay_keys_path(path);
    FILE *file = fopen(path, "r");
    while (file && !found && fscanf(file, "%64s %*s %*s", who) == 1) {
        int id = atoi(who); char mine[65];
        if (id == front || sf_known_user(id, user)) continue;
        identity_of(user, mine); found = !strcmp(who, mine);
    }
    if (file) fclose(file);
    return found;
}
/* The PS5 turns off the controller of the profile Remote Play signs in as, and ends Remote Play
 * when that profile is taken back. So the screen leaves the TV's profile alone when it can. */
static bool screen_user(struct sf_user *user) {
    struct sf_user front, other;
    bool chosen = screen_profile(user), seen = !sf_user(&front);
    if (!chosen) { if (!seen) return false; *user = front; }
    if (seen && user->id == front.id && other_paired(front.id, &other)) *user = other;
    return true;
}
/* The profile open on the TV becomes the screen's. */
static int screen_here(void) {
    struct sf_user user;
    if (sf_user(&user)) return -1;
    if ((!user.account || !user.enabled) && sf_preparation_available()) {
        /* A new local profile: the same account setup as the computer app's, with its backup. */
        char proof[65]; int identity = 0, recovering = 0;
        pthread_mutex_lock(&pair_lock); bool busy = pairing.running || live_session.active || sf_live_pending(); pthread_mutex_unlock(&pair_lock);
        const char *error = busy ? "busy" : sf_prepare_review(&user, 0, proof, &identity, &recovering);
        if (!error) error = sf_prepare_commit(&user, 0, proof);
        helper_log("account setup for the screen: %s", error ? error : "settings saved");
        if (error) return -1;
        set_up = user.id;
        return 0;
    }
    if (!user.account || !user.enabled || !set_screen_profile(&user)) return -1;
    helper_log("screen: it uses profile %d now", user.slot);
    choosing = monotonic_seconds();
    relay_again(); if (screen_shared) relay_warm();
    return 0;
}
int relay_lease_here(void) {
    struct sf_user user;
    if (sf_user(&user) || !user.account || !user.enabled || sf_preparation_pending(&user)) return RELAY_SETUP;
    pthread_mutex_lock(&pair_lock);
    int why = pairing.running || live_session.active || sf_live_pending() ? RELAY_BUSY : relay_take(&user);
    pthread_mutex_unlock(&pair_lock);
    return why;
}
void relay_prepared(int why) {
    struct sf_user front, other; char words[900]; int lang = notify_lang;
    helper_log("screen: preparing a profile %s (%d)", why ? "failed" : "worked", why);
    if (why || sf_user(&front)) return;
    if (other_paired(front.id, &other)) {
        fill(words, sizeof words, T("The friends' screen is ready with the profile {name}. Go back to yours and play."), "{name}", front.name);
        sf_notify(words);
    } else sf_notify(T("One more step for friends to see the screen while you play: log in once with another profile on this TV."));
}
int relay_profile(void) {
    struct sf_user front;
    pthread_mutex_lock(&pair_lock); struct sf_user user = live_session.user; pthread_mutex_unlock(&pair_lock);
    if (!sf_user(&front) && same_identity(&front, &user)) return RELAY_OK;
    helper_log("screen: profile %d is not paired yet and is not in front on the PS5", user.slot);
    return RELAY_SETUP;
}
void relay_quality_path(char path[300]) { char dir[256]; helper_folder(dir); snprintf(path, 300, "%s/screen-quality", dir); }
void relay_way_path(char path[300]) { char dir[256]; helper_folder(dir); snprintf(path, 300, "%s/screen-way", dir); }
bool relay_dropped(void) {
    char words[512]; int lang = notify_lang; struct sf_user front;
    pthread_mutex_lock(&pair_lock); struct sf_user user = live_session.user; pthread_mutex_unlock(&pair_lock);
    if (sf_user(&front)) return true;
    helper_log("screen: the PS5 ended it, profile %d was in front and the screen used profile %d", front.slot, user.slot);
    if (front.id != user.id) return true;
    fill(words, sizeof words, T("The friends' screen plays as {name}. Use another profile on the TV so it does not stop."), "{name}", user.name);
    sf_notify(words);
    return false;
}
int relay_lease(void) {
    struct sf_user user;
    /* Just chosen on the page: that one, though it is in front, to pair it. */
    bool now = monotonic_seconds() - choosing < 60 && screen_profile(&user);
    if ((!now && !screen_user(&user)) || !user.account || !user.enabled || sf_preparation_pending(&user)) return RELAY_SETUP;
    pthread_mutex_lock(&pair_lock);
    int why = pairing.running || live_session.active || sf_live_pending() ? RELAY_BUSY : relay_take(&user);
    pthread_mutex_unlock(&pair_lock);
    struct sf_user front; static double told = -600;
    if (why == RELAY_OK && !now && !sf_user(&front) && front.id == user.id && monotonic_seconds() - told > 300) {
        int lang = notify_lang; told = monotonic_seconds();
        sf_notify(T("The friends' screen is using your profile, so your controller turns off. Log in once with another profile on this TV, and this stops."));
    }
    return why;
}
/* Boot guard, as link_guard's: the marker is there while the screen is being started. */
static void screen_marker(char path[300]) { char dir[256]; helper_folder(dir); snprintf(path, 300, "%s/screen-starting", dir); }
void relay_guard(bool on) {
    char path[300]; screen_marker(path);
    if (!on) { unlink(path); return; }
    int fd = open(path, O_WRONLY|O_CREAT|O_TRUNC|O_NOFOLLOW, 0600); if (fd >= 0) close(fd);
}
void relay_worked(void) {
    struct sf_user chosen;
    pthread_mutex_lock(&pair_lock); struct sf_user user = live_session.user; pthread_mutex_unlock(&pair_lock);
    if (!screen_profile(&chosen)) set_screen_profile(&user);
}
bool relay_lease_kept(void) {
    pthread_mutex_lock(&pair_lock);
    bool kept = relay_pairing || (live_session.active && live_session.guest == RELAY);
    if (kept && !relay_pairing) live_session.until = monotonic_seconds() + SF_LIVE_TTL;
    pthread_mutex_unlock(&pair_lock);
    return kept;
}
void relay_release(void) {
    pthread_mutex_lock(&pair_lock);
    if (live_session.active && live_session.guest == RELAY) { live_session.active = false; live_session.guest = 0; live_session.until = 0; (void)sf_live_end(); }
    pthread_mutex_unlock(&pair_lock);
}
int relay_pin(uint32_t *pin) {
    pthread_t thread;
    pthread_mutex_lock(&pair_lock);
    if (!live_session.active || live_session.guest != RELAY || pairing.running) { pthread_mutex_unlock(&pair_lock); return RELAY_BUSY; }
    /* The pairing worker gives the live settings back when it ends, so they are its own meanwhile. */
    relay_pairing = true; live_session.active = false;
    pairing.running = true; pairing.cancel = false; pairing.error = 0; pairing.pin = 0; pairing.state = 1; pairing.user = live_session.user; pairing.guest = RELAY;
    int e = roomy_thread(&thread, pair_worker);
    if (e) { pairing.running = false; pairing.state = 4; } else pthread_detach(thread);
    pthread_mutex_unlock(&pair_lock);
    for (int i = 0; !e && i < 200; i++) {
        pthread_mutex_lock(&pair_lock); int state = pairing.state; *pin = pairing.pin; pthread_mutex_unlock(&pair_lock);
        if (state == 2) return RELAY_OK;
        if (state != 1) break;
        usleep(100000);
    }
    relay_pin_done();
    return RELAY_PAIRING;
}
void relay_pin_done(void) {
    bool running = true;
    pthread_mutex_lock(&pair_lock); pairing.cancel = true; pthread_mutex_unlock(&pair_lock);
    for (int i = 0; running && i < 200; i++) { usleep(50000); pthread_mutex_lock(&pair_lock); running = pairing.running; pthread_mutex_unlock(&pair_lock); }
    pthread_mutex_lock(&pair_lock);
    pairing.guest = 0;
    struct sf_user user = live_session.user;
    if (!running && !live_session.active) (void)relay_take(&user);
    relay_pairing = false;
    pthread_mutex_unlock(&pair_lock);
}
/* The trust code, also in trust-code.txt beside helper.log, for a PS5 without a screen:
 * read it with a file or FTP app. Rewritten at each start and removed on a clean exit. */
static void trust_code_path(char path[300]) {
    char dir[256];
    helper_folder(dir);
    snprintf(path, 300, "%s/trust-code.txt", dir);
}
static void save_trust_code(void) {
    char dir[256], path[300], temporary[310], line[8];
    helper_folder(dir);
    trust_code_path(path);
    if (mkdir(dir, 0700) && errno != EEXIST) { helper_log("trust code file: no folder (errno %d)", errno); return; }
    snprintf(temporary, sizeof temporary, "%s.new", path);
    char code[7]; current_code(code);
    int length = snprintf(line, sizeof line, "%s\n", code);
    int fd = open(temporary, O_WRONLY|O_CREAT|O_TRUNC|O_NOFOLLOW, 0600);
    bool saved = fd >= 0 && write(fd, line, (size_t)length) == length && !fsync(fd);
    int error = errno;
    if (fd >= 0) close(fd);
    if (!saved || rename(temporary, path)) {
        if (saved) error = errno;
        unlink(temporary);
        helper_log("trust code file not saved (errno %d)", error);
    }
}
/* How far a start got, for an unofficial build only: the release's log is unchanged. */
#define START_STEP(...) do { if (*SF_BUILD) helper_log("start: " __VA_ARGS__); } while (0)
/* A crash is written down before the PS5 ends the helper: the signal, and where in the program. */
int main(void);
static int crash_log = -1;
static void crashed(int sig, siginfo_t *info, void *context) {
    char line[160]; uintptr_t at = 0;
#if defined(__FreeBSD__) && defined(__x86_64__)
    at = (uintptr_t)((ucontext_t *)context)->uc_mcontext.mc_rip;
#else
    (void)context;
#endif
    int n = snprintf(line, sizeof line, "[%ld] crashed: signal %d, place %ld from main, address %s\n", (long)time(NULL), sig,
                     at ? (long)(at - (uintptr_t)&main) : 0L, !info || !info->si_addr ? "none" : "given");
    if (crash_log >= 0 && write(crash_log, line, (size_t)n) < 0) {}
    signal(sig, SIG_DFL); raise(sig);
}
static void watch_for_crashes(void) {
    char path[300], old[304]; log_paths(path, old);
    crash_log = open(path, O_WRONLY|O_CREAT|O_APPEND|O_NOFOLLOW, 0600);
    struct sigaction action = {0};
    action.sa_sigaction = crashed; action.sa_flags = SA_SIGINFO; sigemptyset(&action.sa_mask);
    const int signals[] = {SIGSEGV, SIGBUS, SIGILL, SIGFPE, SIGABRT, SIGSYS};
    for (size_t i = 0; i < sizeof signals / sizeof *signals; i++) sigaction(signals[i], &action, NULL);
}
static int open_listener(void) {
    int server=socket(AF_INET,SOCK_STREAM,0);
    if(server<0)return -1;
    int yes=1; setsockopt(server,SOL_SOCKET,SO_REUSEADDR,&yes,sizeof yes);
    struct sockaddr_in address={.sin_family=AF_INET,.sin_port=htons(SF_PORT),.sin_addr={.s_addr=htonl(INADDR_ANY)}};
#if defined(SF_TEST) && !defined(SF_TEST_ANY)
    address.sin_addr.s_addr=htonl(INADDR_LOOPBACK);
#endif
    if(bind(server,(struct sockaddr *)&address,sizeof address) || listen(server,8)){int error=errno;close(server);errno=error;return -1;}
    return server;
}
/* Connections whose request has not come yet. */
#define WAITING_MAX 24
static struct { int fd; struct sockaddr_in peer; double since; } waiting[WAITING_MAX];
static int waiting_count;
int main(void) {
    signal(SIGPIPE,SIG_IGN);
    signal(SIGTERM,stop_signal);signal(SIGINT,stop_signal);
    char firmware[8];sf_firmware(firmware);
    /* An unofficial build says so before anything that depends on the console: a start
     * that stops later then shows how far it got, in the log and on the screen. */
    if(*SF_BUILD){
        char starting[128];snprintf(starting,sizeof starting,"Upvo remote " SF_VERSION SF_BUILD ": starting on firmware %s",firmware);
        sf_notify(starting);
        int state=sf_backup_directory();if(state>=0)close(state);
        START_STEP("firmware %s",firmware);
    }
    int lang=notify_lang=language_index(sf_language());
    START_STEP("language read");
    int server=open_listener(),error=server<0?errno:0;
    START_STEP("listener %s (errno %d)",server<0?"failed":"open",error);
#if defined(SF_TEST) && !defined(SF_TEST_ANY)
    if(server>=0)relay_open_port(SF_PORT,true);
#else
    if(server>=0)relay_open_port(SF_PORT,false);
#endif
    if(server<0){
        char failed[1024];
        fill(failed,sizeof failed,error==EADDRINUSE
            ? T("Upvo remote {version} did not start: its port is already in use. Stop the running Upvo remote helper or fully restart the PS5, reload the jailbreak, then run this helper. Reinstalling does not stop the old helper.")
            : T("Upvo remote {version} could not start its network service."),"{version}",SF_VERSION);
        sf_notify(failed);
        return 1;
    }
    if(sf_name_process())sf_notify(T("Upvo remote could not label its process. Restart the PS5 before replacing the helper."));
    new_code();
    char message[768],trust_line[256],local_address[16];
    int address_ok=!sf_local_address(local_address);
    START_STEP("local address %s",address_ok?"read":"not available");
    fill(trust_line,sizeof trust_line,T("Trust this computer with code {code}"),"{code}",trust_code);
    snprintf(message,sizeof message,"Upvo remote " SF_VERSION SF_BUILD "\n%s\nPS5 IP: %s\n%s",trust_line,
             address_ok?local_address:T("check PS5 network settings"),T("Open Upvo remote on your computer to connect."));
    /* The launcher's setup may move an old state folder into place first; the code file goes in it. */
    sf_install_launcher();
    START_STEP("launcher step done");
    save_trust_code();
    /* A start with no "stopped" line before it: the helper was ended without a clean exit, as a PS5 restart does. */
    helper_log("started " SF_VERSION SF_BUILD " on firmware %s",firmware);
    sf_notify(message);
    watch_for_crashes();
    char screen[300]; screen_marker(screen);
    bool screen_crashed=!access(screen,F_OK);
    if(screen_crashed){
        /* The screen ended the helper, not Orbit Link: only the screen stays off, until the owner turns it on. */
        char marker[300];link_marker(marker);unlink(marker);unlink(screen);screen_shared=false;
        helper_log("screen left off: the helper ended while it last started");
        sf_notify(T("Upvo remote: showing the screen to friends stopped the helper, so it is off. Friends can still play with their controllers."));
    }
    if(link_saved()){
        char dir[256],marker[300];sf_link_directory(dir);link_marker(marker);
        if(!access(marker,F_OK)){
            /* Set the saved setup aside, so no later call starts the same engine again. */
            char saved[300],aside[310];snprintf(saved,sizeof saved,"%s/orbit-link.json",dir);snprintf(aside,sizeof aside,"%s.stopped",saved);
            rename(saved,aside);unlink(marker);
            helper_log("play away from home left off: the helper ended while it last started");
            sf_notify(T("Upvo remote: play away from home stopped the helper when it last started, so it is off. Turn it on again in Upvo remote at home."));
        }
        else{
            link_guard_begin();
            if(orbit_link_start(dir)){helper_log("play away from home could not start");sf_notify(T("Upvo remote could not start play away from home."));}
            else {
                /* The friend code is ready before anyone looks for it. */
                char code[32];
                helper_log("play away from home started");
                want_code(code);
            }
        }
    }
    while(!stopping){
        live_tick();
        room_tick();
        keep_screen();
        prepare_profiles();
        link_guard_tick();
        /* A connection waits here until its request begins to arrive, so a slow one, as over a
         * phone's network, never holds the others. */
        struct pollfd ready_fds[1+WAITING_MAX]={{.fd=server,.events=POLLIN}};
        for(int i=0;i<waiting_count;i++)ready_fds[1+i]=(struct pollfd){.fd=waiting[i].fd,.events=POLLIN};
        int polled=waiting_count,ready=poll(ready_fds,1+(nfds_t)polled,250);
        if(ready<0&&errno==EINTR)continue;
        double moment=monotonic_seconds();int kept=0;
        for(int i=0;i<polled;i++) {
            if(ready>0&&ready_fds[1+i].revents) {handle(waiting[i].fd,&waiting[i].peer);close(waiting[i].fd);}
            else if(moment-waiting[i].since>5)close(waiting[i].fd);
            else waiting[kept++]=waiting[i];
        }
        waiting_count=kept;
        if(!ready||(ready>0&&!ready_fds[0].revents)||waiting_count==WAITING_MAX)continue;
        struct sockaddr_in peer; socklen_t len=sizeof peer;
        int fd=ready>0?accept(server,(struct sockaddr *)&peer,&len):-1;
        if(fd<0&&ready>0&&(errno==EINTR||errno==EAGAIN||errno==EWOULDBLOCK||errno==ECONNABORTED))continue;
        if(fd<0){
            /* A network change can leave the listening socket unusable; open it again. */
            helper_log("listening socket failed (%s, errno %d); reopening",ready<0?"poll":"accept",errno);
            close(server);
            while(!stopping&&(server=open_listener())<0){live_tick();link_guard_tick();sleep(1);}
            if(server>=0)helper_log("listening again");
            continue;
        }
        struct timeval timeout={.tv_sec=4};
        setsockopt(fd,SOL_SOCKET,SO_SNDTIMEO,&timeout,sizeof timeout);
        waiting[waiting_count].fd=fd;waiting[waiting_count].peer=peer;waiting[waiting_count++].since=monotonic_seconds();
    }
    for(int i=0;i<waiting_count;i++)close(waiting[i].fd);
    relay_stop();
    room_stop();
    pthread_mutex_lock(&pair_lock);pairing.cancel=true;pthread_mutex_unlock(&pair_lock);
    for(;;){pthread_mutex_lock(&pair_lock);bool running=pairing.running;pthread_mutex_unlock(&pair_lock);if(!running)break;usleep(10000);}
    /* The code dies with this helper; removed while it still holds the port, so a helper
     * started next can't have saved its own code yet. */
    char code_file[300];trust_code_path(code_file);unlink(code_file);
    int unrestored=sf_live_end();close(server);
    helper_log("stopped%s",unrestored?" (settings not restored)":"");
    /* A clean exit is not a crash: let Orbit Link start at the next launch. */
    char marker[300];link_marker(marker);unlink(marker);
    return 0;
}
