/* SPDX-License-Identifier: GPL-3.0-or-later
 *
 * Controles virtuais: cada um aparece no PS5 como um DualSense de verdade.
 *
 * Adaptado de ps5_vpad.c do ps5-wireless-pads (AngelLopezTorres), derivado do PadBridge PS5
 * (X-F1REBALL-X) e do AnyPad-PS5 (sinfiltros), GPL-3.0-or-later. Modificado em dezembro de 2026
 * para o Upvo remote: identificação em uma chamada, perfil escolhido por controle e controle sem
 * perfil, para o PS5 perguntar de quem ele é. Não altera outros processos nem usa endereços
 * fixos de firmware. */
#ifndef UPVO_VPAD_H
#define UPVO_VPAD_H
#include <stdint.h>

#define VPAD_MAX 4
#define VPAD_NO_USER (-1)          /* sem perfil: o PS5 pergunta quem está usando o controle */

enum {
    VPAD_CREATE = 0x1, VPAD_L3 = 0x2, VPAD_R3 = 0x4, VPAD_OPTIONS = 0x8,
    VPAD_UP = 0x10, VPAD_RIGHT = 0x20, VPAD_DOWN = 0x40, VPAD_LEFT = 0x80,
    VPAD_L2 = 0x100, VPAD_R2 = 0x200, VPAD_L1 = 0x400, VPAD_R1 = 0x800,
    VPAD_TRIANGLE = 0x1000, VPAD_CIRCLE = 0x2000, VPAD_CROSS = 0x4000, VPAD_SQUARE = 0x8000,
    VPAD_PS = 0x10000, VPAD_TOUCHPAD = 0x100000
};

typedef struct { uint32_t buttons; uint8_t lx, ly, rx, ry, l2, r2; } vpad_state;

/* O que aconteceu em cada etapa, para o registro. */
typedef struct { int step; int32_t code; int32_t bind; uint64_t device; int candidates; } vpad_result;
enum { VPAD_OK, VPAD_CREDENTIALS, VPAD_MBUS, VPAD_INIT, VPAD_KLOG, VPAD_NOT_FOUND, VPAD_AMBIGUOUS, VPAD_BIND, VPAD_SLOT };

int  vpad_start(vpad_result *result);                       /* 0: pronto */
int  vpad_add(int slot, int32_t user, vpad_result *result); /* 0: criado. Leva até 3 s */
int  vpad_live(int slot);
int  vpad_feed(int slot, const vpad_state *state);          /* 0: aceito */
void vpad_remove(int slot);
void vpad_stop(void);                                       /* remove todos e devolve as credenciais */
#endif
