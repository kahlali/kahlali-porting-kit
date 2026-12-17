/*
 * SPDX-License-Identifier: Apache-2.0
 * Copyright (C) 2026 Hsin-Hsien Lee
 */
package @JAVA_PACKAGE@;

import android.content.Context;
import android.content.Intent;
import android.os.Process;
import android.util.Log;

import com.chaquo.python.PyException;
import com.chaquo.python.Python;

/**
 * Runs the Python entry point ("module:function" in cel-app.toml) on its own thread, once per process, no matter
 * which component comes up first: AppService (the screen was opened) or KeepAliveService (Kahlali bound the app, e.g.
 * in the background role, where no screen is ever opened). Every component runs in the same process, so the static
 * state is enough. A new process starts with none, so the entry point runs again after a kill or a reboot.
 *
 * Bound only (no screen): no foreground service is started from here. Android 12+ restricts starting one from the
 * background, and it is not needed: the binding is what keeps the process up. The app is not direct-boot aware, so
 * Android does not start it before the user storage (where Chaquopy keeps its files) is unlocked.
 */
public final class PyRunner {
    static final String TAG = "CelPort";
    static final long KILL_AFTER_MS = 15_000;
    static final long PORT_RETRY_MS = 2_000;
    private static final int PORT_CONNECT_MS = 500;
    private static Thread sWorker;
    private static int sRuns;                      // entry point runs started in this process
    private static volatile String sEnded;         // on_exit = "stop": why the entry point ended; null while it runs
    private static volatile boolean sPortChecked;  // ui_port was free (or not used) when the first run started
    private static volatile boolean sPortBusy;     // ui_port is held by another app: the first run waits for it

    /**
     * Start the entry point unless it is running.
     * @param again also when it already ended in this process (on_exit = "stop"): opening the screen runs it again,
     *              as before; a new binding does not
     */
    static synchronized void ensure(Context ctx, boolean again) {
        if (sWorker != null && (sWorker.isAlive() || !again)) return;
        final Context app = ctx.getApplicationContext();
        final boolean first = sRuns++ == 0;
        sEnded = null;
        Watchdog.resume();
        sWorker = new Thread(() -> run(app, first), "python-main");
        sWorker.start();
    }

    /** For the screen: null while the entry point runs (or is about to); else why it ended (on_exit = "stop"). */
    static String ended() { return sEnded; }

    /** For the screen: the program has not started because another app listens on ui_port. */
    static boolean portBusy() { return sPortBusy; }

    /** For the screen: the page on ui_port can be shown (it is ours, not another app's). */
    static boolean portChecked() { return sPortChecked; }

    /**
     * All apps share 127.0.0.1. Before the first run in this process nothing of ours listens on ui_port, so an
     * answer there is another app (two apps built with the same ui_port). Starting anyway would fail to bind and
     * crash again and again, while the screen showed the other app's page. Wait instead, and start once it is free.
     */
    private static void waitForFreePort() {
        boolean said = false;
        while (UiProbe.listening(BuildConfig.UI_PORT, PORT_CONNECT_MS)) {
            sPortBusy = true;
            if (!said) {
                said = true;
                Log.e(TAG, "port " + BuildConfig.UI_PORT + " on 127.0.0.1 is already used by another app: not starting "
                        + BuildConfig.ENTRY_MODULE + ":" + BuildConfig.ENTRY_FUNC + " until it is free. Give each app "
                        + "its own [android].ui_port (and the same port in your code), rebuild and install again.");
            }
            try { Thread.sleep(PORT_RETRY_MS); } catch (InterruptedException e) { /* go on */ }
        }
        if (said) Log.i(TAG, "port " + BuildConfig.UI_PORT + " is free now: starting");
        sPortBusy = false;
    }

    private static void run(Context app, boolean first) {
        if (first && BuildConfig.UI_PORT > 0) waitForFreePort();
        sPortChecked = true;
        String why;
        try {
            Log.i(TAG, "starting " + BuildConfig.ENTRY_MODULE + ":" + BuildConfig.ENTRY_FUNC);
            Watchdog.startUi();
            Python.getInstance().getModule(BuildConfig.ENTRY_MODULE).callAttr(BuildConfig.ENTRY_FUNC);
            why = "entry point returned";
        } catch (PyException e) {
            why = "entry point raised: " + e.getMessage();
            Log.e(TAG, why, e);
        }
        if ("stop".equals(BuildConfig.ON_EXIT)) {
            Watchdog.suspend();                     // nothing runs any more, on purpose: nothing to watch
            sEnded = why;
            Log.w(TAG, why + " -> stopping service (on_exit=stop)");
            app.stopService(new Intent(app, AppService.class));     // not running in the background role: no-op
            return;
        }
        crash("Python " + why);
    }

    /**
     * End the process as an app crash, so that Kahlali sees a crash and brings the app back. Works from any thread,
     * also when the main thread or the Python interpreter is stuck.
     */
    public static void crash(String why) {
        Log.e(TAG, why + " -> crashing the process so Kahlali restarts the app");
        Thread t = new Thread(() -> { throw new RuntimeException(why); }, "kahlali-crash");
        t.start();
        Thread last = new Thread(() -> {            // if the crash report itself gets stuck
            try { Thread.sleep(KILL_AFTER_MS); } catch (InterruptedException e) { /* go on */ }
            Log.e(TAG, "still here after " + KILL_AFTER_MS + " ms, killing the process");
            Process.killProcess(Process.myPid());
        }, "kahlali-crash-last");
        last.setDaemon(true);
        last.start();
    }

    private PyRunner() {}
}
