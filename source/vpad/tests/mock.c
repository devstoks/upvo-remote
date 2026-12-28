/* SPDX-License-Identifier: GPL-3.0-or-later
 * Um PS5 de mentira para testar vpad.c e a sonda no computador: o registro do sistema na porta
 * 3232 e as funções do console, que anotam o que receberam. */
#include <arpa/inet.h>
#include <dlfcn.h>
#include <poll.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/types.h>
#include <unistd.h>
uint64_t authid = 0x1111; uint8_t caps[16] = {7};
int refuse_credentials, extra_line, silent, bind_code, insert_code, deleted, bound_user, frames[8], clients;
uint32_t buttons[8]; static int next_device = 1, log_fd[8];
uint64_t kernel_get_ucred_authid(pid_t p) { (void)p; return authid; }
int32_t kernel_set_ucred_authid(pid_t p, uint64_t v) { (void)p; if (!refuse_credentials || v == 0x1111) authid = v; return 0; }
int32_t kernel_get_ucred_caps(pid_t p, uint8_t c[16]) { (void)p; memcpy(c, caps, 16); return 0; }
int32_t kernel_set_ucred_caps(pid_t p, const uint8_t c[16]) { (void)p; memcpy(caps, c, 16); return 0; }
int32_t scePadInit(void) { return 0; }
int32_t scePadSetProcessPrivilege(int32_t v) { (void)v; return 0; }
static void put(const char *line) { for (int i = 0; i < clients; i++) if (send(log_fd[i], line, strlen(line), MSG_NOSIGNAL) < 0) { } }
int32_t scePadVirtualDeviceAddDevice(void *q, int32_t type) {
    char line[256];
    if (type != 3 || ((int32_t *)q)[0] != 32 || ((int32_t *)q)[1] != 1) return -1;
    put("<118> outra coisa DEVICE_ADDED [DeviceId:0x99][type:1][subType:22][capabilityBattery:1]\n");
    for (int i = 0; !silent && i <= extra_line; i++) {
        snprintf(line, sizeof line, "SCE_MBUS_EVENT_DEVICE_ADDED [DeviceId:0x500%02x][type:1][subType:22][capabilityBattery:0]\n", next_device++);
        put(line);
    }
    return (int32_t)0x803B0006;
}
int32_t scePadVirtualDeviceInsertData(int32_t h, const void *d) { int i = h & 7; frames[i]++; memcpy(&buttons[i], d, 4); return insert_code; }
int32_t scePadVirtualDeviceDeleteDevice(int32_t h) { deleted = h; return 0; }
int32_t mock_bind(uint64_t device, int32_t user) { (void)device; bound_user = user; return bind_code; }
void *mock_dlopen(const char *n, int f) { (void)n; (void)f; return &authid; }
void *mock_dlsym(void *l, const char *n) { (void)l; return strcmp(n, "sceMbusBindDeviceWithUserId") ? NULL : *(void **)&(int32_t (*[1])(uint64_t, int32_t)){mock_bind}; }
static void *log_server(void *x) {
    int s = *(int *)x;
    for (;;) { int fd = accept(s, NULL, NULL); if (fd < 0) return NULL; send(fd, "antes DEVICE_ADDED [DeviceId:0x77][type:1][subType:22][capabilityBattery:0]\n", 76, 0); log_fd[clients % 8] = fd; if (clients < 8) clients++; }
}
void mock_log(void) {
    static int s; int on = 1; pthread_t t;
    struct sockaddr_in at = {.sin_family = AF_INET, .sin_port = htons(3232), .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
    s = socket(AF_INET, SOCK_STREAM, 0); setsockopt(s, SOL_SOCKET, SO_REUSEADDR, &on, sizeof on);
    if (bind(s, (struct sockaddr *)&at, sizeof at) || listen(s, 8)) { perror("3232"); _exit(1); }
    pthread_create(&t, NULL, log_server, &s);
}
#ifdef PROBE
int probe_firmware(char t[16]) { mock_log(); return snprintf(t, 16, "14.23"); }
int probe_address(char t[16]) { return snprintf(t, 16, "127.0.0.1") < 0; }
int probe_users(int32_t l[4], int32_t *f) { l[0] = *f = 0x1a2b; l[1] = 0x3c4d; l[2] = l[3] = -1; return 0; }
void probe_notify(const char *t) { printf("NOTIFICACAO %s\n", t); fflush(stdout); }
#endif
