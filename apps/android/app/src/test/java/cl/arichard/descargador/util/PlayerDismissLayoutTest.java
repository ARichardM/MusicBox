package cl.arichard.descargador.util;

import android.app.Activity;
import android.app.Application;
import android.os.Looper;
import android.view.MotionEvent;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.SeekBar;
import cl.arichard.descargador.R;
import java.time.Duration;
import java.util.concurrent.atomic.AtomicBoolean;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.Config;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 33, application = Application.class)
public class PlayerDismissLayoutTest {

    @Test
    public void onlyDownwardArtworkDragDismissesAndCancellationNeverDismisses() {
        ActivityController<Activity> controller = Robolectric.buildActivity(Activity.class).setup().visible();
        PlayerDismissLayout root = new PlayerDismissLayout(controller.get(), null);
        root.setOrientation(android.widget.LinearLayout.VERTICAL);
        FrameLayout art = new FrameLayout(controller.get()); art.setId(R.id.playerArtworkArea);
        SeekBar seek = new SeekBar(controller.get());
        root.addView(art, new android.widget.LinearLayout.LayoutParams(800, 300));
        root.addView(seek, new android.widget.LinearLayout.LayoutParams(800, 100));
        controller.get().setContentView(root);
        root.layout(0, 0, 800, 500); art.layout(0, 0, 800, 300); seek.layout(0, 300, 800, 400);
        int[] closed = {0}; root.setDismissAction(() -> closed[0]++);
        drag(root, 50, 50, 300, 250, MotionEvent.ACTION_UP); assertEquals(0, closed[0]);
        drag(root, 150, 350, 150, 490, MotionEvent.ACTION_UP); assertEquals(0, closed[0]);
        drag(root, 150, 50, 150, 290, MotionEvent.ACTION_CANCEL); assertEquals(0, closed[0]);
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(200));
        root.layout(0, 0, 800, 500); art.layout(0, 0, 800, 300);
        drag(root, 150, 50, 150, 290, MotionEvent.ACTION_UP); assertEquals(1, closed[0]);
        controller.pause().stop().destroy();
    }

    private void drag(View view, float x1, float y1, float x2, float y2, int end) {
        long now = android.os.SystemClock.uptimeMillis(); int step = 0;
        for (int action : new int[]{MotionEvent.ACTION_DOWN, MotionEvent.ACTION_MOVE, end}) {
            MotionEvent event = MotionEvent.obtain(now, now + step++ * 100, action,
                    action == MotionEvent.ACTION_DOWN ? x1 : x2, action == MotionEvent.ACTION_DOWN ? y1 : y2, 0);
            view.dispatchTouchEvent(event); event.recycle();
        }
    }

    private PlayerDismissLayout createMeasuredLayout(FrameLayout parent) {
        Application app = RuntimeEnvironment.getApplication();
        PlayerDismissLayout layout = new PlayerDismissLayout(app, null);
        parent.addView(layout, new FrameLayout.LayoutParams(1080, 2200));
        parent.measure(
                View.MeasureSpec.makeMeasureSpec(1080, View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(2200, View.MeasureSpec.EXACTLY));
        parent.layout(0, 0, 1080, 2200);
        layout.setDismissTarget(parent);
        return layout;
    }

    @Test
    public void quickDownwardFlickWithStationaryUpDismissesWithoutBouncing() {
        FrameLayout parent = new FrameLayout(RuntimeEnvironment.getApplication());
        PlayerDismissLayout layout = createMeasuredLayout(parent);
        AtomicBoolean dismissed = new AtomicBoolean(false);
        layout.setDismissAction(() -> dismissed.set(true));

        long down = 1000L;
        // 50dp flick down (~50px at density 1.0 in Robolectric) followed by stationary ACTION_UP 15ms later
        MotionEvent eDown = MotionEvent.obtain(down, down, MotionEvent.ACTION_DOWN, 540f, 500f, 0);
        layout.dispatchTouchEvent(eDown);
        MotionEvent eMove1 = MotionEvent.obtain(down, down + 25, MotionEvent.ACTION_MOVE, 540f, 525f, 0);
        layout.dispatchTouchEvent(eMove1);
        MotionEvent eMove2 = MotionEvent.obtain(down, down + 55, MotionEvent.ACTION_MOVE, 540f, 560f, 0);
        layout.dispatchTouchEvent(eMove2);
        // Stationary lift-off (same Y, 20ms later) that previously poisoned VelocityTracker
        MotionEvent eUp = MotionEvent.obtain(down, down + 75, MotionEvent.ACTION_UP, 540f, 560f, 0);
        layout.dispatchTouchEvent(eUp);

        assertTrue("Quick downward flick with stationary ACTION_UP must dismiss", dismissed.get());
        eDown.recycle(); eMove1.recycle(); eMove2.recycle(); eUp.recycle();
    }

    @Test
    public void slowModerateDragDownDismissesWithoutBouncing() {
        FrameLayout parent = new FrameLayout(RuntimeEnvironment.getApplication());
        PlayerDismissLayout layout = createMeasuredLayout(parent);
        AtomicBoolean dismissed = new AtomicBoolean(false);
        layout.setDismissAction(() -> dismissed.set(true));

        long down = 2000L;
        MotionEvent eDown = MotionEvent.obtain(down, down, MotionEvent.ACTION_DOWN, 540f, 400f, 0);
        layout.dispatchTouchEvent(eDown);
        MotionEvent eMove1 = MotionEvent.obtain(down, down + 150, MotionEvent.ACTION_MOVE, 550f, 445f, 0);
        layout.dispatchTouchEvent(eMove1);
        MotionEvent eMove2 = MotionEvent.obtain(down, down + 350, MotionEvent.ACTION_MOVE, 560f, 488f, 0);
        layout.dispatchTouchEvent(eMove2);
        MotionEvent eUp = MotionEvent.obtain(down, down + 450, MotionEvent.ACTION_UP, 560f, 488f, 0);
        layout.dispatchTouchEvent(eUp);

        assertTrue("Slow drag past 80dp must dismiss instead of bouncing back", dismissed.get());
        eDown.recycle(); eMove1.recycle(); eMove2.recycle(); eUp.recycle();
    }

    @Test
    public void straySecondPointerDuringDragDoesNotCancelDismiss() {
        FrameLayout parent = new FrameLayout(RuntimeEnvironment.getApplication());
        PlayerDismissLayout layout = createMeasuredLayout(parent);
        AtomicBoolean dismissed = new AtomicBoolean(false);
        layout.setDismissAction(() -> dismissed.set(true));

        long down = 3000L;
        MotionEvent eDown = MotionEvent.obtain(down, down, MotionEvent.ACTION_DOWN, 540f, 400f, 0);
        layout.dispatchTouchEvent(eDown);
        MotionEvent eMove1 = MotionEvent.obtain(down, down + 30, MotionEvent.ACTION_MOVE, 540f, 450f, 0);
        layout.dispatchTouchEvent(eMove1);

        // Simulate curved-edge palm touch (ACTION_POINTER_DOWN with pointerId=1)
        MotionEvent.PointerProperties[] props = {new MotionEvent.PointerProperties(), new MotionEvent.PointerProperties()};
        props[0].id = 0; props[0].toolType = MotionEvent.TOOL_TYPE_FINGER;
        props[1].id = 1; props[1].toolType = MotionEvent.TOOL_TYPE_FINGER;
        MotionEvent.PointerCoords[] coords = {new MotionEvent.PointerCoords(), new MotionEvent.PointerCoords()};
        coords[0].x = 540f; coords[0].y = 480f;
        coords[1].x = 1075f; coords[1].y = 900f;
        MotionEvent ePtrDown = MotionEvent.obtain(down, down + 50,
                MotionEvent.ACTION_POINTER_DOWN | (1 << MotionEvent.ACTION_POINTER_INDEX_SHIFT),
                2, props, coords, 0, 0, 1f, 1f, 0, 0, 0, 0);
        layout.dispatchTouchEvent(ePtrDown);

        coords[0].y = 520f;
        MotionEvent eMove2 = MotionEvent.obtain(down, down + 70, MotionEvent.ACTION_MOVE,
                2, props, coords, 0, 0, 1f, 1f, 0, 0, 0, 0);
        layout.dispatchTouchEvent(eMove2);

        // Active finger (pointer 0) lifts while palm still touches edge
        MotionEvent ePtrUp = MotionEvent.obtain(down, down + 90,
                MotionEvent.ACTION_POINTER_UP | (0 << MotionEvent.ACTION_POINTER_INDEX_SHIFT),
                2, props, coords, 0, 0, 1f, 1f, 0, 0, 0, 0);
        layout.dispatchTouchEvent(ePtrUp);

        assertTrue("Curved-edge second pointer must not abort an active dismiss drag", dismissed.get());
        eDown.recycle(); eMove1.recycle(); ePtrDown.recycle(); eMove2.recycle(); ePtrUp.recycle();
    }

    @Test
    public void pullingBackUpCancelsDismiss() {
        assertFalse("Strong upward reversal must cancel dismiss",
                PlayerDismissLayout.shouldDismiss(100f, 0f, -350f, 200L, 1f, 2200));
        assertFalse("Tiny 15dp bump must not dismiss",
                PlayerDismissLayout.shouldDismiss(15f, 0f, 100f, 200L, 1f, 2200));
    }
}
