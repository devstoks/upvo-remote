/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "../vpad.h"
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
extern uint64_t authid; extern uint8_t caps[16];
extern int refuse_credentials, extra_line, silent, bind_code, insert_code, deleted, bound_user, frames[8];
extern uint32_t buttons[8];
void mock_log(void);
#define CHECK(c) do { if (!(c)) { printf("FALHOU linha %d: %s\n", __LINE__, #c); exit(1); } } while (0)
int main(void) {
    vpad_result r; vpad_state s = {VPAD_CROSS, 128, 128, 128, 128, 0, 200};
    mock_log(); usleep(50000);
    CHECK(vpad_add(0, 5, &r) && r.step == VPAD_SLOT);
    refuse_credentials = 1; CHECK(vpad_start(&r) && r.step == VPAD_CREDENTIALS && authid == 0x1111 && caps[0] == 7);
    refuse_credentials = 0; CHECK(!vpad_start(&r) && authid != 0x1111);
    /* A resposta de erro do PS5 não impede; linhas antigas e o controle com bateria não confundem. */
    CHECK(!vpad_add(0, 5, &r) && (uint32_t)r.code == 0x803B0006 && r.device == 0x50001 && r.candidates == 1 && bound_user == 5);
    bound_user = 0; CHECK(!vpad_add(1, VPAD_NO_USER, &r) && r.device == 0x50002 && bound_user == 0);
    CHECK(vpad_add(1, 5, &r) && r.step == VPAD_SLOT);
    CHECK(!vpad_feed(0, &s) && buttons[1] == (VPAD_CROSS | VPAD_R2) && frames[2] == 0);
    vpad_remove(1); CHECK(deleted == 0x50002 && !vpad_live(1) && vpad_live(0) && vpad_feed(1, &s));
    /* Dois aparelhos ao mesmo tempo, ou nenhum: nada é ligado nem removido. */
    deleted = 0; extra_line = 1; CHECK(vpad_add(1, 5, &r) && r.step == VPAD_AMBIGUOUS && !deleted && !bound_user); extra_line = 0;
    silent = 1; CHECK(vpad_add(1, 5, &r) && r.step == VPAD_NOT_FOUND && !deleted); silent = 0;
    /* Perfil recusado: o controle criado é desfeito. */
    bind_code = -5; CHECK(vpad_add(1, 5, &r) && r.step == VPAD_BIND && r.bind == -5 && deleted == (int)r.device && !vpad_live(1)); bind_code = 0;
    insert_code = -1; CHECK(vpad_feed(0, &s) && !vpad_live(0)); insert_code = 0;
    vpad_stop(); CHECK(authid == 0x1111 && caps[0] == 7 && caps[1] == 0);
    puts("vpad: tudo ok"); return 0;
}
