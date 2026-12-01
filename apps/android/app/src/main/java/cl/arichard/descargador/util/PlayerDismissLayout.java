package cl.arichard.descargador.util;

import android.content.Context;
import android.graphics.Rect;
import android.util.AttributeSet;
import android.view.MotionEvent;
import android.view.VelocityTracker;
import android.view.View;
import android.view.ViewConfiguration;
import android.view.ViewGroup;
import android.widget.LinearLayout;
import android.widget.SeekBar;
import cl.arichard.descargador.R;

/** Handles vertical dismiss and horizontal track changes. */
public class PlayerDismissLayout extends LinearLayout {
    private float downX, downY;
    private boolean eligibleVertical, eligibleHorizontal, dragging, rejected;
    private int axis;
    private final int slop;
    private VelocityTracker velocityTracker;
    private Runnable dismiss, next, previous;

    public PlayerDismissLayout(Context context, AttributeSet attrs) {
        super(context, attrs); slop = ViewConfiguration.get(context).getScaledTouchSlop();
    }
    public void setDismissAction(Runnable action) { dismiss = action; }
    public void setTrackActions(Runnable nextAction, Runnable previousAction) {
        next = nextAction;
        previous = previousAction;
    }

    private boolean isInside(View view, float rawX, float rawY) {
        if (view == null || view.getVisibility() != View.VISIBLE) return false;
        Rect rect = new Rect();
        return view.getGlobalVisibleRect(rect) && rect.contains((int) rawX, (int) rawY);
    }

    private boolean isInsideSeekBar(View view, float rawX, float rawY) {
        if (view == null || view.getVisibility() != View.VISIBLE) return false;
        if (view instanceof SeekBar) return isInside(view, rawX, rawY);
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int i = 0; i < group.getChildCount(); i++) {
                if (isInsideSeekBar(group.getChildAt(i), rawX, rawY)) return true;
            }
        }
        return false;
    }

    private boolean canScrollUpAt(View view, float rawX, float rawY) {
        if (view == null || !isInside(view, rawX, rawY)) return false;
        if (view.canScrollVertically(-1)) return true;
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int i = 0; i < group.getChildCount(); i++) {
                if (canScrollUpAt(group.getChildAt(i), rawX, rawY)) return true;
            }
        }
        return false;
    }

    private void trackVelocity(MotionEvent event) {
        if (velocityTracker == null) velocityTracker = VelocityTracker.obtain();
        MotionEvent copy = MotionEvent.obtain(event);
        copy.setLocation(event.getRawX(), event.getRawY());
        velocityTracker.addMovement(copy);
        copy.recycle();
    }

    private void releaseVelocity() {
        if (velocityTracker != null) {
            velocityTracker.recycle();
            velocityTracker = null;
        }
    }

    private void begin(MotionEvent event) {
        animate().cancel();
        View artwork = findViewById(R.id.playerArtworkArea);
        if (artwork != null) artwork.animate().cancel();
        downX = event.getRawX(); downY = event.getRawY();
        dragging = false; rejected = false; axis = 0;
        releaseVelocity();
        trackVelocity(event);
        if (isInsideSeekBar(this, downX, downY)) {
            eligibleVertical = false;
            eligibleHorizontal = false;
            return;
        }
        View lyrics = findViewById(R.id.containerLyrics);
        boolean inLyrics = isInside(lyrics, downX, downY);
        eligibleVertical = !inLyrics || !canScrollUpAt(lyrics, downX, downY);
        eligibleHorizontal = !inLyrics && isInside(artwork, downX, downY);
    }

    private boolean claim(MotionEvent event) {
        if ((!eligibleVertical && !eligibleHorizontal) || rejected) return false;
        if (event.getPointerCount() != 1) { rejected = true; reset(); return false; }
        float dx = event.getRawX() - downX, dy = event.getRawY() - downY;
        if (!dragging) {
            if (eligibleVertical && dy > slop && dy > Math.abs(dx) * 1.1f) {
                axis = 2;
                dragging = true;
            } else if (eligibleHorizontal && Math.abs(dx) > slop * 1.5f && Math.abs(dx) > Math.abs(dy) * 1.35f) {
                axis = 1;
                dragging = true;
            } else if (dy < -slop * 2 || (!eligibleHorizontal && Math.abs(dx) > slop * 2 && Math.abs(dx) > Math.abs(dy) * 1.3f)) {
                rejected = true;
                return false;
            }
            if (dragging && getParent() != null) getParent().requestDisallowInterceptTouchEvent(true);
        }
        return dragging;
    }

    @Override public boolean onInterceptTouchEvent(MotionEvent event) {
        int action = event.getActionMasked();
        if (action == MotionEvent.ACTION_DOWN) begin(event);
        else if (action == MotionEvent.ACTION_MOVE) {
            trackVelocity(event);
            return claim(event);
        } else if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) {
            releaseVelocity();
        }
        return false;
    }

    @Override public boolean onTouchEvent(MotionEvent event) {
        switch (event.getActionMasked()) {
            case MotionEvent.ACTION_DOWN:
                begin(event);
                return eligibleVertical || eligibleHorizontal || super.onTouchEvent(event);
            case MotionEvent.ACTION_MOVE:
                trackVelocity(event);
                if (claim(event)) {
                    if (axis == 1) {
                        View artwork = findViewById(R.id.playerArtworkArea);
                        if (artwork != null) {
                            float dx = event.getRawX() - downX;
                            artwork.setTranslationX(dx * .72f);
                            artwork.setAlpha(1f - Math.min(.45f, Math.abs(dx) / Math.max(1, getWidth())));
                        }
                    } else {
                        float dy = Math.max(0, event.getRawY() - downY);
                        setTranslationY(dy * .85f);
                        setAlpha(1f - Math.min(.35f, dy / Math.max(1, getHeight())));
                    }
                }
                return eligibleVertical || eligibleHorizontal;
            case MotionEvent.ACTION_UP:
                trackVelocity(event);
                float dx = event.getRawX() - downX;
                float dy = event.getRawY() - downY;
                float density = getResources().getDisplayMetrics().density;
                float vx = 0f, vy = 0f;
                if (velocityTracker != null) {
                    velocityTracker.computeCurrentVelocity(1000);
                    vx = Math.abs(velocityTracker.getXVelocity());
                    vy = velocityTracker.getYVelocity();
                }
                releaseVelocity();
                boolean close = dragging && !rejected && axis == 2 && (dy > 96 * density
                        || (dy > 36 * density && vy > 650 * density));
                boolean changeTrack = dragging && !rejected && axis == 1 && (Math.abs(dx) > 64 * density
                        || (Math.abs(dx) > 32 * density && vx > 700 * density));
                boolean handled = eligibleVertical || eligibleHorizontal;
                dragging = false; eligibleVertical = false; eligibleHorizontal = false; axis = 0;
                if (getParent() != null) getParent().requestDisallowInterceptTouchEvent(false);
                if (close && dismiss != null) dismiss.run();
                else {
                    reset();
                    if (changeTrack) {
                        performHapticFeedback(android.view.HapticFeedbackConstants.VIRTUAL_KEY);
                        Runnable action = dx < 0 ? next : previous;
                        if (action != null) action.run();
                    }
                }
                return handled;
            case MotionEvent.ACTION_POINTER_DOWN:
            case MotionEvent.ACTION_CANCEL:
                eligibleVertical = false; eligibleHorizontal = false; rejected = true; dragging = false; axis = 0;
                releaseVelocity();
                if (getParent() != null) getParent().requestDisallowInterceptTouchEvent(false);
                reset();
                return true;
        }
        return super.onTouchEvent(event);
    }

    private void reset() {
        animate().translationY(0).alpha(1f).setDuration(180).start();
        View artwork = findViewById(R.id.playerArtworkArea);
        if (artwork != null) artwork.animate().translationX(0).alpha(1f).setDuration(180).start();
    }
}
