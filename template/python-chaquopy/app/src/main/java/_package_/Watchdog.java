/*
 * SPDX-License-Identifier: Apache-2.0
 * Copyright (C) 2026 Hsin-Hsien Lee
 */
package @JAVA_PACKAGE@;

import android.os.Debug;
import android.util.Log;

/**
 * Notices a Python program that is stuck but has not ended, and crashes the process so that Kahlali brings the app
 * back. Two checks, both off until the program turns them on (cel-app.toml [android]):
 *   alive_timeout_s  cel_port.alive() was called at least once and then not for this long
 *   ui_watchdog_s    the web page on ui_port answered at least once and then not for this long
 * Plain Java threads: they run on when the Python interpreter is blocked, also while something holds the GIL.
 * A connected Java debugger pauses both.
 */
public final class Watchdog {
    private static final String TAG = "CelPort";
    private static final long TICK_MS = 1000;
    private static final Heartbeat sAlive = new Heartbeat(BuildConfig.ALIVE_TIMEOUT_S * 1000L);
    private static final Heartbeat sUi = new Heartbeat(BuildConfig.UI_WATCHDOG_S * 1000L);
    private static Thread sTicker, sProbe;
    private static volatile boolean sSuspended, sAliveSeen, sUiSeen;

    /** cel_port.alive() */
    public static void alive() {
        if (BuildConfig.ALIVE_TIMEOUT_S <= 0 || sSuspended) return;
        if (!sAliveSeen) {
            sAliveSeen = true;
            Log.i(TAG, "watchdog: alive() seen, alive_timeout_s = " + BuildConfig.ALIVE_TIMEOUT_S);
            startTicker();
        }
        sAlive.beat();
    }

    static synchronized void startUi() {
        if (BuildConfig.UI_WATCHDOG_S <= 0 || BuildConfig.UI_PORT <= 0 || sProbe != null) return;
        sProbe = new Thread(Watchdog::probeLoop, "kahlali-ui-watchdog");
        sProbe.setDaemon(true);
        sProbe.start();
        startTicker();
    }

    /** The program ended on purpose (on_exit = "stop"). */
    static void suspend() { sSuspended = true; }

    /** The program is about to start: nothing has reported yet. */
    static void resume() {
        sAlive.reset();
        sUi.reset();
        sAliveSeen = sUiSeen = sSuspended = false;
    }

    private static synchronized void startTicker() {
        if (sTicker != null) return;
        sTicker = new Thread(Watchdog::tickLoop, "kahlali-watchdog");
        sTicker.setDaemon(true);
        sTicker.start();
    }

    private static void tickLoop() {
        long last = System.nanoTime();              // CLOCK_MONOTONIC: no jumps, stands still while the device sleeps
        while (true) {
            try { Thread.sleep(TICK_MS); } catch (InterruptedException e) { /* go on */ }
            long now = System.nanoTime(), ms = (now - last) / 1_000_000L;
            last = now;
            boolean hold = sSuspended || Debug.isDebuggerConnected() || Debug.waitingForDebugger();
            long a = sAlive.tick(ms, hold), u = sUi.tick(ms, hold);
            if (a >= 0) {
                PyRunner.crash("Python has not reported for " + a / 1000 + " s (cel_port.alive(), alive_timeout_s = "
                        + BuildConfig.ALIVE_TIMEOUT_S + ")");
                return;
            }
            if (u >= 0) {
                PyRunner.crash("no answer from the app's web page http://127.0.0.1:" + BuildConfig.UI_PORT + "/ for "
                        + u / 1000 + " s (ui_watchdog_s = " + BuildConfig.UI_WATCHDOG_S + ")");
                return;
            }
        }
    }

    private static void probeLoop() {
        int limit = BuildConfig.UI_WATCHDOG_S * 1000;
        long pause = Math.max(1000, Math.min(limit / 6, 10_000));
        while (true) {
            // One slow answer may take the whole time allowed: only silence counts, not slowness.
            if (!sSuspended && UiProbe.answers(BuildConfig.UI_PORT, limit)) {
                if (!sUiSeen) {
                    sUiSeen = true;
                    Log.i(TAG, "watchdog: web page answers, ui_watchdog_s = " + BuildConfig.UI_WATCHDOG_S);
                }
                sUi.beat();
            }
            try { Thread.sleep(pause); } catch (InterruptedException e) { /* go on */ }
        }
    }

    private Watchdog() {}
}
