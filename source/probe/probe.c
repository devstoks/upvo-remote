/* SPDX-License-Identifier: GPL-3.0-or-later
 * Sonda do Orbit Play: só lê. Diz o firmware, se cada biblioteca e função que o
 * helper importa existe neste console, e se a porta 34179 está livre.
 * Resultado em /data/orbit-probe.txt e numa notificação. */
#include <arpa/inet.h>
#include <dlfcn.h>
#include <errno.h>
#include <netinet/in.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>
#include <ps5/kernel.h>
#include "imports.h"
#define N(a) (sizeof(a)/sizeof *(a))
int sceKernelSendNotificationRequest(int, void *, size_t, int);
static void notify(const char *text) {
    struct { char padding[45]; char message[3075]; } req = {0};
    snprintf(req.message, sizeof req.message, "%s", text);
    sceKernelSendNotificationRequest(0, &req, sizeof req, 0);
}
static FILE *out;
#define LOG(...) do { printf(__VA_ARGS__); if (out) { fprintf(out, __VA_ARGS__); fflush(out); } } while (0)
int main(void) {
    void *handle[N(libs)]; int badlibs = 0, missing = 0; char text[256];
    unsigned fw = kernel_get_fw_version();
    snprintf(text, sizeof text, "Sonda Orbit: firmware %x.%02x, testando...", fw >> 24, fw >> 16 & 255);
    notify(text);
    out = fopen("/data/orbit-probe.txt", "w");
    LOG("sonda orbit 1\nfirmware %08x\n", fw);
    for (size_t i = 0; i < N(libs); i++) {
        LOG("lib %s ", libs[i]);
        handle[i] = dlopen(libs[i], RTLD_NOW | RTLD_LOCAL);
        LOG("%s\n", handle[i] ? "ok" : "FALHOU");
        badlibs += !handle[i];
    }
    const char *extra[] = {"sceUserServiceGetIsRemotePlayAllowed", "sceUserServiceSetIsRemotePlayAllowed"};
    for (size_t i = 0; i < N(syms) + N(extra); i++) {
        const char *name = i < N(syms) ? syms[i] : extra[i - N(syms)];
        void *at = dlsym(RTLD_DEFAULT, name);
        for (size_t j = 0; !at && j < N(libs); j++) if (handle[j]) at = dlsym(handle[j], name);
        if (!at) { LOG("FALTA %s\n", name); missing++; }
    }
    struct sockaddr_in a = {.sin_family = AF_INET, .sin_port = htons(34179)};
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    int rc = fd < 0 ? -1 : bind(fd, (struct sockaddr *)&a, sizeof a), port_error = rc ? errno : 0;
    if (fd >= 0) close(fd);
    LOG("porta 34179: %s (errno %d)\nfim: %d bibliotecas e %d funcoes ausentes\n", rc ? "indisponivel" : "livre", port_error, badlibs, missing);
    if (out) fclose(out);
    snprintf(text, sizeof text, "Sonda Orbit: fim. %d bibliotecas e %d funcoes ausentes. Porta 34179 %s. Detalhes: /data/orbit-probe.txt", badlibs, missing, rc ? "indisponivel" : "livre");
    notify(text);
    return 0;
}
