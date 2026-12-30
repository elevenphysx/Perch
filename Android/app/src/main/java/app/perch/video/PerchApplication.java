package app.perch.video;

import android.app.Application;

public final class PerchApplication extends Application {
    private AppController controller;
    @Override public void onCreate() {
        super.onCreate();
        controller = new AppController(this);
    }
    public AppController controller() { return controller; }
}
