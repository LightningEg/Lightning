package org.lightning.app;

import com.chaquo.python.android.PyApplication;

/** Chaquopy's application, plus the crash log and the safety net, before any window, service or job runs (BT-11AE). */
public final class LightningApplication extends PyApplication {
    @Override
    public void onCreate() {
        CrashLog.install(this);
        super.onCreate();
        SafetyNet.install(this);  // owner, 2026-12-11: an error on the screen's thread goes back to Home, twice a minute at most
    }
}
