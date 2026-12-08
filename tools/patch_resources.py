#!/usr/bin/env python3
"""In-place value patches for compiled Android resources (size never changes).

  patch_resources.py arsc-recolor <resources.arsc> <out>
      Walks every ResTable_type chunk (simple, complex/style and compact entries) and
      recolors Instagram's brand blue / indigo palette to the iOS27 orange accent.

  patch_resources.py xml-fraction <in.xml> <out.xml> <old> <new>
      Replaces one TYPE_FRACTION attribute value (e.g. -0.1 -> -0.3, "%p" kept) in a
      compiled XML file. Fails unless exactly one value matches.
"""
import colorsys
import struct
import sys

ACCENT = 0xFF7A30                      # orange from the reference design
EXACT = {0x0095F6: ACCENT}            # IG primary blue (badge_color / emphasized action)
HUE_MIN, HUE_MAX = 195.0, 250.0       # blue..indigo range that gets shifted
SAT_MIN = 0.45
TARGET_HUE = colorsys.rgb_to_hls(0xFF / 255, 0x7A / 255, 0x30 / 255)[0]

COLOR_TYPES = (0x1C, 0x1D, 0x1E, 0x1F)  # ARGB8, RGB8, ARGB4, RGB4
TYPE_FRACTION = 0x06


def recolor(argb):
    a, rgb = argb >> 24, argb & 0xFFFFFF
    if a < 0x18:  # near-invisible tints/shadows (e.g. igds_prism_black_alpha_45)
        return argb
    if rgb in EXACT:
        return (a << 24) | EXACT[rgb]
    r, g, b = (rgb >> 16) / 255, ((rgb >> 8) & 0xFF) / 255, (rgb & 0xFF) / 255
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    if not (HUE_MIN <= h * 360 <= HUE_MAX and s >= SAT_MIN and 0.12 <= l <= 0.92):
        return argb
    r, g, b = colorsys.hls_to_rgb(TARGET_HUE, l, s)
    return (a << 24) | (round(r * 255) << 16) | (round(g * 255) << 8) | round(b * 255)


class Stats:
    seen = 0
    changed = 0


def patch_value(buf, off, st):
    """Res_value at off: u16 size, u8 res0, u8 type, u32 data."""
    vtype = buf[off + 3]
    if vtype in COLOR_TYPES:
        st.seen += 1
        old = struct.unpack_from("<I", buf, off + 4)[0]
        new = recolor(old)
        if new != old:
            struct.pack_into("<I", buf, off + 4, new)
            st.changed += 1


def walk_type_chunk(buf, start, st):
    hsize, csize = struct.unpack_from("<HI", buf, start + 2)
    flags = buf[start + 9]
    count, entries_start = struct.unpack_from("<II", buf, start + 12)
    offs_at = start + hsize
    offsets = []
    if flags & 0x01:  # sparse: (u16 idx, u16 offset/4)
        for i in range(count):
            _, o = struct.unpack_from("<HH", buf, offs_at + 4 * i)
            offsets.append(o * 4)
    elif flags & 0x02:  # offset16
        for i in range(count):
            o = struct.unpack_from("<H", buf, offs_at + 2 * i)[0]
            if o != 0xFFFF:
                offsets.append(o * 4)
    else:
        for i in range(count):
            o = struct.unpack_from("<I", buf, offs_at + 4 * i)[0]
            if o != 0xFFFFFFFF:
                offsets.append(o)
    for o in offsets:
        e = start + entries_start + o
        esize, eflags = struct.unpack_from("<HH", buf, e)
        if eflags & 0x0008:  # compact: type in high byte of flags, data follows
            vtype = eflags >> 8
            if vtype in COLOR_TYPES:
                st.seen += 1
                old = struct.unpack_from("<I", buf, e + 4)[0]
                new = recolor(old)
                if new != old:
                    struct.pack_into("<I", buf, e + 4, new)
                    st.changed += 1
        elif eflags & 0x0001:  # complex (style/attr/array)
            n = struct.unpack_from("<I", buf, e + 12)[0]
            m = e + esize
            for i in range(n):
                patch_value(buf, m + 12 * i + 4, st)
        else:
            patch_value(buf, e + esize, st)


def walk(buf, start, end, st):
    p = start
    while p < end:
        ctype, hsize, csize = struct.unpack_from("<HHI", buf, p)
        if csize < 8 or p + csize > end:
            raise ValueError(f"bad chunk at {p:#x}")
        if ctype in (0x0002, 0x0200):  # table / package: descend into children
            walk(buf, p + hsize, p + csize, st)
        elif ctype == 0x0201:
            walk_type_chunk(buf, p, st)
        p += csize


def arsc_recolor(src, dst):
    buf = bytearray(open(src, "rb").read())
    st = Stats()
    walk(buf, 0, len(buf), st)
    open(dst, "wb").write(buf)
    print(f"arsc: {st.seen} color values, {st.changed} recolored")
    if st.changed == 0:
        sys.exit("no colors changed - unexpected resources.arsc layout")


def enc_fraction(v, parent=True):
    mant = round(v * (1 << 23))
    return ((mant & 0xFFFFFF) << 8) | (3 << 4) | (1 if parent else 0)


def xml_fraction(src, dst, old, new):
    buf = bytearray(open(src, "rb").read())
    want = struct.pack("<HBBI", 8, 0, TYPE_FRACTION, enc_fraction(old))
    n = buf.count(want)
    if n != 1:
        sys.exit(f"{src}: expected one fraction {old}, found {n}")
    i = buf.find(want)
    struct.pack_into("<I", buf, i + 4, enc_fraction(new))
    open(dst, "wb").write(buf)
    print(f"{src}: fraction {old} -> {new}")


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "arsc-recolor":
        arsc_recolor(sys.argv[2], sys.argv[3])
    elif len(sys.argv) == 6 and sys.argv[1] == "xml-fraction":
        xml_fraction(sys.argv[2], sys.argv[3], float(sys.argv[4]), float(sys.argv[5]))
    else:
        sys.exit(__doc__)
