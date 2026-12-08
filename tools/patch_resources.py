#!/usr/bin/env python3
"""In-place value patches for compiled Android resources (size never changes).

  patch_resources.py arsc-recolor <resources.arsc> <out>
      Walks every ResTable_type chunk (simple, complex/style and compact entries) and
      maps Instagram's palette to the iOS 27 system palette (blue, red, green, grays).

  patch_resources.py xml-value <in.xml> <out.xml> fraction|float <old> <new> <count>
      Replaces TYPE_FRACTION ("%p") or TYPE_FLOAT attribute values in a compiled XML
      file. Fails unless exactly <count> values match.
"""
import colorsys
import struct
import sys

# iOS 27 system palette (UIKit dynamic colors, light-mode values).
IOS_BLUE = 0x007AFF
IOS_RED = 0xFF3B30
IOS_GREEN = 0x34C759
# systemGray..systemGray6 (light + dark) plus black/white, used to snap IG's
# blue-tinted "prism" neutrals to Apple's neutral ramp.
IOS_GRAYS = [0x000000, 0x1C1C1E, 0x2C2C2E, 0x3A3A3C, 0x48484A, 0x636366, 0x8E8E93,
             0xAEAEB2, 0xC7C7CC, 0xD1D1D6, 0xE5E5EA, 0xF2F2F7, 0xFFFFFF]
EXACT = {
    0x0095F6: IOS_BLUE,   # IG primary blue: badge_color / Follow / emphasized action
    0x0C1014: 0x000000,   # IG prism dark surface -> iOS pure black
    0xFF3040: IOS_RED,    # IG like / error red
    0xED4956: IOS_RED,
    0x1CD14F: IOS_GREEN,
    0x1CD164: IOS_GREEN,
}
COLOR_TYPES = (0x1C, 0x1D, 0x1E, 0x1F)  # ARGB8, RGB8, ARGB4, RGB4
TYPE_FLOAT = 0x04
TYPE_FRACTION = 0x06


def _hls(rgb):
    return colorsys.rgb_to_hls((rgb >> 16) / 255, ((rgb >> 8) & 0xFF) / 255, (rgb & 0xFF) / 255)


def _pack(r, g, b):
    return (round(r * 255) << 16) | (round(g * 255) << 8) | round(b * 255)


IOS_BLUE_HUE = _hls(IOS_BLUE)[0]
GRAY_L = [(_hls(c)[1], c) for c in IOS_GRAYS]


def recolor(argb):
    a, rgb = argb >> 24, argb & 0xFFFFFF
    if a < 0x18:  # near-invisible tints/shadows (e.g. igds_prism_black_alpha_45)
        return argb
    if rgb in EXACT:
        return (a << 24) | EXACT[rgb]
    r8, g8, b8 = rgb >> 16, (rgb >> 8) & 0xFF, rgb & 0xFF
    h, l, s = _hls(rgb)
    hue = h * 360
    chroma = max(r8, g8, b8) - min(r8, g8, b8)
    if chroma <= 24 and rgb not in (0x000000, 0xFFFFFF):
        new = min(GRAY_L, key=lambda t: abs(t[0] - l))[1]
    elif 195.0 <= hue <= 250.0 and s >= 0.45 and 0.12 <= l <= 0.92:
        new = _pack(*colorsys.hls_to_rgb(IOS_BLUE_HUE, l, s))
    elif (hue >= 345.0 or hue <= 8.0) and s >= 0.6 and 0.40 <= l <= 0.65:
        new = IOS_RED
    elif 125.0 <= hue <= 160.0 and s >= 0.5 and 0.35 <= l <= 0.60:
        new = IOS_GREEN
    else:
        return argb
    return (a << 24) | new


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


def xml_value(src, dst, kind, old, new, expect):
    """Replace every Res_value of `kind` (fraction|float) equal to old with new."""
    if kind == "fraction":
        vt, eo, en = TYPE_FRACTION, enc_fraction(old), enc_fraction(new)
    elif kind == "float":
        vt = TYPE_FLOAT
        eo = struct.unpack("<I", struct.pack("<f", old))[0]
        en = struct.unpack("<I", struct.pack("<f", new))[0]
    else:
        sys.exit(f"unknown kind {kind}")
    buf = bytearray(open(src, "rb").read())
    want = struct.pack("<HBBI", 8, 0, vt, eo)
    n = buf.count(want)
    if n != expect:
        sys.exit(f"{src}: expected {expect} x {kind} {old}, found {n}")
    buf = buf.replace(want, struct.pack("<HBBI", 8, 0, vt, en))
    open(dst, "wb").write(buf)
    print(f"{src}: {n} x {kind} {old} -> {new}")


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "arsc-recolor":
        arsc_recolor(sys.argv[2], sys.argv[3])
    elif len(sys.argv) == 8 and sys.argv[1] == "xml-value":
        xml_value(sys.argv[2], sys.argv[3], sys.argv[4], float(sys.argv[5]), float(sys.argv[6]),
                  int(sys.argv[7]))
    else:
        sys.exit(__doc__)
