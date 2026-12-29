#!/usr/bin/env python3.14
"""Build Upvo remote for Windows, macOS or Linux from the matching official Orbit Play build.

Orbit Play's releases carry the parts that take a machine of each kind to build: the
stream engine (chiaki-py), SDL, Python, Qt and the Orbit Link node. This keeps those
files as they are and replaces what is ours, on any computer:

  * the app's Python code inside the executables (the interface, orbit_play/*)
  * its images, fonts and translations, and the PS5 helper it sends
  * the name, icon and identifiers
  * Qt WebEngine and Qt Quick, which only the old interface used, are taken out

    python3.14 tools/repack.py windows  ORBIT_PLAY_FOLDER   HELPER.elf OUT
    python3.14 tools/repack.py macos    "Orbit Play.app"    HELPER.elf OUT --bootloader RUNW
    python3.14 tools/repack.py linux    APPDIR              HELPER.elf OUT

Needs Python 3.14, as in the bundles, with pyinstaller 6.22.3, macholib, Pillow and pefile. A Mac app has to be signed afterwards (rcodesign or codesign).
"""
import argparse
import hashlib
import importlib.util
import io
import json
import marshal
import os
from pathlib import Path
import plistlib
import re
import shutil
import struct
import zipfile
import zlib

from PyInstaller.archive.readers import CArchiveReader

ROOT = Path(__file__).resolve().parent.parent
REPOSITORY = ROOT.parent
# The Qt the player and the window use, with what those libraries load themselves.
QT_MODULES = {'QtCore', 'QtGui', 'QtWidgets', 'QtDBus', 'QtNetwork', 'QtOpenGL'}
QT_LIBRARIES = QT_MODULES | {'QtSvg', 'QtXcbQpa', 'QtWaylandClient', 'QtWlShellIntegration', 'QtEglFSDeviceIntegration', 'QtConcurrent'}
PLUGINS_OUT = {'position', 'printsupport', 'generic'}
MODULES_OUT = ('orbit_play', 'http.server', 'socketserver')
COOKIE = struct.Struct('!8sIIII64s')
ENTRY = struct.Struct('!IIIIBc')


def compiled(folder, package):
    for path in sorted((folder / package).glob('*.py')):
        name = package if path.stem == '__init__' else f'{package}.{path.stem}'
        source = path.read_bytes()
        yield name, path.stem == '__init__', compile(source, f'{package}/{path.name}', 'exec', dont_inherit=True, optimize=1)


WHEELS = {}         # PyAV for the system being built: its Python code goes with ours, its libraries beside it


def wheel(system):
    """The matching PyAV wheel, from the folder in PYAV (pip download av --platform ...)."""
    kind = {'windows': 'win_amd64', 'macos': 'macosx_*_arm64', 'linux': 'manylinux*x86_64'}[system]
    found = sorted(Path(os.environ['PYAV']).glob(f'av-*-{kind}.whl'))
    if len(found) != 1:
        raise SystemExit(f'PYAV must hold one av wheel for {system}')
    WHEELS['av'] = zipfile.ZipFile(found[0])


def wheel_code():
    for name in sorted(WHEELS['av'].namelist()):
        if name.startswith('av/') and name.endswith('.py') and '/datasets' not in name:
            parts = name[:-3].split('/')
            package = parts[-1] == '__init__'
            yield '.'.join(parts[:-1] if package else parts), package, compile(WHEELS['av'].read(name), name, 'exec', dont_inherit=True, optimize=1)


def wheel_files(folder, notices, dots=False):
    """The wheel's compiled modules and FFmpeg libraries. dots: a Mac app can't hold folders that begin with one."""
    for name in WHEELS['av'].namelist():
        if name.endswith('/') or name.endswith(('.py', '.pyi', '.pyx', '.pxd', '.h', '.c', '.typed')):
            continue
        if '.dist-info/' in name:
            if 'licen' in name.lower() or 'AUTHORS' in name:
                target = notices / 'pyav' / Path(name).name
            else:
                continue
        else:
            target = folder / (name.replace('/.dylibs/', '/__dot__dylibs/') if dots else name)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(WHEELS['av'].read(name))
        target.chmod(0o755 if re.search(r'\.(so|dylib|pyd|dll)', name) else 0o644)
    if dots:
        (folder / 'av/.dylibs').symlink_to('__dot__dylibs')


def new_pyz(old):
    """The bundle's module archive with this folder's app in place of the one it has."""
    toc, body = [], bytearray()
    start = 4 + 4 + 4
    with open(old._filename, 'rb') as source:
        for name, (kind, position, length) in old.toc.items():
            if name in MODULES_OUT or name.startswith('orbit_play.'):
                continue
            source.seek(old._start_offset + position)
            toc.append((name, (kind, start + len(body), length)))
            body += source.read(length)
    for name, package, code in [*compiled(ROOT, 'orbit_play'), *wheel_code()]:
        data = zlib.compress(marshal.dumps(code), 6)
        toc.append((name, (1 if package else 0, start + len(body), len(data))))
        body += data
    return b'PYZ\0' + importlib.util.MAGIC_NUMBER + struct.pack('!i', start + len(body)) + bytes(body) + marshal.dumps(toc)


def new_archive(executable):
    """The archive PyInstaller's launcher reads: the start scripts as they were, and the new modules."""
    reader = CArchiveReader(str(executable))
    if reader.toc['PYZ.pyz'][-1] != 'z':
        raise SystemExit('Unexpected executable: ' + str(executable))
    raw = executable.read_bytes()
    pyz = new_pyz(reader.open_embedded_archive('PYZ.pyz'))
    magic, _, toc_offset, toc_length, python, library = COOKIE.unpack(raw[reader._end_offset - COOKIE.size:reader._end_offset])
    archive = raw[reader._start_offset:reader._end_offset]
    old_toc, body, toc, at = archive[toc_offset:toc_offset + toc_length], bytearray(), bytearray(), 0
    while at < len(old_toc):
        size, offset, length, full, packed, kind = ENTRY.unpack_from(old_toc, at)
        name = old_toc[at + ENTRY.size:at + size]
        data = archive[offset:offset + length]
        if kind == b'z':
            data, length, full, packed = pyz, len(pyz), len(pyz), 0
        toc += ENTRY.pack(size, len(body), length, full, packed, kind) + name
        body += data
        at += size
    total = len(body) + len(toc) + COOKIE.size
    return bytes(body) + bytes(toc) + COOKIE.pack(magic, total, len(body), len(toc), python, library), reader._start_offset


def qt_name(path):
    """QtWidgets for Qt6Widgets.dll, libQt6Widgets.so.6, QtWidgets.framework, QtWidgets.pyd and the like."""
    found = re.match(r'(?:lib)?Qt6?([A-Z]\w*)', path.name)
    return 'Qt' + found[1] if found else None


def remove(path):
    shutil.rmtree(path) if path.is_dir() and not path.is_symlink() else path.unlink()


def without_web(folder):
    """Take out the Qt that only the old interface used."""
    qt = folder / 'PyQt6'
    for path in list(qt.iterdir()):
        if path.is_file() and qt_name(path) and qt_name(path) not in QT_MODULES:
            remove(path)
    base = qt / 'Qt6'
    for name in ('qml', 'resources', 'libexec', 'translations'):
        if (base / name).exists() or (base / name).is_symlink():
            remove(base / name)
    for place in [folder] + [base / name for name in ('bin', 'lib') if (base / name).is_dir()]:
        for path in list(place.iterdir()):
            if qt_name(path) and qt_name(path) not in QT_LIBRARIES:
                remove(path)
    if (base / 'plugins').is_dir():
        for name in PLUGINS_OUT:
            if (base / 'plugins' / name).exists():
                remove(base / 'plugins' / name)
        for path in list((base / 'plugins').rglob('*')):
            if path.is_file() and re.search(r'qpdf|virtualkeyboard|webview', path.name):
                path.unlink()
    for path in list(folder.glob('pyqt6_webengine*')):
        remove(path)


def new_files(folder, helper, version):
    """Our images, fonts, translations and helper, in the folder the app reads them from."""
    if (folder / 'web').exists():
        remove(folder / 'web')
    for name in ('assets', 'i18n'):
        if (folder / name).exists():
            remove(folder / name)
    shutil.copytree(ROOT / 'assets', folder / 'assets')
    shutil.copytree(REPOSITORY / 'i18n', folder / 'i18n')
    (folder / 'VERSION').write_text(version + '\n')
    resources = folder / 'resources'
    if f'"version":"{version}"'.encode() not in helper.read_bytes():
        raise SystemExit(f'{helper} does not say it is version {version}: build it again')
    shutil.copy2(helper, resources / 'orbit-play.elf')
    digest = hashlib.sha256(helper.read_bytes()).hexdigest()
    (resources / 'helper.json').write_text(json.dumps({'sha256': digest, 'version': version, 'hardware_verified': False}, indent=2) + '\n')
    icon = resources / 'orbit-play.png'
    if icon.exists():
        shutil.copy2(ROOT / 'assets/brand/icon.png', icon)
    notices = folder / 'notices'
    for name in ('LICENSE', 'THIRD_PARTY_NOTICES.md'):
        shutil.copy2(ROOT / name, notices / name)
    shutil.copy2(REPOSITORY.parent.parent / 'CREDITS.md', notices / 'CREDITS.md')


def with_icon(launcher):
    """A Windows launcher with our icon in place of the one it has, size by size, so nothing in it moves."""
    import pefile
    from PIL import Image
    source = Image.open(ROOT / 'assets/brand/icon.png').convert('RGBA')
    source = source.crop(source.getbbox())
    data, image = bytearray(launcher), pefile.PE(data=launcher)
    kinds = {entry.id: entry.directory.entries for entry in image.DIRECTORY_ENTRY_RESOURCE.entries}
    places = {entry.id: entry.directory.entries[0].data.struct for entry in kinds[3]}
    group = image.get_offset_from_rva(kinds[14][0].directory.entries[0].data.struct.OffsetToData)
    for index in range(struct.unpack_from('<H', data, group + 4)[0]):
        at = group + 6 + 14 * index
        size, number = data[at] or 256, struct.unpack_from('<H', data, at + 12)[0]
        place, picture = places[number], source.resize((size, size), Image.LANCZOS)
        room = place.Size
        for colours in (None, 256, 128, 64, 32, 16):
            out = io.BytesIO()
            (picture if colours is None else picture.quantize(colours, Image.Quantize.FASTOCTREE)).save(out, 'PNG', optimize=True)
            if len(out.getvalue()) <= room:
                break
        else:
            raise SystemExit(f'The {size}-pixel icon does not fit')
        start = image.get_offset_from_rva(place.OffsetToData)
        data[start:start + room] = out.getvalue().ljust(room, b'\0')
        struct.pack_into('<I', data, place.get_file_offset() + 4, len(out.getvalue()))
        struct.pack_into('<I', data, at + 8, len(out.getvalue()))
    return bytes(data)


def with_identity(program, version, name, description, original, copyright):
    """A Windows program that says what it is: without this, Windows' own questions (the Firewall's,
    SmartScreen's, Properties) show it with no name, maker or version. A new section carries the
    list of resources, old ones included, so nothing already in the program moves."""
    import pefile
    image = pefile.PE(data=program)
    assert image.get_overlay_data_start_offset() is None, 'the program must end with its last section'

    def block(key, value=b'', text=None, children=b'', words=0):
        body = key.encode('utf-16-le') + b'\0\0'
        body += b'\0' * (-(6 + len(body)) % 4)
        if text is not None:
            value, words = text.encode('utf-16-le') + b'\0\0', len(text) + 1
        body += value
        if children:
            body += b'\0' * (-(6 + len(body)) % 4) + children
        return struct.pack('<3H', 6 + len(body), words, 0 if value and text is None else 1) + body

    def together(blocks):
        out = b''
        for part in blocks:
            out += b'\0' * (-len(out) % 4) + part
        return out
    numbers = [int(n) for n in version.split('-')[0].split('.')] + [0]
    high, low = numbers[0] << 16 | numbers[1], numbers[2] << 16 | numbers[3]
    fixed = struct.pack('<13I', 0xFEEF04BD, 0x10000, high, low, high, low, 0x3F, 0, 0x40004, 1, 0, 0, 0)
    strings = together(block(key, text=value) for key, value in (
        ('CompanyName', 'devstoks'), ('FileDescription', description), ('FileVersion', version), ('InternalName', name),
        ('LegalCopyright', copyright), ('OriginalFilename', original), ('ProductName', 'Upvo remote'), ('ProductVersion', version)))
    info = block('VS_VERSION_INFO', fixed, words=len(fixed), children=together((
        block('StringFileInfo', children=block('040904b0', children=strings)),
        block('VarFileInfo', children=block('Translation', struct.pack('<2H', 0x409, 1200), words=4)))))

    kinds = {}
    for kind in getattr(getattr(image, 'DIRECTORY_ENTRY_RESOURCE', None), 'entries', []):
        for item in kind.directory.entries:
            for language in item.directory.entries:
                place = language.data.struct
                kinds.setdefault(kind.id, {}).setdefault(item.id, {})[language.id] = (place.OffsetToData, place.Size, place.CodePage)
    assert None not in kinds and all(None not in items for items in kinds.values()) and 16 not in kinds, 'unexpected resources'
    kinds[16] = {1: {0x409: None}}
    # The three levels of tables, then where each resource is, then the new one.
    tables = 16 + 8 * len(kinds) + sum(16 + 8 * len(items) + sum(16 + 8 * len(languages) for languages in items.values()) for items in kinds.values())
    leaves = sum(len(languages) for items in kinds.values() for languages in items.values())
    header, alignment, room = image.OPTIONAL_HEADER, image.OPTIONAL_HEADER.SectionAlignment, image.OPTIONAL_HEADER.FileAlignment
    last = max(image.sections, key=lambda section: section.VirtualAddress)
    start = -(-(last.VirtualAddress + max(last.Misc_VirtualSize, last.SizeOfRawData)) // alignment) * alignment
    head = lambda count: struct.pack('<IIHHHH', 0, 0, 0, 0, 0, count)
    root, second, third, data = head(len(kinds)), b'', b'', b''
    at_second = 16 + 8 * len(kinds)
    at_third = at_second + sum(16 + 8 * len(items) for items in kinds.values())
    for kind in sorted(kinds):
        root += struct.pack('<II', kind, 0x80000000 | at_second + len(second))
        second += head(len(kinds[kind]))
        for item in sorted(kinds[kind]):
            second += struct.pack('<II', item, 0x80000000 | at_third + len(third))
            third += head(len(kinds[kind][item]))
            for language, place in sorted(kinds[kind][item].items()):
                third += struct.pack('<II', language, tables + len(data))
                data += struct.pack('<4I', *(place or (start + tables + 16 * leaves, len(info), 0)), 0)
    content = root + second + third + data + info
    raw = -(-len(content) // room) * room
    end = image.sections[-1].get_file_offset() + 40
    assert end + 40 <= header.SizeOfHeaders and not any(program[end:end + 40]), 'no place for one more section'
    out = bytearray(program)
    out += b'\0' * (-len(out) % room)
    struct.pack_into('<8s6I2HI', out, end, b'.rsrc2', len(content), start, raw, len(out), 0, 0, 0, 0, 0x40000040)
    out += content.ljust(raw, b'\0')
    struct.pack_into('<H', out, image.FILE_HEADER.get_file_offset() + 2, len(image.sections) + 1)
    struct.pack_into('<I', out, header.get_file_offset() + 56, -(-(start + len(content)) // alignment) * alignment)
    where = next(d for d in header.DATA_DIRECTORY if d.name == 'IMAGE_DIRECTORY_ENTRY_RESOURCE')
    struct.pack_into('<II', out, where.get_file_offset(), start, len(content))
    checked = pefile.PE(data=bytes(out))
    struct.pack_into('<I', out, header.get_file_offset() + 64, checked.generate_checksum())
    return bytes(out)


def icns():
    kinds = {16: b'icp4', 32: b'icp5', 64: b'icp6', 128: b'ic07', 256: b'ic08', 512: b'ic09', 1024: b'ic10'}
    from PIL import Image
    body = b''
    source = Image.open(ROOT / 'assets/brand/icon.png').convert('RGBA')  # with the margin Mac icons have
    for size, kind in kinds.items():
        out = io.BytesIO()
        source.resize((size, size), Image.LANCZOS).save(out, 'PNG')
        body += kind + struct.pack('>I', len(out.getvalue()) + 8) + out.getvalue()
    return b'icns' + struct.pack('>I', len(body) + 8) + body


def windows(source, helper, out, version):
    folder = out / 'Upvo remote'
    shutil.copytree(source, folder)
    executable = folder / 'OrbitPlay.exe'
    archive, start = new_archive(executable)
    launcher = with_identity(with_icon(executable.read_bytes()[:start]), version, 'UPVORemote', 'Upvo remote', 'UPVORemote.exe',
                             'Upvo remote, based on Orbit Play. GPL-3.0-or-later')
    (folder / 'UPVORemote.exe').write_bytes(launcher + archive)
    executable.unlink()
    inner = folder / '_internal'
    without_web(inner)
    # Ours, from link/ with tools/build-node-windows.sh: the bundled one is older.
    node = Path(os.environ['UPVO_WINDOWS_NODE']).read_bytes()
    (inner / 'link/orbit-link-node.exe').write_bytes(with_identity(node, version, 'orbit-link-node', 'Upvo remote (Orbit Link)', 'orbit-link-node.exe',
                                                                  'Orbit Link, changed for Upvo remote. GPL-3.0-or-later'))
    new_files(inner, helper, version)
    wheel_files(inner, inner / 'notices')
    (folder / 'READ ME.txt').write_text((ROOT / 'packaging/INSTALL-windows.txt').read_text(encoding='utf-8').format(version=version), encoding='utf-8')
    return folder


def linux(source, helper, out, version):
    folder = out / 'Upvo remote'
    shutil.copytree(source, folder, symlinks=True)
    executable = folder / 'OrbitPlay'
    archive, start = new_archive(executable)
    raw = executable.read_bytes()
    # The launcher keeps its archive in an ELF section when it was added with objcopy; here it is appended.
    (folder / 'UPVORemote').write_bytes(raw[:start] + archive)
    (folder / 'UPVORemote').chmod(0o755)
    executable.unlink()
    without_web(folder / '_internal')
    new_files(folder / '_internal', helper, version)
    wheel_files(folder / '_internal', folder / '_internal/notices')
    return folder


def thin(data, cpu=0x100000c):
    """The arm64 part of PyInstaller's universal launcher."""
    if data[:4] != b'\xca\xfe\xba\xbe':
        return data
    for index in range(struct.unpack_from('>I', data, 4)[0]):
        kind, _, offset, size, _ = struct.unpack_from('>IIIII', data, 8 + 20 * index)
        if kind == cpu:
            return data[offset:offset + size]
    raise SystemExit('The launcher has no arm64 part')


def unsigned(data):
    """A thin Mach-O without its signature, ending where its symbol names end."""
    data = bytearray(data)
    count, size = struct.unpack_from('<II', data, 16)
    at, kept, end = 32, bytearray(), None
    for _ in range(count):
        command, length = struct.unpack_from('<II', data, at)
        if command == 0x1d:  # LC_CODE_SIGNATURE
            end = struct.unpack_from('<I', data, at + 8)[0]
        else:
            kept += data[at:at + length]
        at += length
    if end is None:
        return bytes(data)
    struct.pack_into('<II', data, 16, count - 1, len(kept))
    data[32:32 + size] = kept + bytes(size - len(kept))
    return bytes(data[:end])


def macos(source, helper, out, version, bootloader):
    from PyInstaller.utils.osx import fix_exe_for_code_signing
    app = out / 'Upvo remote.app'
    shutil.copytree(source, app, symlinks=True, ignore=lambda folder, names: [name for name in names
                    if ':' in name or (name == '_CodeSignature' and Path(folder).name == 'Contents')])
    contents = app / 'Contents'
    archive, _ = new_archive(contents / 'MacOS/OrbitPlay')
    player = contents / 'Helpers/Upvo remote Player.app/Contents'
    (contents / 'Helpers/Orbit Play Player.app').rename(player.parent)
    (contents / 'Frameworks').unlink()
    (contents / 'Frameworks').symlink_to('Helpers/Upvo remote Player.app/Contents/Frameworks')
    launcher = unsigned(thin(Path(bootloader).read_bytes()))
    for old, new in ((contents / 'MacOS/OrbitPlay', contents / 'MacOS/UPVORemote'),
                     (player / 'MacOS/OrbitPlayPlayer', player / 'MacOS/UPVORemotePlayer')):
        old.unlink()
        # The archive becomes part of the symbol names, as PyInstaller does, so that a signature can follow it.
        padding = bytes(-len(launcher) % 16)
        new.write_bytes(launcher + padding + archive)
        new.chmod(0o755)
        fix_exe_for_code_signing(str(new))
    for place, name, suffix in ((contents, 'UPVORemote', ''), (player, 'UPVORemotePlayer', '.player')):
        info = plistlib.loads((place / 'Info.plist').read_bytes())
        title = 'Upvo remote' + (' Player' if suffix else '')
        info.update(CFBundleName=title, CFBundleDisplayName=title, CFBundleExecutable=name, CFBundleIconFile='UPVORemote.icns',
                    CFBundleIdentifier='io.github.devstoks.upvoremote' + suffix,
                    CFBundleShortVersionString=version.split('-')[0], CFBundleVersion=version.split('-')[0])
        (place / 'Info.plist').write_bytes(plistlib.dumps(info))
        (place / 'Resources/OrbitPlay.icns').unlink()
        (place / 'Resources/UPVORemote.icns').write_bytes(icns())
    # Files are in Resources with links to them in Frameworks, or the other way round for code.
    resources, frameworks = player / 'Resources', player / 'Frameworks'
    without_web(frameworks)
    for name in ('PyQt6',):
        without_web(resources) if (resources / name).is_dir() and not (resources / name).is_symlink() else None
    for name in ('web', 'assets', 'i18n'):
        for place in (frameworks, resources):
            if (place / name).is_symlink() or (place / name).exists():
                remove(place / name)
    new_files(resources, helper, version)
    wheel_files(frameworks, resources / 'notices', dots=True)
    (frameworks / 'assets').symlink_to('../Resources/assets')
    if not (frameworks / 'i18n').exists():
        (frameworks / 'i18n').symlink_to('../Resources/i18n')
    # Links whose file was taken out, and folders left empty.
    for _ in range(4):
        for path in sorted(player.rglob('*'), reverse=True):
            if (path.is_symlink() and not path.exists()) or (path.is_dir() and not path.is_symlink() and not any(path.iterdir())):
                path.rmdir() if path.is_dir() and not path.is_symlink() else path.unlink()
    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('system', choices=('windows', 'macos', 'linux'))
    parser.add_argument('source', type=Path)
    parser.add_argument('helper', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--bootloader', help="macOS: PyInstaller 6.22.3's PyInstaller/bootloader/Darwin-64bit/runw")
    args = parser.parse_args()
    version = (REPOSITORY / 'VERSION').read_text().strip()
    args.out.mkdir(parents=True, exist_ok=True)
    wheel(args.system)
    build = {'windows': windows, 'linux': linux}.get(args.system)
    made = build(args.source, args.helper, args.out, version) if build else macos(args.source, args.helper, args.out, version, args.bootloader)
    print(made)


if __name__ == '__main__':
    main()
