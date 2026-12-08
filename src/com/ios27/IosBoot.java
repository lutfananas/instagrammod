package com.ios27;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Application;
import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.provider.MediaStore;
import android.util.Log;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.Map;

/**
 * iOS 27 boot module for InstaZen (IG 452).
 *
 * - Replaces the app-wide default typeface with the bundled SF fonts before the first
 *   activity inflates its views.
 * - On the first launch of the main activity, imports the bundled iOS preset backup
 *   through InstaZen's own BackupHelper.applyBackup(Context, String), then offers a restart.
 * - Exports the bundled iOS emoji font to Download/InstaZen-iOS27 so it can be picked in
 *   InstaZen > Emoji (InstaZen's emoji engine has no public non-UI entry point).
 *
 * Everything is wrapped so that a failure only logs and never breaks Instagram startup.
 */
public final class IosBoot implements Application.ActivityLifecycleCallbacks {

    static final String TAG = "iOS27Mod";
    static final String PREFS = "ios27_mod";
    static final String KEY_PRESET = "preset_v1_done";
    static final String KEY_EMOJI = "emoji_export_v1_done";

    static final String ASSET_DIR = "ios27/";
    static final String FONT_REGULAR = ASSET_DIR + "SF-Semibold.ttf";
    static final String FONT_BOLD = ASSET_DIR + "SF-ExtraBold.ttf";
    static final String EMOJI_FONT = ASSET_DIR + "iOS-Emoji.ttf";
    static final String PRESET_JSON = ASSET_DIR + "preset.json";

    private static boolean sInstalled;
    private static boolean sFontsApplied;
    private static boolean sFirstMainHandled;

    private IosBoot() {}

    /** Called from Ig4aAppComponentFactory.instantiateApplication. */
    public static void install(Application app) {
        try {
            if (sInstalled || app == null) return;
            sInstalled = true;
            app.registerActivityLifecycleCallbacks(new IosBoot());
        } catch (Throwable t) {
            Log.w(TAG, "install failed", t);
        }
    }

    // ------------------------------------------------------------------ fonts

    static void applyFonts(Context ctx) {
        if (sFontsApplied) return;
        sFontsApplied = true;
        Typeface regular;
        Typeface bold;
        try {
            regular = Typeface.createFromAsset(ctx.getAssets(), FONT_REGULAR);
            bold = Typeface.createFromAsset(ctx.getAssets(), FONT_BOLD);
        } catch (Throwable t) {
            Log.w(TAG, "font assets missing", t);
            return;
        }
        Typeface italic = Typeface.create(regular, Typeface.ITALIC);
        Typeface boldItalic = Typeface.create(bold, Typeface.BOLD_ITALIC);

        setStaticField("DEFAULT", regular);
        setStaticField("SANS_SERIF", regular);
        setStaticField("DEFAULT_BOLD", bold);

        try {
            Field f = Typeface.class.getDeclaredField("sDefaults");
            f.setAccessible(true);
            Typeface[] defaults = (Typeface[]) f.get(null);
            if (defaults != null && defaults.length >= 4) {
                defaults[0] = regular;
                defaults[1] = bold;
                defaults[2] = italic;
                defaults[3] = boldItalic;
            }
        } catch (Throwable t) {
            Log.w(TAG, "sDefaults not patched", t);
        }

        try {
            Field f = Typeface.class.getDeclaredField("sSystemFontMap");
            f.setAccessible(true);
            @SuppressWarnings("unchecked")
            Map<String, Typeface> old = (Map<String, Typeface>) f.get(null);
            Map<String, Typeface> map = old == null ? new HashMap<>() : new HashMap<>(old);
            for (String k : new String[] {"sans-serif", "sans-serif-light", "sans-serif-thin",
                    "sans-serif-medium", "system-ui", "google-sans", "google-sans-text"}) {
                map.put(k, regular);
            }
            for (String k : new String[] {"sans-serif-black", "sans-serif-bold", "google-sans-medium"}) {
                map.put(k, bold);
            }
            f.set(null, map);
        } catch (Throwable t) {
            Log.w(TAG, "sSystemFontMap not patched", t);
        }

        try {
            Method m = Typeface.class.getDeclaredMethod("setDefault", Typeface.class);
            m.setAccessible(true);
            m.invoke(null, regular);
        } catch (Throwable t) {
            Log.w(TAG, "setDefault not called", t);
        }
    }

    private static void setStaticField(String name, Object value) {
        try {
            Field f = Typeface.class.getDeclaredField(name);
            f.setAccessible(true);
            f.set(null, value);
        } catch (Throwable t) {
            Log.w(TAG, "Typeface." + name + " not patched", t);
        }
    }

    // ------------------------------------------------------------------ preset

    static void maybeApplyPreset(final Activity activity) {
        final Context app = activity.getApplicationContext();
        final SharedPreferences sp = app.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        if (sp.getBoolean(KEY_PRESET, false)) return;
        // Mark first: if the native import crashes we must not loop on every launch.
        sp.edit().putBoolean(KEY_PRESET, true).commit();

        String json = readAsset(app, PRESET_JSON);
        if (json == null) return;
        boolean ok = false;
        try {
            Class<?> c = Class.forName("com.instazen.Backup.BackupHelper");
            Method m = c.getMethod("applyBackup", Context.class, String.class);
            Object r = m.invoke(null, app, json);
            ok = Boolean.TRUE.equals(r);
        } catch (Throwable t) {
            Log.w(TAG, "applyBackup failed", t);
        }
        Log.i(TAG, "preset applied=" + ok);
        if (!ok || activity.isFinishing()) return;
        try {
            new AlertDialog.Builder(activity)
                    .setTitle("iOS 27")
                    .setMessage("Preset tampilan iOS 27 sudah diterapkan. Restart Instagram sekarang agar aktif?")
                    .setPositiveButton("Restart", (d, w) -> restart(activity))
                    .setNegativeButton("Nanti", null)
                    .show();
        } catch (Throwable t) {
            Log.w(TAG, "dialog failed", t);
        }
    }

    static void restart(Activity activity) {
        Context app = activity.getApplicationContext();
        try {
            Class<?> c = Class.forName("com.instazen.Backup.BackupHelper");
            c.getMethod("restartApp", Context.class).invoke(null, app);
            return;
        } catch (Throwable t) {
            Log.w(TAG, "InstaZen restart failed, using fallback", t);
        }
        try {
            Intent i = app.getPackageManager().getLaunchIntentForPackage(app.getPackageName());
            if (i != null) {
                i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK);
                app.startActivity(i);
            }
            activity.finishAffinity();
            android.os.Process.killProcess(android.os.Process.myPid());
        } catch (Throwable t) {
            Log.w(TAG, "restart fallback failed", t);
        }
    }

    // ------------------------------------------------------------------ emoji export

    static void maybeExportEmoji(final Context app) {
        final SharedPreferences sp = app.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        if (sp.getBoolean(KEY_EMOJI, false) || Build.VERSION.SDK_INT < 29) return;
        new Thread(() -> {
            boolean ok = exportToDownloads(app, EMOJI_FONT, "iOS-Emoji.ttf");
            if (ok) sp.edit().putBoolean(KEY_EMOJI, true).apply();
            Log.i(TAG, "emoji exported=" + ok);
        }, "ios27-export").start();
    }

    private static boolean exportToDownloads(Context ctx, String asset, String displayName) {
        ContentResolver cr = ctx.getContentResolver();
        Uri uri = null;
        try (InputStream in = ctx.getAssets().open(asset)) {
            ContentValues v = new ContentValues();
            v.put(MediaStore.MediaColumns.DISPLAY_NAME, displayName);
            v.put(MediaStore.MediaColumns.MIME_TYPE, "font/ttf");
            v.put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/InstaZen-iOS27");
            v.put(MediaStore.MediaColumns.IS_PENDING, 1);
            uri = cr.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v);
            if (uri == null) return false;
            try (OutputStream out = cr.openOutputStream(uri)) {
                if (out == null) throw new java.io.IOException("no output stream");
                byte[] buf = new byte[1 << 16];
                int n;
                while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
            }
            ContentValues done = new ContentValues();
            done.put(MediaStore.MediaColumns.IS_PENDING, 0);
            cr.update(uri, done, null, null);
            return true;
        } catch (Throwable t) {
            Log.w(TAG, "export " + asset + " failed", t);
            if (uri != null) {
                try { cr.delete(uri, null, null); } catch (Throwable ignored) { /* best effort */ }
            }
            return false;
        }
    }

    private static String readAsset(Context ctx, String name) {
        try (InputStream in = ctx.getAssets().open(name)) {
            ByteArrayOutputStream bo = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n;
            while ((n = in.read(buf)) > 0) bo.write(buf, 0, n);
            return new String(bo.toByteArray(), StandardCharsets.UTF_8);
        } catch (Throwable t) {
            Log.w(TAG, "asset " + name + " missing", t);
            return null;
        }
    }

    private static boolean isMainActivity(Activity a) {
        return "com.instagram.mainactivity.InstagramMainActivity".equals(a.getClass().getName());
    }

    // ------------------------------------------------------------------ lifecycle

    @Override
    public void onActivityPreCreated(Activity activity, Bundle savedInstanceState) {
        try { applyFonts(activity.getApplicationContext()); } catch (Throwable t) { Log.w(TAG, "fonts", t); }
    }

    @Override
    public void onActivityCreated(Activity activity, Bundle savedInstanceState) {
        // Fallback for API 28 where onActivityPreCreated does not exist.
        try { applyFonts(activity.getApplicationContext()); } catch (Throwable t) { Log.w(TAG, "fonts", t); }
    }

    @Override
    public void onActivityResumed(final Activity activity) {
        if (sFirstMainHandled || !isMainActivity(activity)) return;
        sFirstMainHandled = true;
        // Let Instagram finish its own startup work first.
        new Handler(Looper.getMainLooper()).postDelayed(() -> {
            try { maybeExportEmoji(activity.getApplicationContext()); } catch (Throwable t) { Log.w(TAG, "emoji", t); }
            try { maybeApplyPreset(activity); } catch (Throwable t) { Log.w(TAG, "preset", t); }
        }, 2500);
    }

    @Override public void onActivityStarted(Activity activity) {}
    @Override public void onActivityPaused(Activity activity) {}
    @Override public void onActivityStopped(Activity activity) {}
    @Override public void onActivitySaveInstanceState(Activity activity, Bundle outState) {}
    @Override public void onActivityDestroyed(Activity activity) {}
}
