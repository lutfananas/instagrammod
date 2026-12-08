#!/usr/bin/env python3
"""Apply the iOS27 / no-compression smali patches to an apktool-decoded InstaZen 452.0.0.48.64.

Every patch is an exact text replacement that must match exactly once; if the
target APK is a different build the script stops instead of guessing.

Usage: apply_smali_patches.py <decoded_dir>
Prints the smali_classesN directories that were touched (one per line, prefixed "DIRTY ").
"""
import pathlib
import sys

PATCHES = [
    # ------------------------------------------------------------------ PHOTO
    # 1) Dev-option "image upload quality override enabled" -> always true.
    #    All image render paths (X/0SoI, X/0D0b, X/0Tc4) prefer A07() when this is on.
    dict(
        file="smali_classes3/X/05Vy.smali",
        old=""".method public final A0Z()Z
    .locals 3

    iget-object v2, p0, LX/05Vy;->A1B:LX/0FiN;

    sget-object v1, LX/05Vy;->A6d:[LX/0Jgt;

    const/16 v0, 0xf5

    aget-object v0, v1, v0

    invoke-interface {v2, p0, v0}, LX/0FiN;->DzR(Ljava/lang/Object;LX/0Jgt;)Ljava/lang/Object;

    move-result-object v0

    check-cast v0, Ljava/lang/Boolean;

    invoke-virtual {v0}, Ljava/lang/Boolean;->booleanValue()Z

    move-result v0

    return v0
.end method""",
        new=""".method public final A0Z()Z
    .locals 3

    # ios27mod: force upload-quality override on
    const/4 v0, 0x1

    return v0
.end method""",
    ),
    # 2) Dev-option "image upload quality" (default 85) -> 100.
    dict(
        file="smali_classes3/X/05Vy.smali",
        old=""".method public final A07()I
    .locals 3

    iget-object v2, p0, LX/05Vy;->A2b:LX/0FiN;

    sget-object v1, LX/05Vy;->A6d:[LX/0Jgt;

    const/16 v0, 0xf8

    aget-object v0, v1, v0

    invoke-interface {v2, p0, v0}, LX/0FiN;->DzR(Ljava/lang/Object;LX/0Jgt;)Ljava/lang/Object;

    move-result-object v0

    check-cast v0, Ljava/lang/Number;

    invoke-virtual {v0}, Ljava/lang/Number;->intValue()I

    move-result v0

    return v0
.end method""",
        new=""".method public final A07()I
    .locals 3

    # ios27mod: upload quality 100
    const/16 v0, 0x64

    return v0
.end method""",
    ),
    # 3) JPEG quality curve: >=1080px -> 70, smaller -> 95..70. Replace the whole
    #    method with "return 100". (A00() adds +5 on fast networks and clamps to
    #    100, so it becomes 100 too.)
    dict(
        file="smali_classes7/X/0HFx.smali",
        method=".method public static final declared-synchronized A01(I)I",
        new=""".method public static final A01(I)I
    .locals 1

    # ios27mod: always JPEG quality 100
    const/16 v0, 0x64

    return v0
.end method""",
    ),
    # 4) Max upload width comes from MobileConfig (usually 1080). Floor it at 1440,
    #    the largest width Instagram stores/serves.
    dict(
        file="smali_classes7/X/0HFx.smali",
        old="""    :goto_0
    long-to-int v0, v1

    monitor-exit v3

    return v0
""",
        new="""    :goto_0
    long-to-int v0, v1

    # ios27mod: max upload width >= 1440
    const/16 v1, 0x5a0

    invoke-static {v0, v1}, Ljava/lang/Math;->max(II)I

    move-result v0

    monitor-exit v3

    return v0
""",
    ),
    # ------------------------------------------------------------------ VIDEO
    # 5) Main transcoder encoder format (feed/reels/story uploads): bitrate floor
    #    = width*height*10 (~20.7 Mbps at 1080x1920), capped at 50 Mbps.
    dict(
        file="smali_classes20/X/0gNZ.smali",
        old="""    iget v1, p0, LX/0gNZ;->A07:I

    if-lez v1, :cond_0

    const-string v0, "bitrate"
""",
        new="""    iget v1, p0, LX/0gNZ;->A07:I

    if-lez v1, :cond_0

    # ios27mod: bitrate = min(max(requested, w*h*10), 50 Mbps)
    iget v0, p0, LX/0gNZ;->A09:I

    iget v3, p0, LX/0gNZ;->A04:I

    mul-int/2addr v0, v3

    mul-int/lit8 v0, v0, 0xa

    const v3, 0x2faf080

    invoke-static {v0, v3}, Ljava/lang/Math;->min(II)I

    move-result v0

    invoke-static {v1, v0}, Ljava/lang/Math;->max(II)I

    move-result v1

    const-string v0, "bitrate"
""",
    ),
    # 6) Secondary video/avc encoders (camera/story render paths): bitrate floor 16 Mbps.
    dict(
        file="smali_classes20/X/0J9I.smali",
        old=""".method public static A13(Landroid/media/MediaFormat;II)V
    .locals 2

    const-string v1, "color-format"
""",
        new=""".method public static A13(Landroid/media/MediaFormat;II)V
    .locals 2

    # ios27mod: video bitrate floor 16 Mbps
    const v0, 0xf42400

    invoke-static {p1, v0}, Ljava/lang/Math;->max(II)I

    move-result p1

    const-string v1, "color-format"
""",
    ),
    # ------------------------------------------------------------------ LAYOUT
    # 8) Rounded media (feed posts, carousels, previews). IG already has a rounded-clip
    #    path in MediaFrameLayout but only enables it (6dp) on large screens via
    #    X/01pA.A00. Enable it everywhere with a 16dp radius; surfaces that IG excludes
    #    still call MediaFrameLayout.A02() which turns the clip off.
    dict(
        file="smali_classes2/com/instagram/ui/widget/framelayout/MediaFrameLayout.smali",
        old="""    sget-boolean v0, LX/01pA;->A00:Z

    if-eqz v0, :cond_0

    const/high16 v0, 0x40c00000    # 6.0f
""",
        new="""    # ios27mod: rounded media on every device, 16dp
    const/high16 v0, 0x41800000    # 16.0f
""",
    ),
    dict(
        file="smali_classes2/com/instagram/ui/widget/framelayout/MediaFrameLayout.smali",
        old="""    invoke-static {}, LX/01pA;->A04()Z

    move-result v0

    if-eqz v0, :cond_0

    const/4 v1, 0x1

    iput-boolean v1, p0, Lcom/instagram/ui/widget/framelayout/MediaFrameLayout;->A04:Z
""",
        new="""    # ios27mod: keep the rounded clip on (was: large-screen only)
    const/4 v0, 0x1

    if-eqz v0, :cond_0

    const/4 v1, 0x1

    iput-boolean v1, p0, Lcom/instagram/ui/widget/framelayout/MediaFrameLayout;->A04:Z
""",
    ),
    # ------------------------------------------------------------------ BOOT HOOK
    # 7) Application.onCreate is native (InstaZen dex2c), so hook the
    #    AppComponentFactory right after the Application object is created.
    dict(
        file="smali_classes3/com/instagram/process/instagram/Ig4aAppComponentFactory.smali",
        old="""    invoke-super {p0, p1, p2}, Landroid/app/AppComponentFactory;->instantiateApplication(Ljava/lang/ClassLoader;Ljava/lang/String;)Landroid/app/Application;

    move-result-object v0

    invoke-static {v0}, LX/00P9;->A0B(Ljava/lang/Object;)V

    return-object v0
""",
        new="""    invoke-super {p0, p1, p2}, Landroid/app/AppComponentFactory;->instantiateApplication(Ljava/lang/ClassLoader;Ljava/lang/String;)Landroid/app/Application;

    move-result-object v0

    invoke-static {v0}, LX/00P9;->A0B(Ljava/lang/Object;)V

    # ios27mod: register iOS 27 boot callbacks
    invoke-static {v0}, Lcom/ios27/IosBoot;->install(Landroid/app/Application;)V

    return-object v0
""",
    ),
]


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    root = pathlib.Path(sys.argv[1])
    dirty = set()
    for i, p in enumerate(PATCHES, 1):
        path = root / p["file"]
        text = path.read_text(encoding="utf-8")
        if "method" in p:
            hdr = p["method"]
            if text.count(hdr + "\n") != 1:
                if p["new"] in text:
                    print(f"[{i}] already applied: {p['file']}")
                    dirty.add(p["file"].split("/")[0])
                    continue
                print(f"[{i}] FAILED: method header not unique in {p['file']}", file=sys.stderr)
                return 1
            a = text.index(hdr + "\n")
            b = text.index(".end method", a) + len(".end method")
            p = dict(p, old=text[a:b])
        if p["new"] in text:
            print(f"[{i}] already applied: {p['file']}")
            dirty.add(p["file"].split("/")[0])
            continue
        n = text.count(p["old"])
        if n != 1:
            print(f"[{i}] FAILED: expected 1 match in {p['file']}, found {n}", file=sys.stderr)
            return 1
        path.write_text(text.replace(p["old"], p["new"]), encoding="utf-8")
        print(f"[{i}] patched: {p['file']}")
        dirty.add(p["file"].split("/")[0])
    for d in sorted(dirty):
        print("DIRTY", d)
    return 0


if __name__ == "__main__":
    sys.exit(main())
