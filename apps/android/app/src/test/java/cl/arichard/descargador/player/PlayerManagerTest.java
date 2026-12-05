package cl.arichard.descargador.player;

import android.app.Application;
import android.content.Context;
import android.content.Intent;
import android.media.AudioManager;
import android.media.AudioDeviceInfo;
import android.os.Looper;
import cl.arichard.descargador.data.SearchHistoryManager;
import cl.arichard.descargador.model.Song;
import org.json.JSONArray;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.annotation.Config;
import org.robolectric.shadows.ShadowMediaPlayer;
import org.robolectric.shadows.util.DataSource;
import java.io.File;
import java.util.Arrays;
import java.time.Duration;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28, application = Application.class, qualifiers = "es")
public class PlayerManagerTest {
    private Context context;
    private PlayerManager player;
    private Song a, b, c;

    @Before public void setup() throws Exception {
        context = RuntimeEnvironment.getApplication();
        context.getSharedPreferences("player", 0).edit().clear().commit();
        context.getSharedPreferences("musicbox_discovery", 0).edit().clear().commit();
        a = local("a"); b = local("b"); c = local("c");
        JSONArray queue = new JSONArray();
        queue.put(a.toJson()); queue.put(b.toJson()); queue.put(c.toJson());
        context.getSharedPreferences("player", 0).edit().putString("queue", queue.toString())
                .putString("current", b.getPath()).putInt("position", 4200).putInt("duration", 20000).commit();
        player = new PlayerManager(); player.init(context);
    }
    private Song local(String name) throws Exception {
        File file = new File(context.getFilesDir(), name + ".mp3");
        file.createNewFile();
        ShadowMediaPlayer.addMediaInfo(DataSource.toDataSource(file.getAbsolutePath()), new ShadowMediaPlayer.MediaInfo(20000, 0));
        return new Song(0, name, "Artista", "Álbum", 20000, file.getAbsolutePath(), "Música", 0);
    }
    private void prepared() { Shadows.shadowOf(Looper.getMainLooper()).idle(); }

    @Test public void disconnectingBluetoothHeadphonesPausesImmediatelyAndNeverResumesOnSpeaker() throws Exception {
        player.togglePlayPause(); prepared();
        assertTrue(player.isPlaying());
        java.lang.reflect.Field route = PlayerManager.class.getDeclaredField("routedOutputId");
        route.setAccessible(true); route.setInt(player, 77);
        player.onAudioOutputRemoved(77, AudioDeviceInfo.TYPE_BLUETOOTH_A2DP, true);
        // Must pause immediately (0 ms speaker leak), not keep playing for 1 second.
        assertFalse(player.isPlaying());
        int pausedPosition = player.getCurrentPosition();
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(1100));
        assertFalse(player.isPlaying());
        assertEquals(pausedPosition, player.getCurrentPosition());
        assertEquals(3, player.getQueue().size());
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(500));
        assertEquals(pausedPosition, player.getCurrentPosition());
        assertFalse(player.isPlaying());
        player.play();
        assertTrue(player.isPlaying());
    }

    @Test public void bluetoothScoAddedOrPresentNeverResumesMusicAfterA2dpDisconnect() throws Exception {
        player.togglePlayPause(); prepared();
        assertTrue(player.isPlaying());
        java.lang.reflect.Field route = PlayerManager.class.getDeclaredField("routedOutputId");
        route.setAccessible(true); route.setInt(player, 77);
        context.sendBroadcast(new Intent(AudioManager.ACTION_AUDIO_BECOMING_NOISY));
        prepared();
        assertFalse(player.isPlaying());
        // A smartwatch or HFP voice profile (SCO) must not falsely resume media playback.
        player.onAudioOutputAdded(AudioDeviceInfo.TYPE_BLUETOOTH_SCO, true);
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(1200));
        assertFalse(player.isPlaying());
    }

    @Test public void noisyBroadcastNeverResumesWithoutNewPersonalOutputEvenWhenRouteIdUnknown() throws Exception {
        player.togglePlayPause(); prepared();
        assertTrue(player.isPlaying());
        java.lang.reflect.Field route = PlayerManager.class.getDeclaredField("routedOutputId");
        route.setAccessible(true); route.setInt(player, -1);
        context.sendBroadcast(new Intent(AudioManager.ACTION_AUDIO_BECOMING_NOISY));
        prepared();
        assertFalse(player.isPlaying());
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(1300));
        assertFalse(player.isPlaying());
    }

    @Test @Config(sdk = 24) public void switchingBluetoothOutputsPausesDuringSwapAndResumesCleanly() throws Exception {
        player.togglePlayPause(); prepared();
        java.lang.reflect.Field route = PlayerManager.class.getDeclaredField("routedOutputId");
        route.setAccessible(true); route.setInt(player, 77);
        player.onAudioOutputRemoved(77, AudioDeviceInfo.TYPE_BLUETOOTH_A2DP, true);
        assertFalse(player.isPlaying());
        player.onAudioOutputAdded(AudioDeviceInfo.TYPE_BLUETOOTH_A2DP, true);
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(350));
        assertTrue(player.isPlaying());
    }

    @Test public void manualPlayDuringDisconnectGraceCancelsPendingPause() throws Exception {
        player.togglePlayPause(); prepared();
        context.sendBroadcast(new Intent(AudioManager.ACTION_AUDIO_BECOMING_NOISY));
        prepared();
        assertFalse(player.isPlaying());
        player.play();
        assertTrue(player.isPlaying());
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(1200));
        assertTrue(player.isPlaying());
    }

    @Test public void disconnectedBleHeadsetWhilePreparingCannotStartOnTheSpeaker() {
        ShadowMediaPlayer.addMediaInfo(DataSource.toDataSource(a.getPath()), new ShadowMediaPlayer.MediaInfo(20000, 500));
        player.playSong(a, Arrays.asList(a, b, c));
        player.onAudioOutputRemoved(77, AudioDeviceInfo.TYPE_BLE_HEADSET, true);
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(1100));
        assertFalse(player.isPlaying());
        assertEquals(3, player.getQueue().size());
    }

    @Test public void removingMicrophonesOrUnusedHeadphonesDoesNotPauseTheActiveOutput() throws Exception {
        player.togglePlayPause(); prepared();
        java.lang.reflect.Field route = PlayerManager.class.getDeclaredField("routedOutputId");
        route.setAccessible(true); route.setInt(player, 42);
        player.onAudioOutputRemoved(77, AudioDeviceInfo.TYPE_BLUETOOTH_A2DP, true);
        player.onAudioOutputRemoved(42, AudioDeviceInfo.TYPE_USB_DEVICE, false);
        assertTrue(player.isPlaying());
    }

    @Test public void unpluggingCancelsPendingAutoplayAdvance() throws Exception {
        player.togglePlayPause(); prepared();
        java.lang.reflect.Field advance = PlayerManager.class.getDeclaredField("advanceWhenReady");
        advance.setAccessible(true); advance.setBoolean(player, true);
        context.sendBroadcast(new Intent(AudioManager.ACTION_AUDIO_BECOMING_NOISY));
        prepared();
        assertFalse(advance.getBoolean(player));
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(1100));
        assertFalse(player.isPlaying());
    }

    @Test public void disconnectWhilePreparingDoesNotStartOnTheSpeaker() {
        ShadowMediaPlayer.addMediaInfo(DataSource.toDataSource(a.getPath()), new ShadowMediaPlayer.MediaInfo(20000, 500));
        player.playSong(a, Arrays.asList(a, b, c));
        assertTrue(player.isLoading());
        context.sendBroadcast(new Intent(AudioManager.ACTION_AUDIO_BECOMING_NOISY));
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(1100));
        assertFalse(player.isLoading());
        assertFalse(player.isPlaying());
        player.play();
        assertTrue(player.isPlaying());
    }

    @Test public void disconnectDuringFocusLossCancelsAutomaticResume() throws Exception {
        player.playSong(a, Arrays.asList(a, b, c)); prepared();
        assertTrue(player.isPlaying());
        java.lang.reflect.Field field = PlayerManager.class.getDeclaredField("audioFocusListener");
        field.setAccessible(true);
        AudioManager.OnAudioFocusChangeListener focus = (AudioManager.OnAudioFocusChangeListener) field.get(player);
        focus.onAudioFocusChange(AudioManager.AUDIOFOCUS_LOSS_TRANSIENT);
        assertFalse(player.isPlaying());
        context.sendBroadcast(new Intent(AudioManager.ACTION_AUDIO_BECOMING_NOISY));
        prepared();
        focus.onAudioFocusChange(AudioManager.AUDIOFOCUS_GAIN);
        assertFalse(player.isPlaying());
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(600));
        player.play();
        assertTrue(player.isPlaying());
    }

    @Test public void filteredQueueKeepsAutoplayPreferenceAndRestoresItsRestriction() {
        context.getSharedPreferences("player", 0).edit().putBoolean("autoplay", true).commit();
        player.playSong(a, Arrays.asList(a, c), false); prepared();
        assertTrue(player.isAutoplay());
        assertFalse(context.getSharedPreferences("player", 0).getBoolean("queue_allows_autoplay", true));
        PlayerManager restored = new PlayerManager(); restored.init(context);
        restored.playNext(); prepared();
        assertEquals(c.getPath(), restored.getCurrentSong().getPath());
        assertFalse(context.getSharedPreferences("player", 0).getBoolean("queue_allows_autoplay", true));
        restored.playSong(b, Arrays.asList(a, b, c)); prepared();
        assertTrue(context.getSharedPreferences("player", 0).getBoolean("queue_allows_autoplay", false));
    }

    @Test public void restoredSessionIsPausedAndKeepsPosition() {
        assertEquals(b.getPath(), player.getCurrentSong().getPath());
        assertEquals(4200, player.getCurrentPosition()); assertFalse(player.isPlaying());
        player.togglePlayPause(); prepared();
        assertTrue(player.isPlaying()); assertEquals(4200, player.getCurrentPosition());
    }
    @Test public void manualNextStillAdvancesWhenRepeatingOneSong() {
        assertEquals(PlayerManager.REPEAT_ONE, player.toggleRepeat());
        cl.arichard.descargador.data.ClickStats.getInstance(context).resetForAccount();
        player.playNext(); prepared();
        assertEquals(c.getPath(), player.getCurrentSong().getPath());
        assertEquals(0, player.getCurrentPosition());
    }
    @Test public void swipePreviousChoosesPreviousTrackInsteadOfRestarting() {
        player.togglePlayPause(); prepared();
        player.skipPrevious(); prepared();
        assertEquals(a.getPath(), player.getCurrentSong().getPath());
    }
    @Test public void movingAcrossCurrentTrackPreservesWhatIsPlaying() {
        player.moveQueueItem(0, 2);
        assertEquals(0, player.getCurrentIndex()); assertEquals(b.getPath(), player.getCurrentSong().getPath());
        player.moveQueueItem(0, 2);
        assertEquals(2, player.getCurrentIndex()); assertEquals(b.getPath(), player.getCurrentSong().getPath());
        assertEquals(4200, player.getCurrentPosition());
    }
    @Test public void enqueueNextRelocatesExistingSongWithoutDuplicates() {
        player.enqueue(a, true);
        assertEquals(3, player.getQueue().size()); assertEquals(0, player.getCurrentIndex());
        assertEquals(a.getPath(), player.getQueue().get(1).getPath());
        Song online = new Song(0, "Online", "Artista", "YouTube", 0, "youtube:abcdefghijk", "YouTube", 0);
        player.enqueue(online, false);
        assertEquals(online.getPath(), player.getQueue().get(3).getPath());
        assertTrue(player.getQueue().get(3).isOnline());
    }
    @Test public void removingEarlierEntryPreservesCurrentAndClearingKeepsOnlyCurrent() {
        player.removeQueueItem(0); assertEquals(0, player.getCurrentIndex());
        assertEquals(b.getPath(), player.getCurrentSong().getPath());
        player.clearUpcoming(); assertEquals(1, player.getQueue().size());
        assertEquals(b.getPath(), player.getQueue().get(0).getPath());
        player.removeQueueItem(0); assertNull(player.getCurrentSong()); assertTrue(player.getQueue().isEmpty());
    }
    @Test public void changedQueueSurvivesNewPlayerInstance() {
        player.moveQueueItem(0, 2); player.removeQueueItem(1);
        PlayerManager restored = new PlayerManager(); restored.init(context);
        assertEquals(2, restored.getQueue().size());
        assertEquals(b.getPath(), restored.getQueue().get(0).getPath());
        assertEquals(a.getPath(), restored.getQueue().get(1).getPath());
        assertFalse(restored.isPlaying()); assertEquals(4200, restored.getCurrentPosition());
    }

    @Test public void restoringDeduplicatesLocalAndOnlineCopiesAndKeepsTheCurrentTrack() {
        cl.arichard.descargador.data.PlaylistManager.getInstance(context).linkLocalFile(b.getPath(), "japanese001");
        Song alias = new Song(0, "好敵手", "Yuki", "YouTube", 0, "youtube:japanese001", "YouTube", 0);
        Song other = new Song(0, "好敵手", "Yuki", "YouTube", 0, "youtube:japanese002", "YouTube", 0);
        JSONArray queue = new JSONArray().put(a.toJson()).put(b.toJson()).put(alias.toJson())
                .put(other.toJson()).put(b.toJson());
        context.getSharedPreferences("player", 0).edit().putString("queue", queue.toString()).commit();
        PlayerManager restored = new PlayerManager();
        restored.init(context);
        assertEquals(3, restored.getQueue().size());
        assertEquals(other.getPath(), restored.getQueue().get(2).getPath());
        assertEquals(b.getPath(), restored.getCurrentSong().getPath());
        assertEquals(4200, restored.getCurrentPosition());
    }
    @Test public void automaticAdvanceCountsTowardsCollectionCollages() {
        cl.arichard.descargador.data.ClickStats.getInstance(context).resetForAccount();
        // The fixture songs normally last 20 seconds. Give the automatically
        // selected track enough duration to cross the real-listening threshold.
        ShadowMediaPlayer.addMediaInfo(DataSource.toDataSource(c.getPath()), new ShadowMediaPlayer.MediaInfo(60000, 0));
        player.playNext(); prepared();
        SearchHistoryManager history = SearchHistoryManager.getInstance(context);
        assertTrue(player.isPlaying());
        assertEquals("Preparing a track is not a play", 0, cl.arichard.descargador.data.ClickStats.getInstance(context).count(c));
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofSeconds(29));
        assertEquals("Less than 30 seconds of real playback does not count", 0,
                cl.arichard.descargador.data.ClickStats.getInstance(context).count(c));
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofSeconds(2));
        assertEquals(1, cl.arichard.descargador.data.ClickStats.getInstance(context).count(c));
        assertEquals(c.getPath(), history.getTopPlayed(Arrays.asList(a, b, c), 1).get(0).getPath());
    }
    @Test public void oldOnlineHistoryUsesTheSameIdentityAsPlaylistTracks() {
        Song old = new Song(0, "Canción", "Artista", "YouTube", 0,
                "https://i.ytimg.com/vi/abcdefghijk/hqdefault.jpg", "abcdefghijk", 0);
        assertEquals("youtube:abcdefghijk", old.getPath());
        assertEquals("https://i.ytimg.com/vi/abcdefghijk/hqdefault.jpg", old.getCoverPath());
    }
}
