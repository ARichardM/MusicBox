package cl.arichard.descargador.util;

import android.content.Context;
import android.graphics.Rect;
import android.os.Build;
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
    private float downX, downY, startTranslationY;
    private long downTime;
    private int activePointerId = MotionEvent.INVALID_POINTER_ID;
    private boolean eligibleVertical, eligibleHorizontal, dragging, rejected, dismissing;
    private int axis;
    private final int slop;
    private VelocityTracker velocityTracker;
    private View dismissTarget;
    private Runnable dismiss, next, previous;

    public PlayerDismissLayout(Context context, AttributeSet attrs) {
        super(context, attrs);
        slop = ViewConfiguration.get(context).getScaledTouchSlop();
    }

    public void setDismissAction(Runnable action) { dismiss = action; }

    /** Vista que se desplaza al arrastrar hacia abajo (por defecto este layout; en el reproductor, el CoordinatorLayout). */
    public void setDismissTarget(View target) { dismissTarget = target; }

    public void setTrackActions(Runnable nextAction, Runnable previousAction) {
        next = nextAction;
        previous = previousAction;
    }

    private View targetView() {
        return dismissTarget != null ? dismissTarget : this;
    }

    private boolean isInside(View view, float rawX, float rawY) {
        if (view == null || view.getVisibility() != View.VISIBLE) return false;
        Rect rect = new Rect();
        return view.getGlobalVisibleRect(rect) && rect.contains((int) rawX, (int) rawY);
    }

    private boolean isInsideSeekBar(View view, float rawX, float rawY) {
        if (view == null || view.getVisibility() != View.VISIBLE) return false;
        if (view instanceof SeekBar || view.getId() == R.id.seekBar) return isInside(view, rawX, rawY);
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

    private float rawXFor(MotionEvent event, int pointerIndex) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) return event.getRawX(pointerIndex);
        return event.getX(pointerIndex) + (event.getRawX() - event.getX(0));
    }

    private float rawYFor(MotionEvent event, int pointerIndex) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) return event.getRawY(pointerIndex);
        return event.getY(pointerIndex) + (event.getRawY() - event.getY(0));
    }

    /** Alimenta VelocityTracker en coordenadas puras de pantalla sin que la traslación de la vista ni ACTION_UP lo distorsionen. */
    private void trackVelocity(MotionEvent event, float rawX, float rawY) {
        if (velocityTracker == null) velocityTracker = VelocityTracker.obtain();
        MotionEvent sample = MotionEvent.obtain(event.getDownTime(), event.getEventTime(),
                MotionEvent.ACTION_MOVE, rawX, rawY, 0);
        velocityTracker.addMovement(sample);
        sample.recycle();
    }

    private void releaseVelocity() {
        if (velocityTracker != null) {
            velocityTracker.recycle();
            velocityTracker = null;
        }
    }

    private void begin(MotionEvent event) {
        if (dismissing) return;
        View target = targetView();
        target.animate().cancel();
        View artwork = findViewById(R.id.playerArtworkArea);
        if (artwork != null) artwork.animate().cancel();
        activePointerId = event.getPointerId(0);
        downX = rawXFor(event, 0);
        downY = rawYFor(event, 0);
        downTime = event.getEventTime();
        startTranslationY = Math.max(0f, target.getTranslationY());
        dragging = false;
        rejected = false;
        axis = 0;
        releaseVelocity();
        trackVelocity(event, downX, downY);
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

    private boolean claim(float rawX, float rawY) {
        if (dismissing || (!eligibleVertical && !eligibleHorizontal) || rejected) return false;
        float dx = rawX - downX, dy = rawY - downY;
        if (!dragging) {
            if (eligibleVertical && dy > slop && dy >= Math.abs(dx)) {
                axis = 2;
                dragging = true;
            } else if (eligibleHorizontal && Math.abs(dx) > slop * 1.4f && Math.abs(dx) > Math.abs(dy) * 1.35f) {
                axis = 1;
                dragging = true;
            } else if (dy < -slop * 2 || (!eligibleHorizontal && Math.abs(dx) > slop * 2 && Math.abs(dx) > Math.abs(dy) * 1.4f)) {
                rejected = true;
                return false;
            }
            if (dragging && getParent() != null) getParent().requestDisallowInterceptTouchEvent(true);
        }
        return dragging;
    }

    static boolean shouldDismiss(float dy, float startTranslationY, float vy, long elapsedMs, float density, int heightPx) {
        if (vy < -220f * density) return false;
        float totalPull = Math.max(0f, startTranslationY) + Math.max(0f, dy);
        float distanceThreshold = Math.min(80f * density, Math.max(56f * density, Math.max(1, heightPx) * 0.11f));
        if (totalPull >= distanceThreshold) return true;
        float shortFlickSpeed = (dy > 0f && elapsedMs <= 280L) ? (dy * 1000f / Math.max(16L, elapsedMs)) : 0f;
        float effectiveVy = Math.max(vy, shortFlickSpeed);
        return dy >= 28f * density && effectiveVy >= 380f * density;
    }

    private boolean finishGesture(MotionEvent event, float rawX, float rawY) {
        float dx = rawX - downX;
        float dy = rawY - downY;
        long elapsedMs = Math.max(1L, event.getEventTime() - downTime);
        float density = getResources().getDisplayMetrics().density;
        float vx = 0f, vy = 0f;
        if (velocityTracker != null) {
            velocityTracker.computeCurrentVelocity(1000);
            vx = Math.abs(velocityTracker.getXVelocity());
            vy = velocityTracker.getYVelocity();
        }
        releaseVelocity();
        View target = targetView();
        boolean close = dragging && !rejected && axis == 2
                && shouldDismiss(dy, startTranslationY, vy, elapsedMs, density, target.getHeight());
        boolean changeTrack = dragging && !rejected && axis == 1 && (Math.abs(dx) > 64f * density
                || (Math.abs(dx) > 32f * density && vx > 650f * density));
        boolean handled = dragging || eligibleVertical || eligibleHorizontal;
        dragging = false;
        eligibleVertical = false;
        eligibleHorizontal = false;
        axis = 0;
        activePointerId = MotionEvent.INVALID_POINTER_ID;
        startTranslationY = 0f;
        if (getParent() != null) getParent().requestDisallowInterceptTouchEvent(false);
        if (close && dismiss != null) {
            dismissing = true;
            dismiss.run();
        } else {
            reset();
            if (changeTrack) {
                performHapticFeedback(android.view.HapticFeedbackConstants.VIRTUAL_KEY);
                Runnable action = dx < 0 ? next : previous;
                if (action != null) action.run();
            }
        }
        return handled;
    }

    @Override public boolean onInterceptTouchEvent(MotionEvent event) {
        if (dismissing) return true;
        int action = event.getActionMasked();
        if (action == MotionEvent.ACTION_DOWN) {
            begin(event);
        } else if (action == MotionEvent.ACTION_MOVE) {
            int idx = activePointerId == MotionEvent.INVALID_POINTER_ID ? 0 : event.findPointerIndex(activePointerId);
            if (idx >= 0) {
                float rawX = rawXFor(event, idx), rawY = rawYFor(event, idx);
                trackVelocity(event, rawX, rawY);
                return claim(rawX, rawY);
            }
        } else if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) {
            releaseVelocity();
            activePointerId = MotionEvent.INVALID_POINTER_ID;
            if (targetView().getTranslationY() > 0f && !dismissing) reset();
        }
        return false;
    }

    @Override public boolean onTouchEvent(MotionEvent event) {
        if (dismissing) return true;
        int action = event.getActionMasked();
        switch (action) {
            case MotionEvent.ACTION_DOWN:
                begin(event);
                return eligibleVertical || eligibleHorizontal || super.onTouchEvent(event);
            case MotionEvent.ACTION_POINTER_DOWN:
                // Ignora toques accidentales de palma en bordes curvos mientras se desliza el reproductor.
                return dragging || eligibleVertical || eligibleHorizontal;
            case MotionEvent.ACTION_MOVE: {
                int idx = activePointerId == MotionEvent.INVALID_POINTER_ID ? 0 : event.findPointerIndex(activePointerId);
                if (idx < 0) return dragging || eligibleVertical || eligibleHorizontal;
                float rawX = rawXFor(event, idx), rawY = rawYFor(event, idx);
                trackVelocity(event, rawX, rawY);
                if (claim(rawX, rawY)) {
                    if (axis == 1) {
                        View artwork = findViewById(R.id.playerArtworkArea);
                        if (artwork != null) {
                            float dx = rawX - downX;
                            artwork.setTranslationX(dx * .72f);
                            artwork.setAlpha(1f - Math.min(.45f, Math.abs(dx) / Math.max(1, getWidth())));
                        }
                    } else {
                        View target = targetView();
                        float pull = startTranslationY + Math.max(0f, rawY - downY) * .92f;
                        target.setTranslationY(pull);
                    }
                }
                return dragging || eligibleVertical || eligibleHorizontal;
            }
            case MotionEvent.ACTION_POINTER_UP: {
                int liftedIndex = event.getActionIndex();
                int liftedId = event.getPointerId(liftedIndex);
                if (liftedId == activePointerId) {
                    return finishGesture(event, rawXFor(event, liftedIndex), rawYFor(event, liftedIndex));
                }
                return dragging || eligibleVertical || eligibleHorizontal;
            }
            case MotionEvent.ACTION_UP: {
                int idx = activePointerId == MotionEvent.INVALID_POINTER_ID ? 0 : event.findPointerIndex(activePointerId);
                if (idx < 0) idx = 0;
                return finishGesture(event, rawXFor(event, idx), rawYFor(event, idx));
            }
            case MotionEvent.ACTION_CANCEL:
                eligibleVertical = false;
                eligibleHorizontal = false;
                rejected = true;
                dragging = false;
                axis = 0;
                activePointerId = MotionEvent.INVALID_POINTER_ID;
                startTranslationY = 0f;
                releaseVelocity();
                if (getParent() != null) getParent().requestDisallowInterceptTouchEvent(false);
                reset();
                return true;
        }
        return super.onTouchEvent(event);
    }

    private void reset() {
        View target = targetView();
        target.animate().translationY(0f).alpha(1f).setDuration(180).start();
        View artwork = findViewById(R.id.playerArtworkArea);
        if (artwork != null) artwork.animate().translationX(0f).alpha(1f).setDuration(180).start();
    }
}
