/*
 * SPDX-License-Identifier: Apache-2.0
 * Copyright (C) 2026 Hsin-Hsien Lee
 */
package @JAVA_PACKAGE@;

import android.app.Activity;
import android.content.Intent;
import android.content.res.TypedArray;
import android.graphics.Color;
import android.graphics.Typeface;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.TextView;

import com.chaquo.python.Python;

/**
 * Screen of the app. Starts AppService (your Python code), then:
 *  - ui_port > 0: shows http://127.0.0.1:<ui_port>/ in a WebView; until your server answers, a plain "Starting"
 *    text covers it (no browser error page) and it keeps trying;
 *  - ui_port = 0: shows a status text (headless workload; the screen is just a placeholder): running, or stopped
 *    and why (on_exit = "stop").
 * If another app already listens on ui_port, the program waits (PyRunner) and the screen says so instead of
 * showing that app's page.
 * When Kahlali locks the app, this activity is what stays on screen.
 */
public class MainActivity extends Activity {
    private final Handler ui = new Handler(Looper.getMainLooper());
    private static final long RETRY_MS = 500, SLOW_MS = 30_000, STATUS_MS = 1000;
    private static final String LOGCAT = "adb logcat -s python.stdout python.stderr CelPort";
    private WebView web;
    private TextView status;                    // ui_port = 0: the status text
    private TextView cover;                     // lies over the WebView while the page cannot be shown
    private boolean coverState;                 // the cover says stopped / port in use (not "Starting...")
    private boolean failed;                     // the current load failed: what the WebView holds is an error page
    private final Runnable retry = this::load, slow = this::sayStillWaiting, refresh = this::refreshStatus;

    private static boolean sLaunchNoted;        // only the first screen of this process says how the process came up
    private boolean restored;                   // recreated from saved state: getIntent() is an old intent

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        if (b == null) noteLaunch(getIntent()); else restored = true;
        startForegroundService(new Intent(this, AppService.class));
        FrameLayout root = new FrameLayout(this);
        root.setFitsSystemWindows(true);            // targetSdk 35+ is edge-to-edge
        if (BuildConfig.UI_PORT > 0) {
            web = new WebView(this);
            web.getSettings().setJavaScriptEnabled(true);
            web.getSettings().setDomStorageEnabled(true);
            web.setWebViewClient(new WebViewClient() {
                @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                    if (!r.isForMainFrame()) return;
                    failed = true;              // server not up yet, or gone
                    Log.i("CelPort", "page not available yet: " + e.getDescription());
                    showCover();
                    ui.removeCallbacks(retry);
                    ui.postDelayed(retry, RETRY_MS);
                }
                // Whichever comes first; both are also called for an error page, hence the flag.
                @Override public void onPageCommitVisible(WebView v, String url) { hideCover(); }
                @Override public void onPageFinished(WebView v, String url) { hideCover(); }
            });
            root.addView(web);
            cover = newCover();
            root.addView(cover);
            showCover();
            load();
        } else {
            status = new TextView(this);
            int p = (int) (16 * getResources().getDisplayMetrics().density);
            status.setPadding(p, p, p, p);
            status.setTypeface(Typeface.MONOSPACE);
            refreshStatus();
            root.addView(status);
        }
        setContentView(root);
    }

    /** Recreated after a kill and opened by a new intent: Android delivers that intent here, before onResume. */
    @Override protected void onNewIntent(Intent i) {
        super.onNewIntent(i);
        if (restored) noteLaunch(i);
    }

    @Override protected void onResume() {
        super.onResume();
        restored = false;
        sLaunchNoted = true;                    // later intents only bring a running app to the front
        refreshStatus();
    }

    @Override protected void onPause() {
        ui.removeCallbacks(refresh);
        super.onPause();
    }

    /** While the screen is visible: say whether the program runs (ui_port = 0), or cover a page that is not live. */
    private void refreshStatus() {
        ui.removeCallbacks(refresh);
        String state = notRunningText();
        if (status != null) {
            status.setText(state != null ? state : getString(R.string.app_name) + "\n\n" + BuildConfig.ENTRY_MODULE
                    + ":" + BuildConfig.ENTRY_FUNC + " is running.\n" + LOGCAT);
        } else if (web != null && state != null) {
            failed = true;                      // stopped: what the WebView still shows is not live any more
            showCover();
        } else if (web != null && coverState) {
            load();                             // started again (the screen was opened anew)
        }
        if (!isFinishing()) ui.postDelayed(refresh, STATUS_MS);
    }

    /**
     * Kahlali puts cel.restart_reason (String: relaunch / start) and cel.restart_count (int) in the intent when it
     * starts the managed app. Hand them to Python (cel_port.restart_info()). Nothing to do on plain Android:
     * the extras are not there.
     */
    private static void noteLaunch(Intent i) {
        if (sLaunchNoted || i == null) return;
        sLaunchNoted = true;
        if ((i.getFlags() & Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY) != 0) return;   // recents replays an old intent
        try {
            String reason = i.getStringExtra("cel.restart_reason");
            if (reason == null) return;
            Python.getInstance().getModule("@RUNTIME_MODULE@")
                    .callAttr("_set_restart_info", reason, i.getIntExtra("cel.restart_count", -1));
        } catch (RuntimeException e) {          // odd extras from some other app must not stop the app from starting
            Log.w("CelPort", "cannot read launch extras", e);
        }
    }

    private void load() {
        if (web == null) return;
        ui.removeCallbacks(retry);
        if (!PyRunner.portChecked()) {          // not started yet, or another app holds ui_port: not our page
            failed = true;
            showCover();
            ui.removeCallbacks(retry);
            ui.postDelayed(retry, RETRY_MS);
            return;
        }
        failed = false;
        web.loadUrl(url());
    }

    /** The program is not just starting: it stopped (on_exit = "stop") or waits for ui_port. Else null. */
    private String notRunningText() {
        String app = getString(R.string.app_name), why = PyRunner.ended();
        if (why != null) {
            return app + "\n\n" + BuildConfig.ENTRY_MODULE + ":" + BuildConfig.ENTRY_FUNC + " has stopped (" + why
                    + ").\non_exit = \"stop\": it stays stopped; Kahlali does not bring it back.\n" + LOGCAT;
        }
        if (PyRunner.portBusy()) {
            return app + "\n\nPort " + BuildConfig.UI_PORT + " is already used by another app on this device, so this "
                    + "app has not started. It starts by itself once the port is free.\n\nGive each app its own "
                    + "[android].ui_port (and the same port in your code), rebuild and install again.\n" + LOGCAT;
        }
        return null;
    }

    private static String url() { return "http://127.0.0.1:" + BuildConfig.UI_PORT + "/"; }

    private TextView newCover() {
        TextView t = new TextView(this);
        int p = (int) (24 * getResources().getDisplayMetrics().density);
        t.setPadding(p, p, p, p);
        t.setGravity(Gravity.CENTER);
        t.setTextSize(18);
        t.setClickable(true);                   // no touches on the page underneath
        TypedArray a = obtainStyledAttributes(new int[] {android.R.attr.colorBackground});
        t.setBackgroundColor(a.getColor(0, Color.WHITE));
        a.recycle();
        t.setVisibility(View.GONE);
        return t;
    }

    private void showCover() {
        String state = notRunningText();
        if (state != null) {                    // keep it current while it lasts
            ui.removeCallbacks(slow);
            cover.setText(state);
            coverState = true;
        } else if (cover.getVisibility() != View.VISIBLE || coverState) {
            coverState = false;
            cover.setText(getString(R.string.app_name) + "\n\nStarting...");
            ui.removeCallbacks(slow);
            ui.postDelayed(slow, SLOW_MS);
        }
        cover.setVisibility(View.VISIBLE);
    }

    private void hideCover() {
        if (failed) return;
        ui.removeCallbacks(slow);
        cover.setVisibility(View.GONE);
    }

    private void sayStillWaiting() {
        if (notRunningText() != null) { showCover(); return; }
        cover.setText(getString(R.string.app_name) + "\n\nNo answer from " + url() + " yet. Still trying.\n\n"
                + "Is the program running and listening on port " + BuildConfig.UI_PORT + "?\n" + LOGCAT);
    }

    @Override protected void onDestroy() {
        ui.removeCallbacksAndMessages(null);
        if (web != null) web.destroy();
        super.onDestroy();
    }
}
