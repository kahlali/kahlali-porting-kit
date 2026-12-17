/*
 * SPDX-License-Identifier: Apache-2.0
 * Copyright (C) 2026 Hsin-Hsien Lee
 */
package @JAVA_PACKAGE@;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.IBinder;

/**
 * Foreground service around the Python entry point ("module:function" in cel-app.toml), which PyRunner runs on its
 * own thread. This is the Linux service's ExecStart. Your function should run forever (serve, loop, ...).
 *
 * If it returns or raises, and on_exit = "crash" (default), the process crashes on purpose: CelShell (Kahlali's
 * supervisor) sees a crash and brings the app back with its back-off rules - the same thing systemd
 * Restart=always did on Linux. on_exit = "stop" just stops the service, and nothing brings the program back.
 */
public class AppService extends Service {
    private static final String CHANNEL = "kahlali-port";

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        NotificationManager nm = getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel(CHANNEL, "App service", NotificationManager.IMPORTANCE_LOW));
        Notification n = new Notification.Builder(this, CHANNEL)
                .setSmallIcon(R.drawable.ic_app)
                .setContentTitle(getString(R.string.app_name))
                .setContentText("running")
                .setOngoing(true)
                .build();
        startForeground(1, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
        PyRunner.ensure(this, true);
        return START_STICKY;
    }

    @Override public IBinder onBind(Intent intent) {
        PyRunner.ensure(this, false);
        return null;
    }
}
