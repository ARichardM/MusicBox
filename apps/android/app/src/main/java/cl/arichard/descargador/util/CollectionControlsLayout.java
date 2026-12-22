package cl.arichard.descargador.util;

import android.content.Context;
import android.util.AttributeSet;
import android.view.MotionEvent;
import android.widget.LinearLayout;

/** Mide los controles a tamaño natural y recorta su altura visible durante el desplazamiento. */
public final class CollectionControlsLayout extends LinearLayout {
    private float reveal = 1f;

    public CollectionControlsLayout(Context context, AttributeSet attrs) {
        super(context, attrs);
    }

    public float getReveal() {
        return reveal;
    }

    public void setReveal(float value) {
        if (reveal == value) return;
        reveal = value;
        setAlpha(value);
        requestLayout();
    }

    public void setControlsInteractive(boolean interactive) {
        setImportantForAccessibility(interactive ? IMPORTANT_FOR_ACCESSIBILITY_AUTO
                : IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
        setDescendantFocusability(interactive ? FOCUS_AFTER_DESCENDANTS : FOCUS_BLOCK_DESCENDANTS);
    }

    @Override protected void onMeasure(int widthMeasureSpec, int heightMeasureSpec) {
        super.onMeasure(widthMeasureSpec, heightMeasureSpec);
        setMeasuredDimension(getMeasuredWidthAndState(),
                Math.round(getMeasuredHeight() * reveal) | (getMeasuredHeightAndState() & MEASURED_STATE_MASK));
    }

    @Override public boolean onInterceptTouchEvent(MotionEvent event) {
        return reveal < 1f || super.onInterceptTouchEvent(event);
    }
}
