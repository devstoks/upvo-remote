/* SPDX-License-Identifier: GPL-3.0-or-later */
/* Spare pieces for a picture sent in datagrams: from k pieces, any k of the k + m that arrive give
 * them back (Reed-Solomon over GF(256), polynomial 0x11d, with a Cauchy matrix). The apps undo it
 * in app/orbit_play/picture.py and RoomPicture.kt, with the same numbers. */
#ifndef UPVO_FEC_H
#define UPVO_FEC_H
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#define FEC_DATA 100            /* most pieces in one block */
#define FEC_SPARE 27
static uint8_t fec_table[256][256]; static int fec_ready;
static uint8_t fec_mul(uint8_t a, uint8_t b) {
    int x = a, r = 0;
    for (; b; b >>= 1) { if (b & 1) r ^= x; x <<= 1; if (x & 256) x ^= 0x11d; }
    return (uint8_t)r;
}
static void fec_start(void) {
    if (fec_ready) return;
    for (int a = 0; a < 256; a++) for (int b = 0; b < 256; b++) fec_table[a][b] = fec_mul((uint8_t)a, (uint8_t)b);
    fec_ready = 1;
}
static uint8_t fec_inverse(uint8_t a) { for (int b = 1; b < 256; b++) if (fec_table[a][b] == 1) return (uint8_t)b; return 0; }
/* Spare i is the sum of every piece j times 1 / ((255 - i) xor j). */
static void fec_spare(const uint8_t *pieces, int k, size_t size, int i, uint8_t *out) {
    memset(out, 0, size);
    for (int j = 0; j < k; j++) {
        const uint8_t *times = fec_table[fec_inverse((uint8_t)((255 - i) ^ j))], *from = pieces + (size_t)j * size;
        for (size_t n = 0; n < size; n++) out[n] ^= times[from[n]];
    }
}
#endif
