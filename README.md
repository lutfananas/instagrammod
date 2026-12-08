# InstaZen iOS 27 Mod

Patch untuk **InstaZen V9.0 (Instagram 452.0.0.48.64, `com.instazen.android`, arm64)**,
target ColorOS 17 / Android 17:

1. **Tanpa kompresi upload** (feed, story, reels, foto & video).
2. **Tampilan iOS**: font SF di seluruh app, preset config iOS (backup Affan V10) otomatis
   ter-import, emoji iOS 26.4 siap dipakai.

APK hasil build ditandatangani dengan **AOSP testkey yang sama persis** dengan InstaZen asli
(SHA-256 `a40da80a…bf5dc`), jadi bisa langsung di-install **sebagai update** di atas InstaZen
tanpa uninstall dan login tetap tersimpan.

## Apa yang diubah

| Area | Lokasi (smali) | Sebelum | Sesudah |
|---|---|---|---|
| Kualitas JPEG | `X/0HFx.A01(I)` | 70 untuk foto ≥1080 px (95→70 untuk yang lebih kecil) | 100 |
| Kualitas WebP/HEIC (path render) | `X/05Vy.A0Z()` / `A07()` | override mati, nilai 85 / dari server | override aktif, 100 |
| Lebar maks foto | `X/0HFx.A03` | dari MobileConfig (biasanya 1080) | minimal 1440 (maks yang disimpan IG) |
| Bitrate video transcoder utama | `X/0gNZ.A00` | dari server (target × 0.85) | min(max(target, lebar×tinggi×10), 50 Mbps) ≈ 20,7 Mbps di 1080×1920 |
| Encoder video/avc lain (kamera/story) | `X/0J9I.A13` | dari server | minimal 16 Mbps |
| Sudut foto/video membulat | `MediaFrameLayout` ctor + `A01()` | 6dp, hanya di layar besar (flag `X/01pA.A00`) | 16dp di semua perangkat (layar yang dikecualikan IG tetap lewat `A02()`) |
| Hook startup | `Ig4aAppComponentFactory.instantiateApplication` | — | daftar `com.ios27.IosBoot` |

`Application.onCreate` IG sudah dikonversi ke native oleh InstaZen, jadi hook dipasang di
`AppComponentFactory` (masih smali biasa).

Patch resource (`tools/patch_resources.py`, ukuran file tidak berubah, resources.arsc tidak di-rebuild):
- **Aksen oranye** (`#FF7A30`, dari desain referensi): `#0095F6` → `#FF7A30` persis; warna lain di rentang
  biru–indigo (hue 195–250°, saturasi ≥ 45%) digeser hue-nya ke oranye dengan terang/saturasi tetap.
  Termasuk tombol Follow/primary (`emphasized_action_color` → `badge_color`), link, badge verified
  (`igds_color_list_badge`), palet `igds_prism_blue_*`/`igds_prism_indigo_*`. 123 dari 779 nilai warna.
- **Transisi push ala iOS**: layar belakang bergeser -30% (sebelumnya -10%) saat buka/kembali halaman.

Modul `src/com/ios27/IosBoot.java` (dex baru `classes26.dex`):
- Mengganti `Typeface.DEFAULT/SANS_SERIF/DEFAULT_BOLD`, `sDefaults`, `sSystemFontMap`
  dengan SF Semibold / SF Extra Bold sebelum activity pertama dibuat.
- Font bawaan IG (`IGUIBetav9_*`, `Optimistic_*`) diganti file SF di dalam APK.
- Saat `InstagramMainActivity` pertama kali tampil: memanggil
  `com.instazen.Backup.BackupHelper.applyBackup(Context, String)` dengan preset JSON
  (sekali saja), lalu menawarkan restart.
- Menyalin `iOS-Emoji.ttf` ke **Download/InstaZen-iOS27/**.

Semua langkah dibungkus try/catch; kalau gagal hanya log `iOS27Mod`, IG tetap jalan.

## Setelah install (sekali saja)

1. Buka app → muncul dialog **"Preset tampilan iOS 27 sudah diterapkan"** → **Restart**.
2. Emoji iOS: Pengaturan InstaZen → **Emoji** → pilih file dari
   `Download/InstaZen-iOS27/iOS-Emoji.ttf`. (Mesin emoji InstaZen terkunci di kode native,
   jadi pemilihan file harus lewat UI-nya.)
3. Efek Liquid Glass iOS: aktifkan di Pengaturan InstaZen → **iOS Liquid Glass**
   (pengaturannya tersimpan di kode native InstaZen, tidak bisa di-set dari luar).

## Build ulang

```bash
./build.sh InstaZen_V9.0_64.apk path/ke/folder-bahan out.apk
```

`folder-bahan` berisi file dari folder MediaFire InstaZen v9 dengan nama aslinya:
`iOS Semibold iOStuts.ttf`, `iOS Extra Bold iOStuts.ttf`, `iOS_26.4_(Unicode_17).ttf`,
`Affan-Backup-V10 (1).json`. Butuh Java 17+, python3, curl, openssl, unzip.

Script hanya merakit ulang dex yang dipatch; semua entry lain disalin byte-per-byte dari
APK asli (resources.arsc tidak di-rebuild). Patch smali berupa pencocokan teks persis —
kalau versi InstaZen berbeda, script berhenti, tidak menebak.

## Batasan

- Server Instagram tetap meng-encode ulang semua media setelah upload; patch ini memastikan
  file yang **dikirim** berkualitas maksimal (bukan JPEG 70 / bitrate rendah), sehingga hasil
  akhirnya setajam yang dimungkinkan server.
- Resolusi video tetap mengikuti keputusan transcoder IG (biasanya 1080p); yang dinaikkan
  bitrate-nya.
- Hanya font Semibold & Extra Bold yang tersedia, jadi teks biasa memakai Semibold.
  Tambahkan SF regular kalau ingin lebih mirip iOS.
- Tata letak (posisi tombol, grid profil, kartu statistik seperti desain referensi) tetap milik IG:
  layar feed/profil dibangun di kode IG dan sebagian dikirim server, jadi tidak bisa disusun ulang.
  Tombol IGDS digambar di kode, jadi bentuknya tidak bisa diubah jadi pill lewat resource.
- Ini bukan port UI iOS: tata letak tetap milik IG Android; nuansa iOS datang dari font,
  emoji, preset config, dan fitur Liquid Glass InstaZen.
