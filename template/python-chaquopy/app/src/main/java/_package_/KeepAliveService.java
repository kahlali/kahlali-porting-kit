/*
 * SPDX-License-Identifier: Apache-2.0
 * Copyright (C) 2026 Hsin-Hsien Lee
 */
package @JAVA_PACKAGE@;

import android.app.Service;
import android.content.Intent;
import android.os.Binder;
import android.os.IBinder;

/**
 * Kahlali keep-alive contract: a bindable service with action com.coreedgelab.cel.action.KEEP_ALIVE.
 * CelShell binds it to raise this app's priority (kill order: other apps first, the managed app last).
 * In the background role this binding is also the only thing that starts the app (no screen is opened), so the
 * Python program is started here too, unless it is running already.
 */
public class KeepAliveService extends Service {
    private final IBinder binder = new Binder();

    @Override public IBinder onBind(Intent intent) {
        PyRunner.ensure(this, false);
        return binder;
    }
}
