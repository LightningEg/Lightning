package org.lightning.app;

import com.chaquo.python.android.PyApplication;

/** Chaquopy's application, plus the crash log installed before any window, service or job runs (BT-11AE). */
public final class LightningApplication extends PyApplication {
    @Override
    public void onCreate() {
        CrashLog.install(this);
        super.onCreate();
    }
}
