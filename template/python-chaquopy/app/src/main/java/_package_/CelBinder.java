/*
 * SPDX-License-Identifier: Apache-2.0
 * Copyright (C) 2026 Hsin-Hsien Lee
 */
package @JAVA_PACKAGE@;

import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.ServiceConnection;
import android.os.IBinder;

import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

/**
 * Lets Python bind a Kahlali AIDL service synchronously (cel_port.bind_cel_service). Call from a background
 * thread. Returns null after timeoutMs (not Kahlali, app not allowed, or no stub jar on your side).
 */
public final class CelBinder {
    public static final String PACKAGE = "com.coreedgelab.celshell";

    public static IBinder bind(Context ctx, String action, long timeoutMs) throws InterruptedException {
        final IBinder[] out = new IBinder[1];
        final CountDownLatch done = new CountDownLatch(1);
        ServiceConnection conn = new ServiceConnection() {
            @Override public void onServiceConnected(ComponentName n, IBinder b) { out[0] = b; done.countDown(); }
            @Override public void onServiceDisconnected(ComponentName n) {}
            @Override public void onNullBinding(ComponentName n) { done.countDown(); }
        };
        Intent i = new Intent(action).setPackage(PACKAGE);
        if (!ctx.getApplicationContext().bindService(i, Context.BIND_AUTO_CREATE,
                Executors.newSingleThreadExecutor(), conn)) return null;
        done.await(timeoutMs, TimeUnit.MILLISECONDS);
        return out[0];
    }

    private CelBinder() {}
}
