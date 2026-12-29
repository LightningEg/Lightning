package org.lightning.app;

import android.app.Activity;
import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.Paint;
import android.graphics.PixelFormat;
import android.graphics.Rect;
import android.graphics.drawable.Drawable;
import android.os.Build;
import android.view.View;
import android.view.Window;
import android.view.WindowInsetsController;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * The phone's status bar and navigation bar wear the page's own colours (BV-11Q). From target 35 the app is drawn
 * behind both bars, so the strips show the window's background: this paints the top strip in the page's app bar colour
 * (the theme-color tag theme-runtime.js keeps in step with the worn theme) and the bottom strip in the tab bar's, and
 * sets dark icons on a light strip and light icons on a dark one, so the clock, battery and notifications stay readable
 * in every theme. Before API 35 the same colours go to the window's own bar colours. With three buttons (not gestures)
 * Android also lays its own veil over the bottom strip, 80% of the window's first colour, unless told not to: that made
 * the strip mid blue under a white tab bar (owner, 2026-12-29).
 */
final class SystemBars {
    static final int START = 0xFFF5F8F7;  // the app's own background, before any page has loaded

    /** Read from the page: the theme-color tag, what stands at the screen's foot, and the page's ground, joined by "|".
     *  The foot is the tab bar; where it is hidden or absent (a sheet, login, a full-page form), the fixed panel there,
     *  or the colour a drawn panel names for its foot (--foot, phone-add.css). */
    static final String READ = "(function(){var d=document,m=d.querySelector('meta[name=theme-color]'),"
            + "t=d.querySelector('.phone-tabbar'),"
            + "plain=function(v){var n=/^color\\(srgb ([\\d.]+) ([\\d.]+) ([\\d.]+)\\)$/.exec(v);"
            + "return n?'rgb('+[n[1],n[2],n[3]].map(function(x){return Math.round(x*255);}).join(', ')+')':v;},"
            + "ground=function(e){return plain(getComputedStyle(e).backgroundColor);},"
            + "solid=function(v){return /^rgb\\(/.test(v);},"
            + "foot=t&&t.getClientRects().length?ground(t):'';"
            + "for(var e=foot?null:d.elementFromPoint(innerWidth/2,innerHeight-2);e&&e!==d.body&&!foot;e=e.parentElement){"
            + "var s=getComputedStyle(e),own=plain(s.getPropertyValue('--foot').trim());"
            + "if(solid(own))foot=own;else if(s.position==='fixed'&&solid(ground(e)))foot=ground(e);}"
            + "var page=solid(ground(d.body))?ground(d.body):ground(d.documentElement);"
            + "return (m?m.content:'')+'|'+foot+'|'+page;})()";

    private static final Pattern NUMBER = Pattern.compile("[\\d.]+");

    private final Activity activity;
    private final Strips strips = new Strips();

    SystemBars(Activity activity) {
        this.activity = activity;
    }

    Drawable background() {
        return strips;
    }

    /** The window's insets, so the strips cover exactly the bars. */
    void insets(int top, int bottom) {
        strips.topInset = top;
        strips.bottomInset = bottom;
        strips.invalidateSelf();
    }

    /** The answer to READ: a JSON string such as "\"rgb(234, 243, 238)|rgb(255, 255, 255)|rgb(245, 248, 247)\"". */
    void fromPage(String answer) {
        if (answer == null) return;
        String[] parts = answer.replace("\"", "").split("\\|", -1);
        if (parts.length < 3) return;
        int page = parse(parts[2], 0xFFFFFFFF);
        int top = parse(parts[0], page);
        int bottom = parse(parts[1], page);
        apply(over(top, page), over(bottom, page));
    }

    void apply(int top, int bottom) {
        strips.top = top;
        strips.bottom = bottom;
        strips.invalidateSelf();
        try {
            paintBars(top, bottom);
        } catch (RuntimeException styling) {
            // The bars' colours are cosmetic: whatever Android says, the app goes on with the bars as they are.
            android.util.Log.w("Lightning", "The system bars could not be coloured", styling);
        }
    }

    /** BT-11AE (r63): Play rejected 1344 because Android 16 closed the app here at every start. Before the window had a
     *  view, Window.getInsetsController() dereferenced a decor that did not exist yet (Android 14 tolerated it). The
     *  decor view is made first, so the controller always exists. */
    private void paintBars(int top, int bottom) {
        Window window = activity.getWindow();
        window.getDecorView();  // makes the window's view if it does not exist yet
        boolean lightTop = light(top);
        boolean lightBottom = light(bottom);
        if (Build.VERSION.SDK_INT >= 29) window.setNavigationBarContrastEnforced(false);  // no veil: the icons are set below
        if (Build.VERSION.SDK_INT < 35) {
            window.setStatusBarColor(top);
            window.setNavigationBarColor(bottom);
        }
        if (Build.VERSION.SDK_INT >= 30) {
            WindowInsetsController controller = window.getInsetsController();
            if (controller == null) return;
            int flags = (lightTop ? WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS : 0)
                    | (lightBottom ? WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS : 0);
            controller.setSystemBarsAppearance(flags, WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS
                    | WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS);
        } else {
            View decor = window.getDecorView();
            int ui = decor.getSystemUiVisibility() & ~View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR;
            if (lightTop) ui |= View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR;
            if (Build.VERSION.SDK_INT >= 26) {
                ui &= ~View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR;
                if (lightBottom) ui |= View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR;
            }
            decor.setSystemUiVisibility(ui);
        }
    }

    /** "rgb(1, 2, 3)", "rgba(1, 2, 3, 0.5)" or "#RRGGBB" as ARGB; anything else, or fully clear, is the fallback. */
    static int parse(String css, int fallback) {
        if (css == null) return fallback;
        String value = css.trim();
        if (value.matches("#[0-9a-fA-F]{6}")) return 0xFF000000 | Integer.parseInt(value.substring(1), 16);
        if (!value.startsWith("rgb")) return fallback;
        Matcher m = NUMBER.matcher(value);
        double[] n = new double[4];
        int count = 0;
        while (count < 4 && m.find()) n[count++] = Double.parseDouble(m.group());
        if (count < 3) return fallback;
        double alpha = count == 4 ? n[3] : 1;
        if (alpha <= 0) return fallback;
        return ((int) Math.round(alpha * 255) << 24) | (clamp(n[0]) << 16) | (clamp(n[1]) << 8) | clamp(n[2]);
    }

    /** A translucent colour laid over the page, so the strip is one solid colour. */
    static int over(int color, int under) {
        double a = ((color >>> 24) & 0xFF) / 255.0;
        int r = (int) Math.round(((color >> 16) & 0xFF) * a + ((under >> 16) & 0xFF) * (1 - a));
        int g = (int) Math.round(((color >> 8) & 0xFF) * a + ((under >> 8) & 0xFF) * (1 - a));
        int b = (int) Math.round((color & 0xFF) * a + (under & 0xFF) * (1 - a));
        return 0xFF000000 | (r << 16) | (g << 8) | b;
    }

    /** Light enough for dark icons: relative luminance above 0.179, where black text out-contrasts white. */
    static boolean light(int color) {
        return 0.2126 * linear((color >> 16) & 0xFF) + 0.7152 * linear((color >> 8) & 0xFF)
                + 0.0722 * linear(color & 0xFF) > 0.179;
    }

    private static double linear(int channel) {
        double c = channel / 255.0;
        return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
    }

    private static int clamp(double channel) {
        return (int) Math.max(0, Math.min(255, Math.round(channel)));
    }

    /** The window's background: the page colour, with the status strip on top and the navigation strip below. */
    private static final class Strips extends Drawable {
        final Paint paint = new Paint();
        int top = START;
        int bottom = START;
        int topInset;
        int bottomInset;

        @Override
        public void draw(Canvas canvas) {
            Rect b = getBounds();
            paint.setColor(bottom);  // the sides too: held sideways, the three buttons stand there
            canvas.drawRect(b, paint);
            paint.setColor(top);
            canvas.drawRect(b.left, b.top, b.right, b.top + topInset, paint);
            paint.setColor(bottom);
            canvas.drawRect(b.left, b.bottom - bottomInset, b.right, b.bottom, paint);
        }

        @Override public void setAlpha(int alpha) {}
        @Override public void setColorFilter(ColorFilter filter) {}
        @Override public int getOpacity() { return PixelFormat.OPAQUE; }
    }
}
