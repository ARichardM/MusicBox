package cl.arichard.descargador.player;

import android.app.Application;
import android.content.Intent;
import android.media.AudioDeviceInfo;
import android.view.KeyEvent;
import android.view.SurfaceHolder;
import cl.arichard.descargador.model.Song;
import cl.arichard.descargador.service.MusicService;
import java.lang.reflect.Field;
import java.util.Collections;
import java.util.Map;
import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.android.controller.ServiceController;
import org.robolectric.annotation.Config;
import org.robolectric.shadows.ShadowApplication;
import org.robolectric.shadows.ShadowLooper;
import org.robolectric.shadows.ShadowService;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 33, application = Application.class)
public class MusicServiceTest {
    private static class FakeEngine implements PlaybackEngine {
        boolean playing = true;
        int position = 5_000;
        int duration = 180_000;
        @Override public void prepare(String source, Map<String, String> headers, boolean videoMode,
                                      boolean allowOffload, SurfaceHolder display, Callback callback) {}
        @Override public void play() { playing = true; }
        @Override public void pause() { playing = false; }
        @Override public void seekTo(int positionMs) { position = positionMs; }
        @Override public void setVolume(float volume) {}
        @Override public void setDisplay(SurfaceHolder holder) {}
        @Override public boolean isPlaying() { return playing; }
        @Override public int getCurrentPosition() { return position; }
        @Override public int getDuration() { return duration; }
        @Override public int getVideoWidth() { return 0; }
        @Override public int getVideoHeight() { return 0; }
        @Override public boolean isSleepingForOffload() { return false; }
        @Override public AudioDeviceInfo getRoutedDevice() { return null; }
        @Override public void release() { playing = false; }
    }

    private ServiceController<MusicService> controller;
    private PlayerManager pm;
    private Song song;
    private FakeEngine engine;

    private static void setField(Object target, String name, Object value) throws Exception {
        Field field = PlayerManager.class.getDeclaredField(name);
        field.setAccessible(true);
        field.set(target, value);
    }

    @Before
    public void setUp() throws Exception {
        Application app = RuntimeEnvironment.getApplication();
        app.getSharedPreferences("player", 0).edit().clear().putBoolean("autoplay", false).commit();
        pm = PlayerManager.getInstance();
        pm.init(app);
        song = new Song(0, "Test Track", "Test Artist", "Album", 180_000, "youtube:bgtest00001", "", 0);
        engine = new FakeEngine();
        setField(pm, "queue", new java.util.ArrayList<>(Collections.singletonList(song)));
        setField(pm, "originalQueue", new java.util.ArrayList<>(Collections.singletonList(song)));
        setField(pm, "currentIndex", 0);
        setField(pm, "currentSong", song);
        setField(pm, "activePlayer", engine);
        setField(pm, "prepared", true);
        setField(pm, "playWhenReady", true);

        controller = Robolectric.buildService(MusicService.class).create();
    }

    @After
    public void tearDown() {
        pm.stopAndRelease();
        if (controller != null) controller.destroy();
    }

    @Test
    public void pausingKeepsServiceInForegroundAndResumingUpdatesInPlace() {
        Application app = RuntimeEnvironment.getApplication();
        Intent startIntent = new Intent(app, MusicService.class)
                .setAction(MusicService.ACTION_UPDATE)
                .putExtra(MusicService.EXTRA_TITLE, song.getTitle())
                .putExtra(MusicService.EXTRA_ARTIST, song.getArtist())
                .putExtra(MusicService.EXTRA_IS_PLAYING, true);
        controller.withIntent(startIntent).startCommand(0, 1);

        assertTrue("MusicService should enter foreground when playing", MusicService.isInForeground());

        // Clear any recorded startService intents before pausing/resuming
        ShadowApplication shadowApp = Shadows.shadowOf(app);
        shadowApp.clearStartedServices();

        // Pause: service must STAY in foreground so Android does not kill it or drop MediaSession
        pm.pause();
        ShadowLooper.runUiThreadTasksIncludingDelayedTasks();
        assertTrue("MusicService must stay in foreground while paused", MusicService.isInForeground());
        assertNull("Paused update should happen in-place without calling startForegroundService",
                shadowApp.getNextStartedService());

        // Resume in background: must update in-place without calling startForegroundService
        pm.play();
        ShadowLooper.runUiThreadTasksIncludingDelayedTasks();
        assertTrue("MusicService must remain in foreground after resume", MusicService.isInForeground());
        assertNull("Resume while already in foreground must not call startForegroundService",
                shadowApp.getNextStartedService());
    }

    @Test
    public void onTaskRemovedKeepsPlayingWhenActiveAndStopsWhenPaused() {
        Application app = RuntimeEnvironment.getApplication();
        Intent startIntent = new Intent(app, MusicService.class)
                .setAction(MusicService.ACTION_UPDATE)
                .putExtra(MusicService.EXTRA_TITLE, song.getTitle())
                .putExtra(MusicService.EXTRA_ARTIST, song.getArtist())
                .putExtra(MusicService.EXTRA_IS_PLAYING, true);
        controller.withIntent(startIntent).startCommand(0, 1);
        MusicService service = controller.get();
        ShadowService shadowService = Shadows.shadowOf(service);

        // Swiping app from Recents while playing must keep music playing in background
        service.onTaskRemoved(new Intent());
        assertTrue("Playing track must stay playing after task removed", pm.isPlaying());
        assertTrue("MusicService must remain in foreground after task removed while playing",
                MusicService.isInForeground());
        assertFalse("MusicService must not stop itself when task removed while playing",
                shadowService.isStoppedBySelf());

        // Swiping app from Recents while paused must stop cleanly
        pm.pause();
        ShadowLooper.runUiThreadTasksIncludingDelayedTasks();
        service.onTaskRemoved(new Intent());
        assertFalse("MusicService must exit foreground when task removed while paused",
                MusicService.isInForeground());
        assertTrue("MusicService must stop itself when task removed while paused",
                shadowService.isStoppedBySelf());
    }

    @Test
    public void actionStopExitsForegroundAndStopsService() {
        Application app = RuntimeEnvironment.getApplication();
        Intent startIntent = new Intent(app, MusicService.class)
                .setAction(MusicService.ACTION_UPDATE)
                .putExtra(MusicService.EXTRA_TITLE, song.getTitle())
                .putExtra(MusicService.EXTRA_ARTIST, song.getArtist())
                .putExtra(MusicService.EXTRA_IS_PLAYING, true);
        controller.withIntent(startIntent).startCommand(0, 1);
        MusicService service = controller.get();
        ShadowService shadowService = Shadows.shadowOf(service);

        Intent stopIntent = new Intent(app, MusicService.class).setAction(MusicService.ACTION_STOP);
        controller.withIntent(stopIntent).startCommand(0, 2);

        assertFalse("ACTION_STOP must pause playback", pm.isPlaying());
        assertFalse("ACTION_STOP must exit foreground", MusicService.isInForeground());
        assertTrue("ACTION_STOP must stop service", shadowService.isStoppedBySelf());
    }

    @Test
    public void mediaButtonIntentEntersForegroundSafely() {
        Application app = RuntimeEnvironment.getApplication();
        Intent mediaButton = new Intent(Intent.ACTION_MEDIA_BUTTON)
                .putExtra(Intent.EXTRA_KEY_EVENT, new KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_MEDIA_PLAY));
        controller.withIntent(mediaButton).startCommand(0, 1);

        assertTrue("ACTION_MEDIA_BUTTON must enter foreground to satisfy Android O+ contract",
                MusicService.isInForeground());
    }

    @Test
    public void audioFocusLossClearsFocusFlagAndAllowsCleanResume() throws Exception {
        Application app = RuntimeEnvironment.getApplication();
        Intent startIntent = new Intent(app, MusicService.class)
                .setAction(MusicService.ACTION_UPDATE)
                .putExtra(MusicService.EXTRA_TITLE, song.getTitle())
                .putExtra(MusicService.EXTRA_ARTIST, song.getArtist())
                .putExtra(MusicService.EXTRA_IS_PLAYING, true);
        controller.withIntent(startIntent).startCommand(0, 1);

        setField(pm, "hasAudioFocus", true);
        Field listenerField = PlayerManager.class.getDeclaredField("audioFocusListener");
        listenerField.setAccessible(true);
        android.media.AudioManager.OnAudioFocusChangeListener focusListener =
                (android.media.AudioManager.OnAudioFocusChangeListener) listenerField.get(pm);

        focusListener.onAudioFocusChange(android.media.AudioManager.AUDIOFOCUS_LOSS);
        ShadowLooper.runUiThreadTasksIncludingDelayedTasks();

        Field hasFocusField = PlayerManager.class.getDeclaredField("hasAudioFocus");
        hasFocusField.setAccessible(true);
        assertFalse("AUDIOFOCUS_LOSS must pause playback", pm.isPlaying());
        assertFalse("AUDIOFOCUS_LOSS must clear hasAudioFocus so next play() re-requests focus",
                hasFocusField.getBoolean(pm));
        assertTrue("MusicService must stay in foreground after AUDIOFOCUS_LOSS so user can resume",
                MusicService.isInForeground());

        pm.play();
        ShadowLooper.runUiThreadTasksIncludingDelayedTasks();
        assertTrue("play() after AUDIOFOCUS_LOSS must resume playback", pm.isPlaying());
        assertTrue("play() after AUDIOFOCUS_LOSS must re-acquire audio focus",
                hasFocusField.getBoolean(pm));
    }

    @Test
    public void multiLayerFallbackRotatesFastClientsThenYtDlpClients() throws Exception {
        setField(pm, "online", true);
        setField(pm, "currentOnlineVideoId", "fKopy74weus");
        setField(pm, "playbackRecoveryAttempts", 0);
        Field cooldownsField = PlayerManager.class.getDeclaredField("fastClientCooldowns");
        cooldownsField.setAccessible(true);
        @SuppressWarnings("unchecked")
        java.util.Map<String, Long> cooldowns = (java.util.Map<String, Long>) cooldownsField.get(pm);
        cooldowns.clear();
        Field failedField = PlayerManager.class.getDeclaredField("failedClientsForTrack");
        failedField.setAccessible(true);
        @SuppressWarnings("unchecked")
        java.util.Set<String> failedForTrack = (java.util.Set<String>) failedField.get(pm);
        failedForTrack.clear();

        // 1. VISIONOS fails -> enters cooldown and rotates preferredFastClient to ANDROID_VR
        setField(pm, "currentStreamFromFastInnertube", true);
        setField(pm, "currentStreamClient", cl.arichard.descargador.util.YoutubeApi.FAST_CLIENT_VISIONOS);
        pm.fail(new RuntimeException("Response code: 403"));

        assertTrue("VISIONOS must enter cooldown after 403",
                cooldowns.getOrDefault(cl.arichard.descargador.util.YoutubeApi.FAST_CLIENT_VISIONOS, 0L)
                        > android.os.SystemClock.elapsedRealtime());
        assertEquals("ANDROID_VR should be next fast fallback when VISIONOS fails",
                java.util.Collections.singletonList(cl.arichard.descargador.util.YoutubeApi.FAST_CLIENT_ANDROID_VR),
                PlayerManager.fastClientOrder(cl.arichard.descargador.util.YoutubeApi.FAST_CLIENT_ANDROID_VR, failedForTrack));
        assertTrue("Service must remain foreground during fallback recovery", pm.shouldKeepServiceForeground());

        // 2. ANDROID_VR also fails -> both fast clients excluded, falls back to yt-dlp
        setField(pm, "currentStreamFromFastInnertube", true);
        setField(pm, "currentStreamClient", cl.arichard.descargador.util.YoutubeApi.FAST_CLIENT_ANDROID_VR);
        pm.fail(new RuntimeException("Response code: 403"));
        assertTrue("Both fast clients must be excluded once both failed",
                PlayerManager.fastClientOrder(cl.arichard.descargador.util.YoutubeApi.FAST_CLIENT_VISIONOS, failedForTrack).isEmpty());

        // 3. yt-dlp default client "" fails -> rotates to "android" and excludes "" first
        Field prefAudioField = PlayerManager.class.getDeclaredField("preferredAudioClient");
        prefAudioField.setAccessible(true);
        prefAudioField.set(null, "");
        setField(pm, "currentStreamFromFastInnertube", false);
        setField(pm, "currentStreamClient", "");
        pm.fail(new RuntimeException("Response code: 403"));

        assertEquals("preferredAudioClient must rotate away from failing default client",
                "android", prefAudioField.get(null));
        String[] rotated = PlayerManager.clientOrder(false, (String) prefAudioField.get(null), failedForTrack);
        assertEquals("Next yt-dlp attempt must try android first", "android", rotated[0]);
        assertEquals("Failed default client must be deferred to last resort", "", rotated[rotated.length - 1]);
    }
}
