# -*- coding: utf-8 -*-
"""Build the .mtmod archive: compile py2.7 sources, ship only pyc, ZIP_STORED."""
import os
import py_compile
import re
import shutil
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, 'build')
DIST = os.path.join(HERE, 'dist')
OUT_NAME = os.environ.get('OUT_NAME', 'pm.series')


def readVersion():
    handle = open(os.path.join(HERE, 'meta.xml'), 'rb')
    try:
        data = handle.read()
    finally:
        handle.close()
    match = re.search(r'<version>\s*([0-9A-Za-z\.\-]+)\s*</version>', data)
    if not match:
        raise SystemExit('meta.xml has no <version>')
    return match.group(1)


def checkModuleVersion(version):
    path = os.path.join(HERE, 'res', 'scripts', 'client', 'gui', 'mods', 'mod_pmSeries.py')
    handle = open(path, 'rb')
    try:
        data = handle.read()
    finally:
        handle.close()
    match = re.search(r"^VERSION\s*=\s*'([^']+)'", data, re.M)
    if not match:
        raise SystemExit('module has no VERSION constant')
    if match.group(1) != version:
        raise SystemExit('version mismatch: meta=%s module=%s' % (version, match.group(1)))


def main():
    version = readVersion()
    checkModuleVersion(version)
    archive = os.path.join(DIST, '%s_%s.mtmod' % (OUT_NAME, version))

    if os.path.isdir(BUILD):
        shutil.rmtree(BUILD)
    shutil.copytree(os.path.join(HERE, 'res'), os.path.join(BUILD, 'res'))
    shutil.copy(os.path.join(HERE, 'meta.xml'), os.path.join(BUILD, 'meta.xml'))

    for root, _, files in os.walk(os.path.join(BUILD, 'res')):
        for name in files:
            if name.endswith('.py'):
                path = os.path.join(root, name)
                rel = os.path.relpath(path, BUILD).replace('\\', '/')
                # dfile: чистая виртуальная ссылка внутри архива вместо
                # абсолютного пути сборки (иначе путь утекает в .pyc и в трейсбеки)
                try:
                    py_compile.compile(path, cfile=path + 'c', dfile=rel)
                except py_compile.PyCompileError:
                    raise SystemExit('compile failed: %s' % path)
                os.remove(path)

    if not os.path.isdir(DIST):
        os.makedirs(DIST)
    if os.path.isfile(archive):
        os.remove(archive)

    entries = []
    for root, _, files in os.walk(BUILD):
        for name in files:
            full = os.path.join(root, name)
            entries.append((full, os.path.relpath(full, BUILD).replace('\\', '/')))
    entries.sort(key=lambda item: item[1])

    out = zipfile.ZipFile(archive, 'w', zipfile.ZIP_STORED)
    try:
        for full, arcname in entries:
            out.write(full, arcname)
    finally:
        out.close()

    print('built %s (%d entries, %d bytes)' % (archive, len(entries),
                                               os.path.getsize(archive)))
    check = zipfile.ZipFile(archive)
    try:
        bad = check.testzip()
        if bad:
            raise SystemExit('corrupt entry: %s' % bad)
        for name in check.namelist():
            print('  %s' % name)
        magic = check.read('res/scripts/client/gui/mods/mod_pmSeries.pyc')[:4]
        if magic != b'\x03\xf3\x0d\x0a':
            raise SystemExit('bad pyc magic: %r' % magic)
        if version not in check.read('res/scripts/client/gui/mods/mod_pmSeries.pyc'):
            raise SystemExit('module pyc does not carry VERSION string %s' % version)
    finally:
        check.close()


if __name__ == '__main__':
    sys.exit(main())
