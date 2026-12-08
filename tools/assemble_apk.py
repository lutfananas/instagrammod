#!/usr/bin/env python3
"""Build the unsigned modded APK from the original InstaZen APK.

Only the listed entries are replaced/added; every other entry is copied byte-for-byte
(same compression method), so resources.arsc, native libs and the other 22 dex files are
untouched. The old v1 signature files are dropped (the APK is re-signed afterwards).

Usage:
  assemble_apk.py --src orig.apk --out unsigned.apk \
      --replace classes3.dex=/path/classes3.dex ... \
      --add classes26.dex=/path/classes.dex ...
"""
import argparse
import sys
import zipfile

DROP_PREFIXES = ("META-INF/ANDROID.", "META-INF/MANIFEST.MF", "META-INF/CERT.")
# Files that must stay uncompressed (Android requires resources.arsc stored on R+;
# media/fonts are kept stored so AssetManager can mmap them).
STORE_EXT = (".arsc", ".so", ".ttf", ".otf", ".dex")


def parse_pairs(items):
    out = {}
    for it in items or []:
        name, _, path = it.partition("=")
        if not name or not path:
            sys.exit(f"bad mapping: {it}")
        out[name] = path
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--replace", action="append")
    ap.add_argument("--add", action="append")
    a = ap.parse_args()
    replace = parse_pairs(a.replace)
    add = parse_pairs(a.add)

    seen = set()
    with zipfile.ZipFile(a.src) as zin, zipfile.ZipFile(a.out, "w", allowZip64=True) as zout:
        names = set(zin.namelist())
        for n in replace:
            if n not in names:
                sys.exit(f"--replace target not in APK: {n}")
        for n in add:
            if n in names:
                sys.exit(f"--add target already in APK (use --replace): {n}")
        for info in zin.infolist():
            n = info.filename
            if n.startswith(DROP_PREFIXES):
                continue
            seen.add(n)
            if n in replace:
                with open(replace[n], "rb") as f:
                    data = f.read()
                zi = zipfile.ZipInfo(n, date_time=info.date_time)
                zi.compress_type = zipfile.ZIP_STORED if n.endswith(STORE_EXT) else info.compress_type
                zi.external_attr = info.external_attr
                zout.writestr(zi, data)
                print(f"replaced {n} ({len(data)} bytes)")
            else:
                zi = zipfile.ZipInfo(n, date_time=info.date_time)
                zi.compress_type = info.compress_type
                zi.external_attr = info.external_attr
                zout.writestr(zi, zin.read(n))
        for n, path in add.items():
            with open(path, "rb") as f:
                data = f.read()
            zi = zipfile.ZipInfo(n, date_time=(2026, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_STORED if n.endswith(STORE_EXT) else zipfile.ZIP_DEFLATED
            zout.writestr(zi, data)
            print(f"added {n} ({len(data)} bytes)")
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()
