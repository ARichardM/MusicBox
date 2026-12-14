package cl.arichard.descargador.data;

import android.app.Application;
import android.content.Context;
import cl.arichard.descargador.R;
import cl.arichard.descargador.model.Song;
import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import java.io.File;
import java.util.HashMap;
import java.util.Map;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28, application = Application.class, qualifiers = "es")
public class DeviceConnectManagerTest {

    @Test public void differentiatesAllPlatformsWithDistinctIconsAndLabels() {
        assertEquals(DeviceConnectManager.PLATFORM_ANDROID, DeviceConnectManager.normalizePlatform("Android"));
        assertEquals(DeviceConnectManager.PLATFORM_WINDOWS, DeviceConnectManager.normalizePlatform("Windows"));
        assertEquals(DeviceConnectManager.PLATFORM_WEB, DeviceConnectManager.normalizePlatform("Web"));
        assertEquals(DeviceConnectManager.PLATFORM_DESKTOP, DeviceConnectManager.normalizePlatform("macOS"));

        assertEquals(R.drawable.ic_device_phone, DeviceConnectManager.platformIconRes("android"));
        assertEquals(R.drawable.ic_device_desktop, DeviceConnectManager.platformIconRes("windows"));
        assertEquals(R.drawable.ic_device_web, DeviceConnectManager.platformIconRes("web"));
        assertNotEquals(DeviceConnectManager.platformIconRes("android"), DeviceConnectManager.platformIconRes("windows"));
        assertNotEquals(DeviceConnectManager.platformIconRes("windows"), DeviceConnectManager.platformIconRes("web"));
        assertNotEquals(DeviceConnectManager.platformIconRes("android"), DeviceConnectManager.platformIconRes("web"));
    }

    @Test public void parsesOnlineDevicesSortsActiveFirstAndFiltersStaleOrOffline() throws Exception {
        long now = 1_796_432_100_000L;
        Map<String, Object> fields = new HashMap<>();
        fields.put("activeDeviceId", "pc-win-1");
        fields.put("activeUpdatedAt", now - 2000);

        JSONObject pc = new JSONObject()
                .put("id", "pc-win-1")
                .put("name", "PC-Agustin")
                .put("platform", "Windows")
                .put("online", true)
                .put("active", true)
                .put("playing", true)
                .put("positionMs", 40_000)
                .put("durationMs", 200_000)
                .put("updatedAt", now - 3_000)
                .put("heartbeatAt", now - 3_000)
                .put("track", new JSONObject().put("videoId", "dQw4w9WgXcQ").put("title", "Track PC").put("artist", "Artist"));
        JSONObject web = new JSONObject()
                .put("id", "web-1")
                .put("name", "Chrome · Windows")
                .put("platform", "Web")
                .put("online", true)
                .put("playing", false)
                .put("heartbeatAt", now - 5_000);
        JSONObject stale = new JSONObject()
                .put("id", "old-phone")
                .put("name", "Old Phone")
                .put("platform", "Android")
                .put("online", true)
                .put("heartbeatAt", now - 360_000);
        JSONObject offline = new JSONObject()
                .put("id", "off-pc")
                .put("name", "Closed PC")
                .put("platform", "Windows")
                .put("online", false)
                .put("heartbeatAt", now - 1_000);

        JSONObject cmd = new JSONObject()
                .put("cmdId", "cmd-42")
                .put("fromId", "pc-win-1")
                .put("fromName", "PC-Agustin")
                .put("fromPlatform", "windows")
                .put("action", "pause")
                .put("sentAt", now - 1_000);

        fields.put("dev_pc-win-1", pc.toString());
        fields.put("dev_web-1", web.toString());
        fields.put("dev_old-phone", stale.toString());
        fields.put("dev_off-pc", offline.toString());
        fields.put("cmd_android-1", cmd.toString());

        DeviceConnectManager.ConnectSnapshot snap =
                DeviceConnectManager.parseConnectDocument(fields, "android-1", now);

        assertEquals(2, snap.onlineDevices.size());
        assertEquals("pc-win-1", snap.onlineDevices.get(0).id);
        assertEquals(DeviceConnectManager.PLATFORM_WINDOWS, snap.onlineDevices.get(0).platform);
        assertEquals("web-1", snap.onlineDevices.get(1).id);
        assertEquals(DeviceConnectManager.PLATFORM_WEB, snap.onlineDevices.get(1).platform);
        assertEquals(43_000, snap.onlineDevices.get(0).estimatedPositionMs(now));
        assertNotNull(snap.pendingCommand);
        assertEquals("pause", snap.pendingCommand.action);
    }

    @Test public void a_device_that_missed_a_half_minute_of_heartbeats_stays_listed() throws Exception {
        long now = 1_796_432_100_000L;
        Map<String, Object> fields = new HashMap<>();
        fields.put("dev_web-1", new JSONObject()
                .put("id", "web-1")
                .put("name", "Chrome")
                .put("platform", "Web")
                .put("online", true)
                .put("heartbeatAt", now - 180_000).toString());
        assertEquals("Un equipo en reposo sigue conectado hasta 5 minutos", 1,
                DeviceConnectManager.parseConnectDocument(fields, "android-1", now).onlineDevices.size());

        fields.put("dev_web-1", new JSONObject()
                .put("id", "web-1")
                .put("name", "Chrome")
                .put("platform", "Web")
                .put("online", true)
                .put("heartbeatAt", now - 360_000).toString());
        assertEquals("Sin latido durante más de cinco minutos, ya no está", 0,
                DeviceConnectManager.parseConnectDocument(fields, "android-1", now).onlineDevices.size());
    }

    @Test public void validatesCommandsAgainstDuplicatesSelfAndStaleTimestamps() {
        long now = 1_796_432_100_000L;
        DeviceConnectManager.Command fresh = new DeviceConnectManager.Command(
                "c1", "pc-1", "PC", "windows", "play", 0, null, null, 0, 0, true, "", "", now - 2000);
        assertTrue(DeviceConnectManager.shouldExecuteCommand(fresh, "android-1", "", now));
        assertFalse(DeviceConnectManager.shouldExecuteCommand(fresh, "android-1", "c1", now));
        assertFalse(DeviceConnectManager.shouldExecuteCommand(fresh, "pc-1", "", now));

        DeviceConnectManager.Command stale = new DeviceConnectManager.Command(
                "c2", "pc-1", "PC", "windows", "play", 0, null, null, 0, 0, true, "", "", now - 90_000);
        assertFalse(DeviceConnectManager.shouldExecuteCommand(stale, "android-1", "", now));
    }

    @Test public void trackInfoPrefersLocalDownloadedFileWhenAvailable() throws Exception {
        Context context = RuntimeEnvironment.getApplication();
        File local = new File(context.getFilesDir(), "connect_local.mp3");
        assertTrue(local.exists() || local.createNewFile());
        PlaylistManager.getInstance(context).linkLocalFile(local.getAbsolutePath(), "abcDEF12345");

        DeviceConnectManager.TrackInfo info = new DeviceConnectManager.TrackInfo(
                "abcDEF12345", "Test Song", "Test Artist", "YouTube", 180_000, "", false);
        Song resolved = info.toSong(context);
        assertFalse(resolved.isOnline());
        assertEquals(local.getAbsolutePath(), resolved.getPath());

        DeviceConnectManager.TrackInfo onlineOnly = new DeviceConnectManager.TrackInfo(
                "xyz98765432", "Online Song", "Artist", "YouTube", 150_000, "", false);
        Song remote = onlineOnly.toSong(context);
        assertTrue(remote.isOnline());
        assertEquals("xyz98765432", remote.getVideoId());
    }

    @Test public void connectUiViewsInflateCleanlyInMainAndNowPlayingLayouts() {
        Context themed = new android.view.ContextThemeWrapper(
                RuntimeEnvironment.getApplication(), R.style.Theme_MusicBox);
        android.view.LayoutInflater inflater = android.view.LayoutInflater.from(themed);
        android.view.View main = inflater.inflate(R.layout.activity_main, null, false);
        assertNotNull(main.findViewById(R.id.btnMiniConnect));
        assertNotNull(main.findViewById(R.id.imgMiniDeviceIcon));

        android.view.View nowPlaying = inflater.inflate(R.layout.activity_now_playing, null, false);
        assertNotNull(nowPlaying.findViewById(R.id.btnNowPlayingDevicePill));
        assertNotNull(nowPlaying.findViewById(R.id.imgNowPlayingDeviceIcon));
        assertNotNull(nowPlaying.findViewById(R.id.txtNowPlayingDeviceLabel));
    }

    @Test public void parsesV2QueueOffsetTotalAutoplayAndExtendedCommands() throws Exception {
        long now = 1_796_432_100_000L;
        JSONArray queue = new JSONArray()
                .put(new JSONObject().put("videoId", "aaaaaaaaaaa").put("title", "Song A").put("artist", "Art A"))
                .put(new JSONObject().put("videoId", "bbbbbbbbbbb").put("title", "Song B").put("artist", "Art B"));
        JSONObject pc = new JSONObject()
                .put("id", "pc-win-1")
                .put("name", "PC-Agustin")
                .put("platform", "Windows")
                .put("online", true)
                .put("active", true)
                .put("playing", true)
                .put("autoplay", false)
                .put("sourceType", "playlist")
                .put("sourceName", "driving")
                .put("queue", queue)
                .put("queueIndex", 1)
                .put("queueOffset", 12)
                .put("queueTotal", 186)
                .put("updatedAt", now - 1_000)
                .put("heartbeatAt", now - 1_000)
                .put("track", queue.getJSONObject(1));
        JSONObject moveCmd = new JSONObject()
                .put("cmdId", "cmd-move-1")
                .put("fromId", "web-1")
                .put("fromName", "Chrome")
                .put("fromPlatform", "web")
                .put("action", "move_queue")
                .put("fromIndex", 13)
                .put("toIndex", 12)
                .put("queueOffset", 12)
                .put("shuffle", true)
                .put("sentAt", now - 500);
        Map<String, Object> fields = new HashMap<>();
        fields.put("activeDeviceId", "pc-win-1");
        fields.put("dev_pc-win-1", pc.toString());
        fields.put("cmd_android-1", moveCmd.toString());

        DeviceConnectManager.ConnectSnapshot snap =
                DeviceConnectManager.parseConnectDocument(fields, "android-1", now);
        assertEquals(1, snap.onlineDevices.size());
        DeviceConnectManager.DeviceState dev = snap.onlineDevices.get(0);
        assertFalse(dev.autoplay);
        assertEquals("playlist", dev.sourceType);
        assertEquals("driving", dev.sourceName);
        assertEquals(12, dev.queueOffset);
        assertEquals(186, dev.queueTotal);
        assertEquals(2, dev.queue.size());
        assertNotNull(snap.pendingCommand);
        assertEquals("move_queue", snap.pendingCommand.action);
        assertEquals(13, snap.pendingCommand.fromIndex);
        assertEquals(12, snap.pendingCommand.toIndex);
        assertEquals(12, snap.pendingCommand.queueOffset);
        assertEquals(Boolean.TRUE, snap.pendingCommand.shuffle);
    }
}
