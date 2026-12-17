/*
 * SPDX-License-Identifier: Apache-2.0
 * Copyright (C) 2026 Hsin-Hsien Lee
 */
package @JAVA_PACKAGE@;

import android.app.Application;
import android.util.Log;

import com.chaquo.python.PyException;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

/** Starts the Python interpreter once per process and tells cel_port where the app's private dirs are. */
public class CelPortApp extends Application {
    @Override public void onCreate() {
        super.onCreate();
        if (!Python.isStarted()) Python.start(new AndroidPlatform(this));
        Python.getInstance().getModule("@RUNTIME_MODULE@")
                .callAttr("_init_android", getFilesDir().getAbsolutePath(), getCacheDir().getAbsolutePath(),
                        getApplicationInfo().nativeLibraryDir, getPackageName());
        if (!"crash".equals(BuildConfig.ON_THREAD_ERROR)) return;
        try {
            Python.getInstance().getModule("@RUNTIME_MODULE@").callAttr("_crash_on_thread_error");
        } catch (PyException e) {                   // your own older copy of the runtime module
            Log.w("CelPort", "on_thread_error=crash not available", e);
        }
    }
}
