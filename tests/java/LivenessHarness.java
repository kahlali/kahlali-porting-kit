// SPDX-License-Identifier: Apache-2.0
// Copyright (C) 2026 Hsin-Hsien Lee
// Runs the template's PyRunner / Watchdog / Heartbeat / UiProbe / KeepAliveService on a desktop JVM (tests/test_liveness.py).
package @JAVA_PACKAGE@;

import android.content.Context;
import android.content.Intent;
import com.chaquo.python.PyException;
import com.chaquo.python.Python;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.net.SocketTimeoutException;
import java.util.concurrent.CountDownLatch;

public class LivenessHarness {
    static void check(boolean ok, String what) {
        if (!ok) { System.out.println("FAILED " + what); System.out.flush(); Runtime.getRuntime().halt(1); }
    }

    /** A little web server. kind: ok | 404 | slow (answers after 1.5 s) | silent (accepts, never answers) | junk */
    static final class Server implements AutoCloseable {
        final ServerSocket ss;
        final Thread t;
        volatile boolean stop;

        Server(String kind) throws Exception {
            ss = new ServerSocket(Integer.getInteger("PORT", 0), 50, InetAddress.getByName("127.0.0.1"));
            ss.setSoTimeout(100);
            t = new Thread(() -> {
                while (!stop) {
                    final Socket s;
                    try { s = ss.accept(); } catch (SocketTimeoutException e) { continue; } catch (Exception e) { return; }
                    new Thread(() -> answer(s, kind)).start();
                }
            });
            t.setDaemon(true);
            t.start();
        }

        static void answer(Socket s, String kind) {
            try {
                if (kind.equals("silent")) { Thread.sleep(60_000); return; }
                if (kind.equals("slow")) Thread.sleep(1500);
                s.getInputStream().read(new byte[4096]);
                OutputStream o = s.getOutputStream();
                o.write((kind.equals("junk") ? "hello world\n"
                        : "HTTP/1.0 " + (kind.equals("404") ? "404 no" : "200 OK") + "\r\n\r\nbody").getBytes());
                s.close();
            } catch (Exception e) { /* ignored */ }
        }

        int port() { return ss.getLocalPort(); }

        @Override public void close() throws Exception { stop = true; t.join(); ss.close(); }
    }

    public static void main(String[] a) throws Exception {
        Thread.setDefaultUncaughtExceptionHandler((t, e) -> {       // what Android does: report, then end the process
            System.out.println("CRASH " + t.getName() + ": " + e);
            System.out.flush();
            if (Boolean.getBoolean("BROKEN_HANDLER")) return;
            Runtime.getRuntime().halt(10);
        });
        Context app = new Context();
        switch (a[0]) {
            case "heartbeat": {
                Heartbeat h = new Heartbeat(10_000);
                for (int i = 0; i < 100; i++) check(h.tick(1000, false) < 0, "off before the first beat");
                h.beat();
                check(h.tick(1000, false) < 0, "sees the beat");
                for (int i = 1; i <= 9; i++) check(h.tick(1000, false) < 0, "silent " + i + " s is fine");
                check(h.tick(1000, false) == 10_000, "silent 10 s is not");
                h.beat();
                check(h.tick(1000, false) < 0, "a beat clears it");
                check(h.tick(3_600_000, false) < 0, "an hour in which the watchdog did not run counts 2 s");
                check(h.tick(-5000, false) < 0, "never backwards");
                for (int i = 0; i < 3; i++) check(h.tick(2000, false) < 0, "2+6 s");
                check(h.tick(2000, true) < 0, "held");
                for (int i = 0; i < 4; i++) check(h.tick(2000, false) < 0, "counts from zero after a hold");
                check(h.tick(2000, false) == 10_000, "and fires again");
                h.reset();
                check(h.tick(2000, false) < 0 && h.tick(20_000, false) < 0, "reset = never reported");
                Heartbeat off = new Heartbeat(0);
                off.beat();
                for (int i = 0; i < 100; i++) check(off.tick(2000, false) < 0, "limit 0 = off");
                break;
            }
            case "probe":
                for (String k : new String[] {"ok", "404", "slow"})
                    try (Server s = new Server(k)) { check(UiProbe.answers(s.port(), 3000), k); }
                for (String k : new String[] {"silent", "junk"})
                    try (Server s = new Server(k)) { check(!UiProbe.answers(s.port(), 700), k); }
                Server gone = new Server("ok");
                int port = gone.port();
                gone.close();
                check(!UiProbe.answers(port, 700), "closed port");
                break;
            case "alive-hang":                      // reports three times, then is stuck
                for (int i = 0; i < 3; i++) { Watchdog.alive(); Thread.sleep(300); }
                Thread.sleep(8000);
                break;
            case "alive-ok":
                for (int i = 0; i < 12; i++) { Watchdog.alive(); Thread.sleep(500); }
                break;
            case "never-alive":
                Thread.sleep(6000);
                break;
            case "debugger":
                android.os.Debug.connected = true;
                Watchdog.alive();
                Thread.sleep(6000);
                break;
            case "ui-gone": {                       // answered once, then the server goes away
                Server s = new Server("ok");
                Watchdog.startUi();
                Thread.sleep(2500);
                s.close();
                Thread.sleep(9000);
                break;
            }
            case "ui-ok": case "ui-never": case "ui-slow":
                if (!a[0].equals("ui-never")) new Server(a[0].equals("ui-slow") ? "slow" : "ok");
                Watchdog.startUi();
                Thread.sleep(9000);
                break;
            case "once": {                          // the screen and Kahlali's binding at the same time
                CountDownLatch go = new CountDownLatch(1);
                for (int i = 0; i < 8; i++) {
                    final boolean again = i % 2 == 0;
                    new Thread(() -> {
                        try { go.await(); } catch (InterruptedException e) { return; }
                        if (again) PyRunner.ensure(app, true); else new KeepAliveService().onBind(new Intent());
                    }).start();
                }
                go.countDown();
                Thread.sleep(1500);
                check(Python.runs.get() == 1, "one run, not " + Python.runs.get());
                break;
            }
            case "bound":                           // background role: nothing but the binding
                check(new KeepAliveService().onBind(new Intent()) != null, "binder");
                Thread.sleep(1000);
                check(Python.runs.get() == 1, "the binding starts the program");
                break;
            case "raise":
                Python.entry = () -> { throw new PyException("ValueError: boom"); };
                PyRunner.ensure(app, false);
                Thread.sleep(3000);
                break;
            case "return":
                Python.entry = () -> { };
                PyRunner.ensure(app, false);
                Thread.sleep(3000);
                break;
            case "stop": {
                Python.entry = () -> { Watchdog.alive(); };
                PyRunner.ensure(app, false);
                Thread.sleep(500);
                check(Context.stopped == 1, "service stopped once");
                check(PyRunner.ended() != null && PyRunner.ended().contains("returned"), "the screen can say why");
                Watchdog.alive();                   // a thread the program left behind
                Thread.sleep(5000);                 // longer than the limit: must not crash
                new KeepAliveService().onBind(new Intent());
                Thread.sleep(500);
                check(Python.runs.get() == 1, "a new binding does not run a stopped program again");
                PyRunner.ensure(app, true);
                Thread.sleep(500);
                check(Python.runs.get() == 2, "opening the screen does");
                break;
            }
            case "port-busy": {                     // another app already listens on ui_port
                Server other = new Server("ok");
                PyRunner.ensure(app, true);
                Thread.sleep(1500);
                check(Python.runs.get() == 0, "does not start while another app holds the port");
                check(PyRunner.portBusy() && !PyRunner.portChecked(), "the screen can say so (and not show that page)");
                other.close();
                Thread.sleep(PyRunner.PORT_RETRY_MS + 1500);
                check(Python.runs.get() == 1, "starts once the port is free");
                check(!PyRunner.portBusy() && PyRunner.portChecked(), "and the page can be shown");
                break;
            }
            case "port-free":                       // the usual case: nothing on ui_port yet, start at once
                PyRunner.ensure(app, true);
                Thread.sleep(800);
                check(Python.runs.get() == 1 && !PyRunner.portBusy() && PyRunner.portChecked(), "started at once");
                break;
            case "stuck-report":                    // the crash handler does nothing: killed after a while
                PyRunner.crash("x");
                Thread.sleep(PyRunner.KILL_AFTER_MS + 5000);
                break;
            default:
                check(false, "unknown case " + a[0]);
        }
        System.out.println("OK " + a[0]);
        System.out.flush();
        Runtime.getRuntime().halt(0);
    }
}
