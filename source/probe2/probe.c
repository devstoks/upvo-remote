/* SPDX-License-Identifier: GPL-3.0-or-later
 * Sonda do Upvo remote: cria controles virtuais e deixa testá-los de uma página na rede de casa.
 * Também vê se o Uso Remoto do PS5 atende de dentro do próprio console. Registro em
 * /data/upvo-sonda2.txt. Ao sair, remove os controles e devolve as credenciais. */
#include "vpad.h"
#include "page.h"
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <poll.h>
#include <pthread.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>

#define PORT 34182
#define LIFETIME (45 * 60)
#ifndef LOG_FILE
#define LOG_FILE "/data/upvo-sonda2.txt"
#endif
int probe_firmware(char text[16]);
int probe_address(char text[16]);
int probe_users(int32_t login[4], int32_t *foreground);
void probe_notify(const char *text);

static FILE *file;
static char recent[4096];
static volatile sig_atomic_t stopping;
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER, log_lock = PTHREAD_MUTEX_INITIALIZER;
static struct { vpad_state state; time_t touched; int32_t user; } pads[2];
static volatile int visited;

static void say(const char *format, ...) {
    char text[400];
    va_list args;
    va_start(args, format);
    vsnprintf(text, sizeof text, format, args);
    va_end(args);
    pthread_mutex_lock(&log_lock);
    printf("%s\n", text);
    if (file) { fprintf(file, "%s\n", text); fflush(file); }
    size_t used = strlen(recent), more = strlen(text) + 1;
    if (used + more >= sizeof recent) { memmove(recent, recent + 2048, used - 2048 + 1); used -= 2048; }
    memcpy(recent + used, text, more);
    recent[used + more - 1] = '\n';
    recent[used + more] = 0;
    pthread_mutex_unlock(&log_lock);
}

static void neutral(vpad_state *s) { *s = (vpad_state){0, 128, 128, 128, 128, 0, 0}; }

/* Sessenta vezes por segundo, como um controle; solto sozinho se a página sumir. */
static void *feeder(void *unused) {
    (void)unused;
    while (!stopping) {
        pthread_mutex_lock(&lock);
        for (int i = 0; i < 2; i++) {
            if (!vpad_live(i)) continue;
            if (time(NULL) - pads[i].touched > 2) neutral(&pads[i].state);
            int32_t refused = vpad_feed(i, &pads[i].state);
            if (refused) say("controle %d: o PS5 recusou a entrada (%#x)", i + 1, (unsigned)refused);
        }
        pthread_mutex_unlock(&lock);
        usleep(16000);
    }
    return NULL;
}

static void check_remote_play(const char *address) {
    struct sockaddr_in at = {.sin_family = AF_INET};
    struct timeval wait = {2, 0};
    const char ask[] = "SRCH * HTTP/1.1\ndevice-discovery-protocol-version:00030010\n";
    char answer[512];
    inet_pton(AF_INET, address, &at.sin_addr);
    int fd = socket(AF_INET, SOCK_DGRAM, 0);
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &wait, sizeof wait);
    at.sin_port = htons(9302);
    ssize_t n = sendto(fd, ask, sizeof ask, 0, (struct sockaddr *)&at, sizeof at) < 0 ? -1 : recv(fd, answer, sizeof answer - 1, 0);
    int error = n < 0 ? errno : 0;
    if (n > 0) { answer[n] = 0; answer[strcspn(answer, "\r\n")] = 0; }
    say("uso remoto em %s: busca %s", address, n > 0 ? answer : "sem resposta");
    close(fd);
    fd = socket(AF_INET, SOCK_STREAM, 0);
    fcntl(fd, F_SETFL, fcntl(fd, F_GETFL) | O_NONBLOCK);
    at.sin_port = htons(9295);
    int failed = connect(fd, (struct sockaddr *)&at, sizeof at) ? errno : 0;
    if (failed == EINPROGRESS) {
        struct pollfd p = {fd, POLLOUT, 0};
        socklen_t size = sizeof failed;
        if (poll(&p, 1, 2000) != 1) failed = ETIMEDOUT;
        else getsockopt(fd, SOL_SOCKET, SO_ERROR, &failed, &size);
    }
    say("uso remoto em %s: porta 9295 %s (busca errno %d, porta errno %d)", address, failed ? "fechada" : "aberta", error, failed);
    close(fd);
}

static void list_users(void) {
    int32_t login[4], front = -1;
    if (probe_users(login, &front)) { say("perfis: não consegui listar"); return; }
    for (int i = 0; i < 4; i++) if (login[i] != -1 && login[i] != 0) say("perfil logado %d: %#x%s", i + 1, (unsigned)login[i], login[i] == front ? " (na tela)" : "");
}

/* who: 0 o perfil na tela, 1 o outro perfil logado, 2 o PS5 pergunta */
static void create(int slot, int who) {
    static const char *const steps[] = {"ok", "credenciais", "libSceMbus", "scePadInit", "registro do sistema", "controle não apareceu", "mais de um candidato", "ligar ao perfil", "já existe"};
    int32_t login[4], front = -1, user = VPAD_NO_USER;
    vpad_result result;
    list_users();
    if (who < 2 && !probe_users(login, &front)) {
        user = who ? VPAD_NO_USER : front;
        for (int i = 0; who && i < 4; i++) if (login[i] != -1 && login[i] != 0 && login[i] != front) { user = login[i]; break; }
        if (user == VPAD_NO_USER) { say("controle %d: não há %s logado", slot + 1, who ? "outro perfil" : "perfil"); return; }
    }
    pthread_mutex_lock(&lock);
    int failed = vpad_start(&result) || vpad_add(slot, user, &result);
    neutral(&pads[slot].state);
    pads[slot].user = user;
    pthread_mutex_unlock(&lock);
    say("controle %d: %s, etapa \"%s\", resposta %#x, ligar %#x, aparelho %#llx, candidatos %d, perfil %#x", slot + 1, failed ? "FALHOU" : "criado",
        steps[result.step], (unsigned)result.code, (unsigned)result.bind, (unsigned long long)result.device, result.candidates, (unsigned)user);
}

static void reply(int fd, const char *status, const char *type, const char *body, size_t size) {
    char head[256];
    int n = snprintf(head, sizeof head, "HTTP/1.1 %s\r\nContent-Type: %s; charset=utf-8\r\nContent-Length: %zu\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n", status, type, size);
    if (write(fd, head, (size_t)n) < 0) return;
    while (size) { ssize_t sent = write(fd, body, size); if (sent <= 0) return; body += sent; size -= (size_t)sent; }
}

static void serve(int fd) {
    char request[1024], body[5000];
    struct timeval wait = {2, 0};
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &wait, sizeof wait);
    setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &wait, sizeof wait);
    ssize_t n = recv(fd, request, sizeof request - 1, 0);
    if (n <= 0) return;
    request[n] = 0;
    int post = !strncmp(request, "POST /", 6);
    const char *path = request + (post ? 6 : 5);
    if (!post && strncmp(request, "GET /", 5)) return;
    path--;
    /* Um site aberto no mesmo navegador não aperta botões aqui: só a própria página. */
    const char *origin = strstr(request, "\r\nOrigin: http://"), *host = strstr(request, "\r\nHost: ");
    if (strstr(request, "\r\nOrigin: ") && (!origin || !host || strncmp(origin + 17, host + 8, strcspn(host + 8, "\r") + 1))) {
        reply(fd, "403 Forbidden", "text/plain", "nao", 3);
        return;
    }
    visited = 1;
    int slot = 0, value = 0;
    unsigned buttons = 0, lx = 128, ly = 128;
    if (!post) {
        if (!strncmp(path, "/s", 2)) {
            pthread_mutex_lock(&log_lock);
            int size = snprintf(body, sizeof body, "%d%d\n%s", vpad_live(0), vpad_live(1), recent);
            pthread_mutex_unlock(&log_lock);
            reply(fd, "200 OK", "text/plain", body, (size_t)size);
        } else reply(fd, "200 OK", "text/html", page, sizeof page - 1);
        return;
    }
    if (sscanf(path, "/p/%d/%x/%u/%u", &slot, &buttons, &lx, &ly) == 4 && (slot == 0 || slot == 1)) {
        pthread_mutex_lock(&lock);
        neutral(&pads[slot].state);
        pads[slot].state.buttons = buttons & 0x11ffff;
        pads[slot].state.lx = (uint8_t)lx;
        pads[slot].state.ly = (uint8_t)ly;
        pads[slot].touched = time(NULL);
        pthread_mutex_unlock(&lock);
    } else if (sscanf(path, "/add/%d/%d", &slot, &value) == 2 && (slot == 0 || slot == 1)) create(slot, value);
    else if (sscanf(path, "/rm/%d", &slot) == 1 && (slot == 0 || slot == 1)) {
        pthread_mutex_lock(&lock); vpad_remove(slot); pthread_mutex_unlock(&lock);
        say("controle %d: removido", slot + 1);
    } else if (!strncmp(path, "/quit", 5)) stopping = 1;
    reply(fd, "200 OK", "text/plain", "ok", 2);
}

/* Aberta de novo: a que já estava rodando remove seus controles e dá lugar a esta. */
static void replace_running(void) {
    struct sockaddr_in at = {.sin_family = AF_INET, .sin_port = htons(PORT)};
    const char quit[] = "POST /quit HTTP/1.1\r\n\r\n";
    char answer[64];
    at.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    if (!connect(fd, (struct sockaddr *)&at, sizeof at) && write(fd, quit, sizeof quit - 1) > 0) { (void)!read(fd, answer, sizeof answer); sleep(2); }
    close(fd);
}

static void stop(int number) { (void)number; stopping = 1; }

int main(void) {
    char firmware[16] = "", address[16] = "", text[256];
    struct sockaddr_in at = {.sin_family = AF_INET, .sin_port = htons(PORT)};
    int on = 1;
    signal(SIGPIPE, SIG_IGN);
    replace_running();
    file = fopen(LOG_FILE, "w");
    probe_firmware(firmware);
    signal(SIGTERM, stop); signal(SIGINT, stop);
    say("sonda do Upvo remote, firmware %s", firmware);
    int server = socket(AF_INET, SOCK_STREAM, 0);
    setsockopt(server, SOL_SOCKET, SO_REUSEADDR, &on, sizeof on);
    if (probe_address(address) || bind(server, (struct sockaddr *)&at, sizeof at) || listen(server, 16)) {
        say("não consegui abrir a página (errno %d)", errno);
        probe_notify("Sonda: o PS5 precisa estar na rede de casa, e nada mais usando a porta 34182.");
        return 1;
    }
    list_users();
    check_remote_play("127.0.0.1");
    check_remote_play(address);
    snprintf(text, sizeof text, "Sonda do Upvo remote. Abra no celular ou no Mac:\nhttp://%s:%d", address, PORT);
    probe_notify(text);
    pthread_t thread;
    time_t remind = time(NULL) + 15;
    int reminders = 0;
    pthread_create(&thread, NULL, feeder, NULL);
    for (time_t end = time(NULL) + LIFETIME; !stopping && time(NULL) < end;) {
        struct pollfd wait = {server, POLLIN, 0};
        /* O endereço volta à TV a cada 15 s até alguém abrir a página. */
        if (!visited && reminders < 20 && time(NULL) >= remind) { probe_notify(text); remind = time(NULL) + 15; reminders++; }
        if (poll(&wait, 1, 500) != 1) continue;
        int fd = accept(server, NULL, NULL);
        if (fd < 0) continue;
        serve(fd);
        close(fd);
    }
    stopping = 1;
    pthread_join(thread, NULL);
    vpad_stop();
    close(server);
    say("fim: controles removidos");
    probe_notify("Sonda: encerrada, controles removidos.");
    if (file) fclose(file);
    return 0;
}
