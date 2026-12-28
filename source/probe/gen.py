"""Gera imports.h com tudo que o helper importa do console. Uso: gen.py orbit-play.elf"""
import sys
from elftools.elf.elffile import ELFFile
e = ELFFile(open(sys.argv[1], 'rb')); d = [s for s in e.iter_segments() if s['p_type'] == 'PT_DYNAMIC'][0]
libs = [t.needed for t in d.iter_tags() if t.entry.d_tag == 'DT_NEEDED']
weak = [s.name for s in d.iter_symbols() if s['st_shndx'] == 'SHN_UNDEF' and s.name and s['st_info']['bind'] == 'STB_WEAK']
syms = [s.name for s in d.iter_symbols() if s['st_shndx'] == 'SHN_UNDEF' and s.name and s.name not in weak]
print('static const char *const libs[]={%s};' % ','.join('"%s"' % x for x in libs))
print('static const char *const syms[]={%s};' % ','.join('"%s"' % x for x in sorted(syms)))
