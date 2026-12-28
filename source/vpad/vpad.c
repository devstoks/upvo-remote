/* SPDX-License-Identifier: GPL-3.0-or-later */
/* Origem, autores e o que mudou: vpad.h. */
#include "vpad.h"
#include <arpa/inet.h>
#include <ctype.h>
#include <dlfcn.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <stddef.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/types.h>
#include <time.h>
#include <unistd.h>

typedef struct { uint16_t x, y; uint8_t id, reserved[3]; } pad_touch;
/* O estado de um controle como o sistema o lê: 120 bytes. */
typedef struct {
    uint32_t buttons;
    uint8_t lx, ly, rx, ry, l2, r2, padding[2];
    float orientation[4], acceleration[3], velocity[3];
    struct { uint8_t count, reserved[3]; uint32_t reserved2; pad_touch touch[2]; } touch;
    uint8_t connected;
    uint64_t timestamp;
    uint8_t extension[16];
    uint8_t connected_count, reserved[2], unique_length, unique[12];
} pad_data;
_Static_assert(sizeof(pad_data) == 120, "pad_data");
_Static_assert(offsetof(pad_data, touch) == 52 && offsetof(pad_data, timestamp) == 80, "pad_data");

#define DUALSENSE 3
int32_t scePadInit(void);
int32_t scePadSetProcessPrivilege(int32_t);
int32_t scePadVirtualDeviceAddDevice(void *, int32_t);
int32_t scePadVirtualDeviceInsertData(int32_t, const void *);
int32_t scePadVirtualDeviceDeleteDevice(int32_t);
uint64_t kernel_get_ucred_authid(pid_t);
int32_t kernel_set_ucred_authid(pid_t, uint64_t);
int32_t kernel_get_ucred_caps(pid_t, uint8_t[16]);
int32_t kernel_set_ucred_caps(pid_t, const uint8_t[16]);

static int32_t (*bind_device)(uint64_t, int32_t);
static uint64_t own_authid;
static uint8_t own_caps[16];
static int raised, ready;
static struct { int live; int32_t handle; } slots[VPAD_MAX];

static long now_ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

static int credentials(uint64_t authid, const uint8_t caps[16]) {
    uint8_t now[16];
    pid_t me = getpid();
    return kernel_set_ucred_authid(me, authid) == 0 && kernel_set_ucred_caps(me, caps) == 0 &&
           kernel_get_ucred_authid(me) == authid && kernel_get_ucred_caps(me, now) == 0 && !memcmp(now, caps, 16);
}

/* O MBus só atende serviços do sistema. Só este processo muda, e tudo volta ao que era no fim. */
static int raise_credentials(void) {
    uint8_t all[16];
    if (raised) return 1;
    own_authid = kernel_get_ucred_authid(getpid());
    if (!own_authid || kernel_get_ucred_caps(getpid(), own_caps)) return 0;
    memset(all, 0xff, sizeof all);
    if (!credentials(0x3800000000010003ull, all)) { credentials(own_authid, own_caps); return 0; }
    return raised = 1;
}

int vpad_start(vpad_result *result) {
    static const char *const names[] = {"/system/common/lib/libSceMbus.sprx", "libSceMbus.sprx"};
    void *library = NULL;
    memset(result, 0, sizeof *result);
    if (ready) return 0;
    result->step = VPAD_CREDENTIALS;
    if (!raise_credentials()) return -1;
    /* libScePad usa a libSceMbus: ela entra antes da primeira chamada scePad. */
    result->step = VPAD_MBUS;
    for (unsigned i = 0; i < 2 && !library; i++) library = dlopen(names[i], RTLD_NOW | RTLD_GLOBAL);
    if (library) *(void **)&bind_device = dlsym(library, "sceMbusBindDeviceWithUserId");
    if (!bind_device) return -1;
    result->step = VPAD_INIT;
    if ((result->code = scePadInit())) return -1;
    result->code = scePadSetProcessPrivilege(1);   /* as chamadas seguintes dizem seus próprios erros */
    result->step = VPAD_OK;
    ready = 1;
    return 0;
}

/* O registro do sistema é o único lugar que diz qual aparelho o controle virtual virou. O
 * servidor do HEN o repete na porta 3232; sem ele, /dev/klog é lido só durante a criação. */
static int open_log(void) {
    struct sockaddr_in at = {.sin_family = AF_INET, .sin_port = htons(3232)};
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    at.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (fd >= 0) {
        if (!connect(fd, (struct sockaddr *)&at, sizeof at)) {
            fcntl(fd, F_SETFL, fcntl(fd, F_GETFL) | O_NONBLOCK);
            return fd;
        }
        close(fd);
    }
    return open("/dev/klog", O_RDONLY | O_NONBLOCK);
}

static uint64_t virtual_device(const char *line) {
    const char *at = strstr(line, "DeviceId"), *battery = strstr(line, "capabilityBattery:");
    uint64_t value = 0;
    if (!at || !strstr(line, "DEVICE_ADDED") || !strstr(line, "type:1") || !strstr(line, "subType:22")) return 0;
    if (battery && battery[18] != '0') return 0;     /* um controle de verdade tem bateria */
    for (at += 8; *at == ':' || *at == '=' || *at == ' '; at++) { }
    if (at[0] == '0' && (at[1] | 32) == 'x') at += 2;
    for (int digits = 0; isxdigit((unsigned char)*at) && digits < 16; at++, digits++)
        value = value << 4 | (uint64_t)(*at <= '9' ? *at - '0' : (*at | 32) - 'a' + 10);
    return value;
}

typedef struct { char text[1024]; size_t length; } log_line;

static void read_log(int fd, log_line *line, vpad_result *result) {
    char part[1024];
    ssize_t n;
    for (int rounds = 0; rounds < 16 && (n = read(fd, part, sizeof part)) > 0; rounds++)
        for (ssize_t i = 0; i < n; i++) {
            if (part[i] != '\n' && line->length < sizeof line->text - 1) { line->text[line->length++] = part[i]; continue; }
            line->text[line->length] = 0;
            line->length = 0;
            uint64_t device = result ? virtual_device(line->text) : 0;
            if (device && device != result->device) { if (!result->candidates++) result->device = device; }
        }
}

int vpad_add(int slot, int32_t user, vpad_result *result) {
    int32_t request[8] = {sizeof request, 1};
    log_line line = {.length = 0};
    long started, found = 0;
    int fd;
    memset(result, 0, sizeof *result);
    result->step = VPAD_SLOT;
    if (!ready || slot < 0 || slot >= VPAD_MAX || slots[slot].live) return -1;
    result->step = VPAD_KLOG;
    if ((fd = open_log()) < 0) return -1;
    usleep(150000);                 /* o servidor manda antes o que já tinha */
    read_log(fd, &line, NULL);
    for (int i = 2; i < 8; i++) request[i] = (int32_t)0xDEADBEEF;
    /* A resposta não é um identificador e pode dizer erro mesmo quando o controle é criado. */
    result->code = scePadVirtualDeviceAddDevice(request, DUALSENSE);
    for (started = now_ms(); now_ms() - started < 3000; usleep(10000)) {
        read_log(fd, &line, result);
        if (result->candidates && !found) found = now_ms();
        if (found && now_ms() - found > 300) break;      /* houve tempo para um segundo candidato */
    }
    close(fd);
    /* Na dúvida, não mexe em nada: só um aparelho identificado sem dúvida é usado ou removido. */
    result->step = result->candidates ? VPAD_AMBIGUOUS : VPAD_NOT_FOUND;
    if (result->candidates != 1) return -1;
    int32_t handle = (int32_t)(uint32_t)result->device;
    if (user != VPAD_NO_USER) {
        result->step = VPAD_BIND;
        if ((result->bind = bind_device(result->device, user))) { scePadVirtualDeviceDeleteDevice(handle); return -1; }
    }
    slots[slot].handle = handle;
    slots[slot].live = 1;
    result->step = VPAD_OK;
    return 0;
}

int vpad_live(int slot) { return slot >= 0 && slot < VPAD_MAX && slots[slot].live; }

int vpad_feed(int slot, const vpad_state *state) {
    pad_data data;
    struct timespec t;
    if (!vpad_live(slot)) return -1;
    memset(&data, 0, sizeof data);
    data.buttons = state->buttons | (state->l2 > 30 ? VPAD_L2 : 0) | (state->r2 > 30 ? VPAD_R2 : 0);
    data.lx = state->lx; data.ly = state->ly; data.rx = state->rx; data.ry = state->ry;
    data.l2 = state->l2; data.r2 = state->r2;
    data.orientation[3] = 1;
    data.acceleration[1] = -1;      /* parado e na horizontal */
    data.connected = data.connected_count = 1;
    clock_gettime(CLOCK_MONOTONIC, &t);
    data.timestamp = (uint64_t)t.tv_sec * 1000000 + (uint64_t)t.tv_nsec / 1000;
    int32_t code = scePadVirtualDeviceInsertData(slots[slot].handle, &data);
    if (code) slots[slot].live = 0; /* recusado: pode não ser mais nosso */
    return code;
}

void vpad_remove(int slot) {
    if (!vpad_live(slot)) return;
    scePadVirtualDeviceDeleteDevice(slots[slot].handle);
    slots[slot].live = 0;
}

void vpad_stop(void) {
    for (int i = 0; i < VPAD_MAX; i++) vpad_remove(i);
    if (raised && credentials(own_authid, own_caps)) raised = 0;
    ready = 0;
}
