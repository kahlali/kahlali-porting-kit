/*
 * SPDX-License-Identifier: Apache-2.0
 * Copyright (C) 2026 Hsin-Hsien Lee
 */
package @JAVA_PACKAGE@;

import java.util.concurrent.atomic.AtomicLong;

/**
 * Something that has to keep reporting. Off until the first beat(); then tick() says when it has been silent too
 * long. No clock in here: the watchdog thread passes in how much time it saw go by, so nothing depends on the wall
 * clock and a pause of the whole process (frozen, SIGSTOP, device asleep) is not counted as silence.
 */
final class Heartbeat {
    /** The most one tick can add: a longer gap means the watchdog itself did not run, so the app could not either. */
    static final long MAX_STEP_MS = 2000;

    private final AtomicLong beats = new AtomicLong();
    private final long limitMs;
    private long seen, silentMs;                    // only touched by tick(), the watchdog thread

    Heartbeat(long limitMs) { this.limitMs = limitMs; }

    void beat() { beats.incrementAndGet(); }

    /** Back to "never reported". */
    void reset() { beats.set(0); }

    /** @return milliseconds of silence if that is too much, else -1 */
    long tick(long elapsedMs, boolean hold) {
        long n = beats.get();
        if (n == 0 || n != seen || hold || limitMs <= 0) {
            seen = n;
            silentMs = 0;
            return -1;
        }
        silentMs += Math.max(0, Math.min(elapsedMs, MAX_STEP_MS));
        return silentMs >= limitMs ? silentMs : -1;
    }
}
