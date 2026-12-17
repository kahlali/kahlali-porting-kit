/*
 * SPDX-License-Identifier: Apache-2.0
 * Copyright (C) 2026 Hsin-Hsien Lee
 */
package @JAVA_PACKAGE@;

import java.io.IOException;
import java.io.InputStream;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.nio.charset.StandardCharsets;

/** One plain GET / to the app's own web server on 127.0.0.1, the address the screen shows (or just a connect). */
final class UiProbe {
    private static final int DRAIN_BYTES = 256 * 1024, DRAIN_MS = 3000;

    /** @return true if any HTTP answer came (200, 302, 404, 500...): the question is only whether the server answers */
    static boolean answers(int port, int timeoutMs) {
        try (Socket s = new Socket()) {
            s.connect(new InetSocketAddress(InetAddress.getByAddress(new byte[] {127, 0, 0, 1}), port), timeoutMs);
            s.setSoTimeout(timeoutMs);
            s.getOutputStream().write(("GET / HTTP/1.1\r\nHost: 127.0.0.1:" + port
                    + "\r\nUser-Agent: kahlali-ui-watchdog\r\nAccept: */*\r\nConnection: close\r\n\r\n")
                    .getBytes(StandardCharsets.US_ASCII));
            InputStream in = s.getInputStream();
            byte[] buf = new byte[8192];
            int have = 0;
            while (have < 5) {
                int n = in.read(buf, have, buf.length - have);
                if (n < 0) return false;
                have += n;
            }
            boolean http = new String(buf, 0, 5, StandardCharsets.US_ASCII).equals("HTTP/");
            if (http) drain(s, in, buf);
            return http;
        } catch (IOException e) {
            return false;
        }
    }

    /** @return true if something accepts a TCP connection on 127.0.0.1:port (no request is sent) */
    static boolean listening(int port, int timeoutMs) {
        try (Socket s = new Socket()) {
            s.connect(new InetSocketAddress(InetAddress.getByAddress(new byte[] {127, 0, 0, 1}), port), timeoutMs);
            return true;
        } catch (IOException e) {
            return false;
        }
    }

    /** Read the rest, so the server does not log a broken pipe on every probe. Its outcome does not matter. */
    private static void drain(Socket s, InputStream in, byte[] buf) {
        try {
            s.setSoTimeout(1000);
            long end = System.nanoTime() + DRAIN_MS * 1_000_000L;
            int total = 0, n;
            while (total < DRAIN_BYTES && System.nanoTime() < end && (n = in.read(buf)) >= 0) total += n;
        } catch (IOException e) { /* ignored */ }
    }

    private UiProbe() {}
}
