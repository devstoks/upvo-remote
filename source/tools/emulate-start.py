#!/usr/bin/env python3
"""Roda no emulador (Unicorn) o começo real de um payload, do ponto de entrada até o
runtime do SDK aceitar ou recusar o firmware. NÃO simula o kernel do PS5: prova só se
o ELF passa da verificação de firmware. Uso: emulate-start.py ELF [firmware hex ...]"""
import struct, sys
from unicorn import *
from unicorn.x86_const import *
from elftools.elf.elffile import ELFFile

def run(path, fw):
    mu = Uc(UC_ARCH_X86, UC_MODE_64); base = 0x10000000
    elf = ELFFile(open(path, 'rb')); mu.mem_map(base, 0x2000000)
    for s in elf.iter_segments():
        if s['p_type'] == 'PT_LOAD': mu.mem_write(base + s['p_vaddr'], s.data())
    for s in elf.iter_segments():   # relocações relativas
        if s['p_type'] == 'PT_DYNAMIC':
            for t in s.get_relocation_tables().values():
                for r in t.iter_relocations():
                    if r['r_info_type'] == 8: mu.mem_write(base + r['r_offset'], struct.pack('<Q', base + r['r_addend']))
    A = 0x50000000; mu.mem_map(A, 0x10000); ST = 0x60000000; mu.mem_map(ST, 0x200000)
    mu.mem_write(A, b'\xb8\xff\xff\xff\xff\xc3' + b'\x90'*4 + b'\x0f\x05\xc3')  # dlsym: -1; +0xa: syscall; ret
    mu.mem_write(A+0x100, struct.pack('<ii', 10, 11)); mu.mem_write(A+0x110, struct.pack('<ii', 12, 13))
    mu.mem_write(A+0x200, struct.pack('<6Q', A, A+0x100, A+0x110, 0xffff800011110000, 0xffff800022220000, A+0x300))
    mu.mem_write(A+0x400, struct.pack('<QIIII', 0x40, 0x4942524f, 3, 0, fw))
    calls = []; out = {}
    def sysc(mu, _):
        n = mu.reg_read(UC_X86_REG_RAX); a = mu.reg_read(UC_X86_REG_RDI)
        if n == 0: n = a
        calls.append(n); rv = 0
        if n == 649: mu.mem_write(mu.reg_read(UC_X86_REG_RDX), struct.pack('<Q', A+0x400))
        elif len(calls) > 1: mu.emu_stop()       # já pediu acesso ao kernel: passou
        mu.reg_write(UC_X86_REG_RAX, rv)
        mu.reg_write(UC_X86_REG_EFLAGS, mu.reg_read(UC_X86_REG_EFLAGS) & ~1)
    def wr(mu, acc, addr, size, val, _):
        if addr == A+0x300 and 'pay' not in out: out['pay'] = struct.unpack('<i', struct.pack('<I', val & 0xffffffff))[0]; mu.emu_stop()
    mu.hook_add(UC_HOOK_INSN, sysc, None, 1, 0, UC_X86_INS_SYSCALL)
    mu.hook_add(UC_HOOK_MEM_WRITE, wr, begin=A+0x300, end=A+0x304)
    mu.reg_write(UC_X86_REG_RSP, ST + 0x1ff000 - 8); mu.reg_write(UC_X86_REG_RDI, A+0x200)
    try: mu.emu_start(base + elf['e_entry'], 0, count=50_000_000)
    except UcError as e: out['erro'] = f'{e} rip={mu.reg_read(UC_X86_REG_RIP)-base:#x}'
    return calls, out

fws = [int(x, 16) for x in sys.argv[2:]] or [0x13600000, 0x14220000, 0x14230000, 0x14420000, 0x15000000]
for fw in fws:
    calls, out = run(sys.argv[1], fw)
    ok = 'RECUSADO antes do main(), código %s' % out['pay'] if 'pay' in out else out.get('erro') or 'aceito, segue a inicialização'
    print(f'{fw>>24:x}.{fw>>16&255:02x}: {ok}   (syscalls {calls})')
