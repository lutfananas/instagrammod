#!/usr/bin/env bash
# Build InstaZen iOS27 mod (no upload compression + iOS 27 look) from the original
# InstaZen_V9.0_64 APK (Instagram 452.0.0.48.64, package com.instazen.android).
#
# Usage: ./build.sh <InstaZen.apk> <assets_dir> [out.apk]
#   assets_dir must contain (names as downloaded from the InstaZen v9 MediaFire folder):
#     "iOS Semibold iOStuts.ttf"  "iOS Extra Bold iOStuts.ttf"
#     "iOS_26.4_(Unicode_17).ttf" "Affan-Backup-V10 (1).json"
#
# Requires: java 17+, javac, python3, curl, openssl, unzip.
set -euo pipefail

SRC_APK=$(realpath "$1")
ASSETS=$(realpath "$2")
OUT_APK=$(realpath -m "${3:-InstaZen-iOS27.apk}")
REPO=$(cd "$(dirname "$0")" && pwd)
WORK=${WORK:-$REPO/work}
TOOLS=$WORK/tools
mkdir -p "$TOOLS"

fetch() { [ -s "$2" ] || curl -fsSL -o "$2" "$1"; }

echo "== tools"
fetch https://github.com/iBotPeaches/Apktool/releases/download/v2.10.0/apktool_2.10.0.jar "$TOOLS/apktool.jar"
fetch https://github.com/patrickfav/uber-apk-signer/releases/download/v1.3.0/uber-apk-signer-1.3.0.jar "$TOOLS/uber-apk-signer.jar"
fetch https://dl.google.com/dl/android/maven2/com/android/tools/r8/8.5.35/r8-8.5.35.jar "$TOOLS/r8.jar"
fetch https://raw.githubusercontent.com/Sable/android-platforms/master/android-34/android.jar "$TOOLS/android.jar"
# InstaZen is signed with the public AOSP test key; re-signing with the same key keeps the
# signature identical, so the mod installs as an update over InstaZen and keeps your login.
for k in testkey.x509.pem testkey.pk8; do
  [ -s "$TOOLS/$k" ] || curl -fsSL "https://android.googlesource.com/platform/build/+/refs/heads/main/target/product/security/$k?format=TEXT" | base64 -d > "$TOOLS/$k"
done

echo "== verify source signature"
want=$(openssl x509 -in "$TOOLS/testkey.x509.pem" -noout -fingerprint -sha256)
have=$(unzip -p "$SRC_APK" 'META-INF/*.RSA' | openssl pkcs7 -inform DER -print_certs | openssl x509 -noout -fingerprint -sha256)
[ "$want" = "$have" ] || { echo "source APK is not signed with the AOSP testkey: $have"; exit 1; }

echo "== decode"
if [ ! -f "$WORK/dec/apktool.yml" ]; then
  java -Xmx8g -jar "$TOOLS/apktool.jar" d -f -o "$WORK/dec" "$SRC_APK"
fi
rm -rf "$WORK/raw" && java -jar "$TOOLS/apktool.jar" d -r -s -f -o "$WORK/raw" "$SRC_APK" >/dev/null

echo "== patch smali"
DIRTY=$(python3 "$REPO/patches/apply_smali_patches.py" "$WORK/dec" | tee /dev/stderr | awk '/^DIRTY/{print $2}')

echo "== assemble patched dex"
P=$WORK/proj
rm -rf "$P" && mkdir -p "$P/assets"
cp -r "$WORK/raw/AndroidManifest.xml" "$WORK/raw/apktool.yml" "$WORK/raw/original" "$WORK/raw/res" "$WORK/raw/resources.arsc" "$P/"
REPL=()
for d in $DIRTY; do
  cp -r "$WORK/dec/$d" "$P/"
  n=${d#smali_classes}; REPL+=(--replace "classes$n.dex=$P/build/apk/classes$n.dex")
done
# apktool stops at "copy unknown files" (not present in this stripped project) after the dex
# files are written, which is all we need.
java -Xmx6g -jar "$TOOLS/apktool.jar" b -o "$WORK/part.apk" "$P" || true
for d in $DIRTY; do n=${d#smali_classes}; [ -s "$P/build/apk/classes$n.dex" ] || { echo "missing classes$n.dex"; exit 1; }; done

echo "== compile iOS27 module"
rm -rf "$WORK/jcls" "$WORK/jdex" && mkdir -p "$WORK/jcls" "$WORK/jdex"
javac -nowarn --release 8 -cp "$TOOLS/android.jar" -d "$WORK/jcls" $(find "$REPO/src" -name '*.java')
java -cp "$TOOLS/r8.jar" com.android.tools.r8.D8 --release --min-api 28 --lib "$TOOLS/android.jar" \
  --output "$WORK/jdex" $(find "$WORK/jcls" -name '*.class')
last=$(unzip -Z1 "$SRC_APK" | sed -n 's/^classes\([0-9]*\)\.dex$/\1/p' | sort -n | tail -1)
NEWDEX="classes$((last + 1)).dex"

echo "== assemble apk"
SEMI="$ASSETS/iOS Semibold iOStuts.ttf"
XBOLD="$ASSETS/iOS Extra Bold iOStuts.ttf"
EMOJI="$ASSETS/iOS_26.4_(Unicode_17).ttf"
PRESET="$ASSETS/Affan-Backup-V10 (1).json"
for f in "$SEMI" "$XBOLD" "$EMOJI" "$PRESET"; do [ -s "$f" ] || { echo "missing asset: $f"; exit 1; }; done
python3 -c "import json,sys; json.load(open(sys.argv[1]))" "$PRESET"

echo "== patch resources (iOS 27 system palette, push parallax, alert animation)"
R=$WORK/res && rm -rf "$R" && mkdir -p "$R"
A=res/anim
unzip -q -o "$SRC_APK" resources.arsc $A/igds_fragment_slide_left_exit.xml \
  $A/igds_fragment_slide_right_enter.xml $A/dialog_enter.xml $A/dialog_exit.xml -d "$R"
PR="python3 $REPO/tools/patch_resources.py"
$PR arsc-recolor "$R/resources.arsc" "$R/resources.out.arsc"
# iOS navigation push: the covered screen slides 30% (IG: 10%).
$PR xml-value "$R/$A/igds_fragment_slide_left_exit.xml" "$R/left_exit.xml" fraction -0.1 -0.3 1
$PR xml-value "$R/$A/igds_fragment_slide_right_enter.xml" "$R/right_enter.xml" fraction -0.1 -0.3 1
# iOS alert: appear by scaling down from 1.15, disappear with a pure fade.
$PR xml-value "$R/$A/dialog_enter.xml" "$R/dialog_enter.xml" float 0.9 1.15 2
$PR xml-value "$R/$A/dialog_exit.xml" "$R/dialog_exit.xml" float 0.9 1.0 2

python3 "$REPO/tools/assemble_apk.py" --src "$SRC_APK" --out "$WORK/unsigned.apk" \
  "${REPL[@]}" \
  --replace "resources.arsc=$R/resources.out.arsc" \
  --replace "res/anim/igds_fragment_slide_left_exit.xml=$R/left_exit.xml" \
  --replace "res/anim/igds_fragment_slide_right_enter.xml=$R/right_enter.xml" \
  --replace "res/anim/dialog_enter.xml=$R/dialog_enter.xml" \
  --replace "res/anim/dialog_exit.xml=$R/dialog_exit.xml" \
  --replace "res/font/IGUIBetav9_Regular.ttf=$SEMI" \
  --replace "res/font/IGUIBetav9_SemiBold.ttf=$SEMI" \
  --replace "res/font/IGUIBetav9_Bold.ttf=$XBOLD" \
  --replace "res/font/Optimistic_Display_A_Md.ttf=$SEMI" \
  --replace "res/font/Optimistic_Display_A_Bd.ttf=$XBOLD" \
  --replace "assets/Optimistic_VF_App_Lite.ttf=$SEMI" \
  --add "$NEWDEX=$WORK/jdex/classes.dex" \
  --add "assets/ios27/SF-Semibold.ttf=$SEMI" \
  --add "assets/ios27/SF-ExtraBold.ttf=$XBOLD" \
  --add "assets/ios27/iOS-Emoji.ttf=$EMOJI" \
  --add "assets/ios27/preset.json=$PRESET"

echo "== sign (AOSP testkey, v1+v2+v3) + zipalign"
openssl pkcs8 -inform DER -nocrypt -in "$TOOLS/testkey.pk8" -out "$WORK/testkey.key.pem"
openssl pkcs12 -export -in "$TOOLS/testkey.x509.pem" -inkey "$WORK/testkey.key.pem" \
  -name testkey -passout pass:android -out "$WORK/testkey.p12"
rm -rf "$WORK/signed" && mkdir -p "$WORK/signed"
java -jar "$TOOLS/uber-apk-signer.jar" -a "$WORK/unsigned.apk" -o "$WORK/signed" \
  --ks "$WORK/testkey.p12" --ksAlias testkey --ksPass android --ksKeyPass android
mv "$WORK"/signed/*.apk "$OUT_APK"
java -jar "$TOOLS/uber-apk-signer.jar" -a "$OUT_APK" --onlyVerify --verbose | grep -E 'VERIFY|scheme|SHA256' || true
echo "== done: $OUT_APK"
