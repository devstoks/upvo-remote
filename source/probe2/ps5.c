/* SPDX-License-Identifier: GPL-3.0-or-later */
#include <arpa/inet.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <ps5/kernel.h>
int sceUserServiceInitialize(void *);
int sceUserServiceGetForegroundUser(int32_t *);
int sceUserServiceGetLoginUserIdList(int32_t[4]);
int sceKernelSendNotificationRequest(int, void *, size_t, int);
int sceNetCtlInit(void);
int sceNetCtlGetInfo(int, void *);
int probe_firmware(char text[16]) {
    unsigned fw = kernel_get_fw_version();
    return snprintf(text, 16, "%x.%02x", fw >> 24, fw >> 16 & 255);
}
int probe_address(char text[16]) {
    union { char address[16]; uint64_t alignment; unsigned char storage[512]; } info = {0};
    struct in_addr ip;
    sceNetCtlInit();
    if (sceNetCtlGetInfo(14, &info) || !memchr(info.address, 0, 16) || inet_pton(AF_INET, info.address, &ip) != 1) return -1;
    memcpy(text, info.address, 16);
    return 0;
}
int probe_users(int32_t login[4], int32_t *foreground) {
    static int started;
    if (!started) { sceUserServiceInitialize(NULL); started = 1; }
    login[0] = login[1] = login[2] = login[3] = -1;
    if (sceUserServiceGetForegroundUser(foreground)) *foreground = -1;
    return sceUserServiceGetLoginUserIdList(login);
}
void probe_notify(const char *text) {
    struct { char padding[45]; char message[3075]; } request = {0};
    snprintf(request.message, sizeof request.message, "%s", text);
    sceKernelSendNotificationRequest(0, &request, sizeof request, 0);
}
