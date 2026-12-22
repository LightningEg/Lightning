package org.lightning.app;

import android.app.Activity;
import android.app.Dialog;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.content.res.ColorStateList;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.widget.Button;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

/** IV-11AT: Python could not start. The page says so and offers "Try again"; the small "!" opens a sheet with where it
 *  stopped (CrashLog.details: no message, amount or name), to send to Lightning or copy. */
final class StartProblem {
    private static final int INK = 0xFF0D2233, NILE = 0xFF0A2442, ROSE = 0xFFC93D72, ROSE_PALE = 0xFFFBE9EF;
    private static final int WELL = 0xFFEAF3EE, WHITE = 0xFFFFFFFF;

    private StartProblem() {
    }

    static View view(Activity activity, String details, Runnable again) {
        boolean arabic = arabic(activity);
        LinearLayout page = column(activity);
        page.setGravity(Gravity.CENTER);
        page.setPadding(dp(activity, 24), dp(activity, 24), dp(activity, 24), dp(activity, 24));
        ImageView lockup = new ImageView(activity);
        lockup.setImageResource(R.drawable.lightning_lockup);
        lockup.setContentDescription("Lightning");
        page.addView(lockup, new LinearLayout.LayoutParams(dp(activity, 226), dp(activity, 56)));

        LinearLayout line = new LinearLayout(activity);
        line.setGravity(Gravity.CENTER_VERTICAL);
        line.addView(title(activity, arabic ? "لايتنينج مفتحش" : "Could not start", 24));
        TextView mark = new TextView(activity);
        mark.setText("!");
        mark.setTextSize(13);
        mark.setTypeface(Typeface.DEFAULT_BOLD);
        mark.setTextColor(ROSE);
        mark.setGravity(Gravity.CENTER);
        GradientDrawable dot = shape(ROSE_PALE, dp(activity, 11));
        // the dot is 22dp in a 48dp touch area
        mark.setBackground(new android.graphics.drawable.InsetDrawable(dot, dp(activity, 13)));
        mark.setContentDescription(arabic ? "إيه اللي حصل" : "What went wrong");
        mark.setOnClickListener(tapped -> sheet(activity, details, arabic));
        line.addView(mark, new LinearLayout.LayoutParams(dp(activity, 48), dp(activity, 48)));
        LinearLayout.LayoutParams under = wrap();
        under.topMargin = dp(activity, 28);
        page.addView(line, under);

        page.addView(button(activity, arabic ? "جرّب تاني" : "Try again", true, again), wide(activity, 20));
        return page;
    }

    private static void sheet(Activity activity, String details, boolean arabic) {
        Dialog dialog = new Dialog(activity);
        dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        LinearLayout sheet = column(activity);
        int side = dp(activity, 20);
        sheet.setPadding(side, side, side, side);
        GradientDrawable paper = new GradientDrawable();
        paper.setColor(WHITE);
        float r = dp(activity, 24);
        paper.setCornerRadii(new float[]{r, r, r, r, 0, 0, 0, 0});
        sheet.setBackground(paper);
        sheet.addView(title(activity, arabic ? "إيه اللي حصل" : "What went wrong", 20), wrap());
        TextView trace = new TextView(activity);
        trace.setText(details);
        trace.setTextSize(12);
        trace.setTextColor(INK);
        trace.setTypeface(Typeface.MONOSPACE);
        trace.setTextDirection(View.TEXT_DIRECTION_LTR);  // code reads left to right in Arabic too
        trace.setTextIsSelectable(true);
        int inside = dp(activity, 14);
        trace.setPadding(inside, inside, inside, inside);
        ScrollView well = new ScrollView(activity);
        well.setBackground(shape(WELL, dp(activity, 16)));
        well.addView(trace);
        LinearLayout.LayoutParams box = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(activity, 180));
        box.topMargin = dp(activity, 12);
        sheet.addView(well, box);
        sheet.addView(button(activity, arabic ? "ابعتهولنا" : "Send it to us", true,
                () -> CrashLog.send(activity, details)), wide(activity, 16));
        sheet.addView(button(activity, arabic ? "انسخ" : "Copy", false, () -> {
            ClipboardManager board = (ClipboardManager) activity.getSystemService(Context.CLIPBOARD_SERVICE);
            if (board != null) board.setPrimaryClip(ClipData.newPlainText("Lightning", details));
            dialog.dismiss();
        }), wide(activity, 4));
        dialog.setContentView(sheet);
        Window window = dialog.getWindow();
        if (window != null) {
            window.setGravity(Gravity.BOTTOM);
            window.setBackgroundDrawable(new ColorDrawable(0));
            window.setLayout(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        }
        try {
            dialog.show();
        } catch (RuntimeException closing) {
            // the window is closing: nothing to show it over
        }
    }

    private static boolean arabic(Activity activity) {
        return "ar".equals(activity.getResources().getConfiguration().getLocales().get(0).getLanguage());
    }

    private static int dp(Context context, int value) {
        return Math.round(value * context.getResources().getDisplayMetrics().density);
    }

    private static LinearLayout column(Context context) {
        LinearLayout column = new LinearLayout(context);
        column.setOrientation(LinearLayout.VERTICAL);
        return column;
    }

    private static TextView title(Context context, String text, int size) {
        TextView title = new TextView(context);
        title.setText(text);
        title.setTextSize(size);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        title.setTextColor(INK);
        return title;
    }

    private static Button button(Context context, String text, boolean primary, Runnable action) {
        Button button = new Button(context);
        button.setText(text);
        button.setAllCaps(false);
        button.setTextSize(16);
        button.setTypeface(Typeface.DEFAULT_BOLD);
        button.setTextColor(primary ? WHITE : INK);
        button.setStateListAnimator(null);
        GradientDrawable face = shape(primary ? NILE : WHITE, dp(context, 24));
        button.setBackground(new RippleDrawable(ColorStateList.valueOf(primary ? 0x33FFFFFF : 0x140D2233), face, null));
        button.setOnClickListener(tapped -> action.run());
        return button;
    }

    private static GradientDrawable shape(int color, int radius) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(color);
        shape.setCornerRadius(radius);
        return shape;
    }

    private static LinearLayout.LayoutParams wrap() {
        return new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
    }

    private static LinearLayout.LayoutParams wide(Context context, int above) {
        LinearLayout.LayoutParams wide = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(context, 48));
        wide.topMargin = dp(context, above);
        return wide;
    }
}
