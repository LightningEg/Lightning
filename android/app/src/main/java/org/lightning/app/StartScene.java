package org.lightning.app;

import android.animation.AnimatorSet;
import android.animation.ObjectAnimator;
import android.content.Context;
import android.graphics.Canvas;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.Shader;
import android.view.Gravity;
import android.view.View;
import android.view.animation.AccelerateDecelerateInterpolator;
import android.view.animation.DecelerateInterpolator;
import android.widget.FrameLayout;
import android.widget.ImageView;
import java.util.Calendar;

/**
 * The loading screen (owner's pick, 2026-12-25): Home's river, blue by day and at sunset in the evening, with the boat
 * sailing in under the logo while Python starts. The login page draws the same sky, river and logo in the same places
 * (gate.css), so when it is ready this view fades and only the sheet seems to rise. Its pictures and colours are made by
 * tools/start_scene.py from the pages' own. Nothing waits for its motion: MainActivity lets it go the moment a page shows.
 */
final class StartScene extends FrameLayout {
    /** gate.css: the river stands on the round edge of a 284px sheet, which covers its last 34px. */
    private static final int FOOT = 250;
    private static final float WIDTH = 1.38f;
    private static final float SHORE = 0.219f;
    private static final int LOGO_TOP = 150;
    /** gate.css .gate-art::before: how far above the river's foot each colour stands, over the shore line. */
    private static final int[] RISE = {219, 145, 94, 49, 20, -10};
    private static final String PREFERENCES = "start-scene";
    private static final String ARABIC = "arabic";

    private final float dp = getResources().getDisplayMetrics().density;
    private final boolean evening;
    private final int[] sky;
    private final int water;
    private final Paint paint = new Paint();
    private final ImageView river;
    private final ImageView boat;
    private final AnimatorSet sailing = new AnimatorSet();
    private Shader air;
    private Shader top;
    private float foot;

    StartScene(Context context) {
        super(context);
        setWillNotDraw(false);
        evening = evening(Calendar.getInstance().get(Calendar.HOUR_OF_DAY));
        sky = getResources().getIntArray(evening ? R.array.start_sky_evening : R.array.start_sky_day);
        water = context.getColor(evening ? R.color.start_water_evening : R.color.start_water_day);
        boolean arabic = context.getSharedPreferences(PREFERENCES, Context.MODE_PRIVATE).getBoolean(ARABIC,
                "ar".equals(getResources().getConfiguration().getLocales().get(0).getLanguage()));
        river = picture(evening ? R.drawable.start_river_evening : R.drawable.start_river_day);
        boat = picture(arabic ? R.drawable.start_boat_ar : R.drawable.start_boat);
        if (arabic) {  // Arabic reads the river the other way, as on every page
            river.setScaleX(-1);
            boat.setScaleX(-1);
        }
        ImageView brand = new ImageView(context);
        brand.setImageResource(R.drawable.start_brand);
        brand.setContentDescription("Lightning");
        LayoutParams place = new LayoutParams((int) (150 * dp), (int) (131 * dp), Gravity.TOP | Gravity.CENTER_HORIZONTAL);
        place.topMargin = (int) (LOGO_TOP * dp);
        addView(brand, place);
        sail(arabic ? 1 : -1);
    }

    /** The hours of "Good evening": greeting_at in lightning/ui/phone/screens/home.py. */
    static boolean evening(int hour) {
        return hour < 4 || hour >= 17;
    }

    /** The page's language, kept for the next start: this screen shows before any page can say it. */
    static void remember(Context context, boolean arabic) {
        context.getSharedPreferences(PREFERENCES, Context.MODE_PRIVATE).edit().putBoolean(ARABIC, arabic).apply();
    }

    int topColour() {
        return sky[0];
    }

    int bottomColour() {
        return water;
    }

    /** A page is on screen under this one: fade out of its way. Taps already reach the page. */
    void letGo() {
        animate().alpha(0f).setDuration(180).withEndAction(() -> {
            if (getParent() instanceof FrameLayout) ((FrameLayout) getParent()).removeView(this);
        });
    }

    private ImageView picture(int drawing) {
        ImageView view = new ImageView(getContext());
        view.setImageResource(drawing);
        view.setScaleType(ImageView.ScaleType.FIT_XY);
        view.setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
        addView(view);
        return view;
    }

    /** In from the side to where the login page's boat rests, then gently on the water. Android plays none of it when
     *  the person has turned animations off: the boat is simply there. */
    private void sail(int from) {
        ObjectAnimator in = ObjectAnimator.ofFloat(boat, View.TRANSLATION_X, from * 230 * dp, 0f);
        in.setDuration(1800);
        in.setInterpolator(new DecelerateInterpolator(1.6f));
        ObjectAnimator rock = ObjectAnimator.ofFloat(boat, View.TRANSLATION_Y, 0f, 2 * dp);
        rock.setDuration(1400);
        rock.setInterpolator(new AccelerateDecelerateInterpolator());
        rock.setRepeatCount(ObjectAnimator.INFINITE);
        rock.setRepeatMode(ObjectAnimator.REVERSE);
        sailing.playTogether(in, rock);
    }

    @Override
    protected void onAttachedToWindow() {
        super.onAttachedToWindow();
        sailing.start();
    }

    @Override
    protected void onDetachedFromWindow() {
        sailing.cancel();
        super.onDetachedFromWindow();
    }

    @Override
    protected void onMeasure(int widthSpec, int heightSpec) {
        super.onMeasure(widthSpec, heightSpec);
        int width = Math.round(getMeasuredWidth() * WIDTH);
        int height = Math.round(width * 162 / 390f);
        for (ImageView view : new ImageView[] {river, boat}) {
            view.measure(MeasureSpec.makeMeasureSpec(width, MeasureSpec.EXACTLY),
                    MeasureSpec.makeMeasureSpec(height, MeasureSpec.EXACTLY));
        }
    }

    @Override
    protected void onLayout(boolean changed, int left, int upper, int right, int lower) {
        super.onLayout(changed, left, upper, right, lower);
        int width = right - left;
        int height = lower - upper;
        foot = Math.max(height * 0.4f, height - FOOT * dp);
        int x = (width - river.getMeasuredWidth()) / 2;
        int y = Math.round(foot) - river.getMeasuredHeight();
        for (ImageView view : new ImageView[] {river, boat}) {
            view.layout(x, y, x + view.getMeasuredWidth(), y + view.getMeasuredHeight());
        }
        air = new LinearGradient(0, foot - height, 0, foot, sky, stops(width, height), Shader.TileMode.CLAMP);
        top = new LinearGradient(0, 0, 0, 180 * dp, sky[0], sky[0] & 0xFFFFFF, Shader.TileMode.CLAMP);
    }

    /** Where each of the sky's colours stands, from 0 (a screen above the river's foot) to 1 (the foot). */
    private float[] stops(int width, int height) {
        float[] marks = new float[RISE.length + 2];
        for (int i = 0; i < RISE.length; i++) {
            marks[i + 1] = Math.max(marks[i], 1 - (SHORE * width + RISE[i] * dp) / Math.max(1, height));
        }
        marks[RISE.length + 1] = 1;
        int steps = (sky.length - 1) / (marks.length - 1);
        float[] stops = new float[sky.length];
        for (int i = 0; i < stops.length - 1; i++) {
            float one = marks[i / steps];
            stops[i] = one + (marks[i / steps + 1] - one) * (i % steps) / steps;
        }
        stops[stops.length - 1] = 1;
        return stops;
    }

    @Override
    protected void onDraw(Canvas canvas) {
        paint.setShader(null);
        paint.setColor(water);
        canvas.drawRect(0, 0, getWidth(), getHeight(), paint);
        paint.setColor(0xFF000000);
        paint.setShader(air);
        canvas.drawRect(0, 0, getWidth(), foot, paint);
        paint.setShader(top);
        canvas.drawRect(0, 0, getWidth(), 180 * dp, paint);
    }
}
