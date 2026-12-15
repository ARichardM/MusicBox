package cl.arichard.descargador.data;

import android.content.Context;
import android.database.ContentObserver;
import android.media.AudioManager;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.util.Log;
import cl.arichard.descargador.R;
import cl.arichard.descargador.model.Song;
import cl.arichard.descargador.player.PlayerManager;
import cl.arichard.descargador.util.Tr;
import com.google.firebase.auth.FirebaseAuth;
import com.google.firebase.auth.FirebaseUser;
import com.google.firebase.firestore.DocumentReference;
import com.google.firebase.firestore.FirebaseFirestore;
import com.google.firebase.firestore.ListenerRegistration;
import com.google.firebase.firestore.SetOptions;
import org.json.JSONArray;
import org.json.JSONObject;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.UUID;

/**
 * Control y transferencia de reproducción entre dispositivos (Android, Windows y Web)
 * mediante el documento ligero users/{uid}/state/connect.
 */
public final class DeviceConnectManager {
    private static final String TAG = "MusicBoxConnect";
    public static final long HEARTBEAT_INTERVAL_MS = 20_000L;
    public static final long DEVICE_ONLINE_WINDOW_MS = 300_000L;
    private static final long IDLE_HEARTBEAT_INTERVAL_MS = 30_000L;
    public static final long COMMAND_MAX_AGE_MS = 60_000L;
    private static final long OPTIMISTIC_TTL_MS = 2_400L;
    public static final int MAX_SHARED_QUEUE = 350;

    public static final String PLATFORM_ANDROID = "android";
    public static final String PLATFORM_WINDOWS = "windows";
    public static final String PLATFORM_WEB = "web";
    public static final String PLATFORM_DESKTOP = "desktop";

    public static final class TrackInfo {
        public final String videoId;
        public final String title;
        public final String artist;
        public final String album;
        public final int durationMs;
        public final String thumbnail;
        public final boolean localOnly;

        public TrackInfo(String videoId, String title, String artist, String album,
                         int durationMs, String thumbnail, boolean localOnly) {
            this.videoId = videoId == null ? "" : videoId.trim();
            this.title = title == null ? "" : title;
            this.artist = artist == null ? "" : artist;
            this.album = album == null ? "" : album;
            this.durationMs = Math.max(0, durationMs);
            this.thumbnail = thumbnail == null ? "" : thumbnail;
            this.localOnly = localOnly || this.videoId.isEmpty();
        }

        public JSONObject toJson() {
            JSONObject obj = new JSONObject();
            try {
                obj.put("videoId", videoId);
                obj.put("title", title);
                obj.put("artist", artist);
                obj.put("album", album);
                obj.put("durationMs", durationMs);
                obj.put("thumbnail", thumbnail);
                obj.put("localOnly", localOnly);
            } catch (Exception ignored) {}
            return obj;
        }

        public JSONObject toCompactJson() {
            JSONObject obj = new JSONObject();
            try {
                obj.put("videoId", videoId);
                obj.put("title", title);
                obj.put("artist", artist);
                if (durationMs > 0) obj.put("durationMs", durationMs);
                if (!album.isEmpty() && !"YouTube".equals(album)) obj.put("album", album);
                String defThumb = videoId.isEmpty() ? "" : ("https://i.ytimg.com/vi/" + videoId + "/hqdefault.jpg");
                if (thumbnail != null && (thumbnail.startsWith("http://") || thumbnail.startsWith("https://"))
                        && !thumbnail.equals(defThumb)) {
                    obj.put("thumbnail", thumbnail);
                }
                if (localOnly) obj.put("localOnly", true);
            } catch (Exception ignored) {}
            return obj;
        }

        public static TrackInfo fromJson(JSONObject obj) {
            if (obj == null) return null;
            String title = obj.optString("title", "");
            String videoId = obj.optString("videoId", "");
            if (title.isEmpty() && videoId.isEmpty()) return null;
            return new TrackInfo(
                    videoId,
                    title,
                    obj.optString("artist", ""),
                    obj.optString("album", ""),
                    obj.optInt("durationMs", 0),
                    obj.optString("thumbnail", ""),
                    obj.optBoolean("localOnly", videoId.isEmpty())
            );
        }

        public Song toSong(Context context) {
            if (!videoId.isEmpty()) {
                if (!thumbnail.isEmpty()) Song.rememberArt(videoId, thumbnail);
                if (context != null) {
                    String localPath = PlaylistManager.getInstance(context).localFileFor(videoId);
                    if (localPath != null) {
                        return new Song(0, title, artist, album, durationMs, localPath, "Descargas", 0);
                    }
                }
                return new Song(0, title, artist, "YouTube", durationMs, "youtube:" + videoId, "YouTube", 0);
            }
            return new Song(0, title, artist, album, durationMs, "remote:" + title.hashCode(), "Remoto", 0);
        }

        public String coverUrl() {
            if (thumbnail != null && (thumbnail.startsWith("http://") || thumbnail.startsWith("https://"))) {
                return thumbnail;
            }
            if (!videoId.isEmpty()) return "https://i.ytimg.com/vi/" + videoId + "/hqdefault.jpg";
            return "";
        }
    }

    public static final class DeviceState {
        public final String id;
        public final String name;
        public final String platform;
        public final boolean online;
        public final boolean active;
        public final boolean playing;
        public final boolean loading;
        public final int positionMs;
        public final int durationMs;
        public final float volume;
        public final boolean muted;
        public final boolean shuffle;
        public final int repeat;
        public final boolean autoplay;
        public final String sourceType;
        public final String sourceName;
        public final long updatedAt;
        public final long heartbeatAt;
        public final TrackInfo track;
        public final List<TrackInfo> queue;
        public final int queueIndex;
        public final int queueOffset;
        public final int queueTotal;

        public DeviceState(String id, String name, String platform, boolean online, boolean active,
                           boolean playing, boolean loading, int positionMs, int durationMs,
                           float volume, boolean muted, boolean shuffle, int repeat,
                           String sourceType, String sourceName, long updatedAt, long heartbeatAt,
                           TrackInfo track, List<TrackInfo> queue, int queueIndex) {
            this(id, name, platform, online, active, playing, loading, positionMs, durationMs,
                    volume, muted, shuffle, repeat, true, sourceType, sourceName, updatedAt, heartbeatAt,
                    track, queue, queueIndex, 0, queue == null ? 0 : queue.size());
        }

        public DeviceState(String id, String name, String platform, boolean online, boolean active,
                           boolean playing, boolean loading, int positionMs, int durationMs,
                           float volume, boolean muted, boolean shuffle, int repeat, boolean autoplay,
                           String sourceType, String sourceName, long updatedAt, long heartbeatAt,
                           TrackInfo track, List<TrackInfo> queue, int queueIndex, int queueOffset, int queueTotal) {
            this.id = id == null ? "" : id;
            this.name = name == null ? "" : name;
            this.platform = normalizePlatform(platform);
            this.online = online;
            this.active = active;
            this.playing = playing;
            this.loading = loading;
            this.positionMs = Math.max(0, positionMs);
            this.durationMs = Math.max(0, durationMs);
            this.volume = Math.max(0f, Math.min(1f, volume));
            this.muted = muted;
            this.shuffle = shuffle;
            this.repeat = Math.max(0, Math.min(2, repeat));
            this.autoplay = autoplay;
            this.sourceType = sourceType == null ? "songs" : sourceType;
            this.sourceName = sourceName == null ? "" : sourceName;
            this.updatedAt = updatedAt;
            this.heartbeatAt = heartbeatAt;
            this.track = track;
            this.queue = queue == null ? Collections.emptyList() : queue;
            this.queueIndex = queueIndex;
            this.queueOffset = Math.max(0, queueOffset);
            this.queueTotal = Math.max(this.queue.size(), queueTotal);
        }

        public boolean isOnlineAt(long nowMs) {
            return online && heartbeatAt > 0 && (nowMs - heartbeatAt) <= DEVICE_ONLINE_WINDOW_MS;
        }

        public int estimatedPositionMs(long nowMs) {
            if (!playing || loading || updatedAt <= 0) return positionMs;
            long elapsed = Math.max(0L, nowMs - updatedAt);
            long estimated = (long) positionMs + elapsed;
            if (durationMs > 0) return (int) Math.min(durationMs, estimated);
            return (int) estimated;
        }

        public static DeviceState fromJson(JSONObject obj) {
            if (obj == null) return null;
            String id = obj.optString("id", "").trim();
            if (id.isEmpty()) return null;
            TrackInfo track = TrackInfo.fromJson(obj.optJSONObject("track"));
            List<TrackInfo> queue = new ArrayList<>();
            JSONArray qArr = obj.optJSONArray("queue");
            if (qArr != null) {
                for (int i = 0; i < qArr.length() && i < MAX_SHARED_QUEUE; i++) {
                    TrackInfo item = TrackInfo.fromJson(qArr.optJSONObject(i));
                    if (item != null) queue.add(item);
                }
            }
            return new DeviceState(
                    id,
                    obj.optString("name", platformLabel(obj.optString("platform", ""))),
                    obj.optString("platform", ""),
                    obj.optBoolean("online", true),
                    obj.optBoolean("active", false),
                    obj.optBoolean("playing", false),
                    obj.optBoolean("loading", false),
                    obj.optInt("positionMs", 0),
                    obj.optInt("durationMs", track == null ? 0 : track.durationMs),
                    (float) obj.optDouble("volume", 1.0),
                    obj.optBoolean("muted", false),
                    obj.optBoolean("shuffle", false),
                    obj.optInt("repeat", 0),
                    obj.optBoolean("autoplay", true),
                    obj.optString("sourceType", "songs"),
                    obj.optString("sourceName", ""),
                    obj.optLong("updatedAt", 0L),
                    obj.optLong("heartbeatAt", obj.optLong("updatedAt", 0L)),
                    track,
                    queue,
                    obj.optInt("queueIndex", 0),
                    obj.optInt("queueOffset", 0),
                    obj.optInt("queueTotal", queue.size())
            );
        }
    }

    public static final class Command {
        public final String cmdId;
        public final String fromId;
        public final String fromName;
        public final String fromPlatform;
        public final String action;
        public final double value;
        public final boolean hasValue;
        public final TrackInfo track;
        public final List<TrackInfo> queue;
        public final int queueIndex;
        public final int fromIndex;
        public final int toIndex;
        public final String fromVideoId;
        public final String toVideoId;
        public final int queueOffset;
        public final Boolean shuffle;
        public final int positionMs;
        public final boolean playing;
        public final String sourceType;
        public final String sourceName;
        public final long sentAt;

        public Command(String cmdId, String fromId, String fromName, String fromPlatform, String action,
                       double value, TrackInfo track, List<TrackInfo> queue, int queueIndex,
                       int positionMs, boolean playing, String sourceType, String sourceName, long sentAt) {
            this(cmdId, fromId, fromName, fromPlatform, action, value, false, track, queue, queueIndex,
                    -1, -1, "", "", 0, null, positionMs, playing, sourceType, sourceName, sentAt);
        }

        public Command(String cmdId, String fromId, String fromName, String fromPlatform, String action,
                       double value, boolean hasValue, TrackInfo track, List<TrackInfo> queue, int queueIndex,
                       int fromIndex, int toIndex, String fromVideoId, String toVideoId, int queueOffset, Boolean shuffle,
                       int positionMs, boolean playing, String sourceType, String sourceName, long sentAt) {
            this.cmdId = cmdId == null ? "" : cmdId;
            this.fromId = fromId == null ? "" : fromId;
            this.fromName = fromName == null ? "" : fromName;
            this.fromPlatform = normalizePlatform(fromPlatform);
            this.action = action == null ? "" : action;
            this.value = value;
            this.hasValue = hasValue;
            this.track = track;
            this.queue = queue == null ? Collections.emptyList() : queue;
            this.queueIndex = queueIndex;
            this.fromIndex = fromIndex;
            this.toIndex = toIndex;
            this.fromVideoId = fromVideoId == null ? "" : fromVideoId;
            this.toVideoId = toVideoId == null ? "" : toVideoId;
            this.queueOffset = Math.max(0, queueOffset);
            this.shuffle = shuffle;
            this.positionMs = Math.max(0, positionMs);
            this.playing = playing;
            this.sourceType = sourceType == null ? "songs" : sourceType;
            this.sourceName = sourceName == null ? "" : sourceName;
            this.sentAt = sentAt;
        }

        public static Command fromJson(JSONObject obj) {
            if (obj == null) return null;
            String id = obj.optString("cmdId", "").trim();
            String action = obj.optString("action", "").trim();
            if (id.isEmpty() || action.isEmpty()) return null;
            List<TrackInfo> queue = new ArrayList<>();
            JSONArray qArr = obj.optJSONArray("queue");
            if (qArr != null) {
                for (int i = 0; i < qArr.length() && i < MAX_SHARED_QUEUE; i++) {
                    TrackInfo item = TrackInfo.fromJson(qArr.optJSONObject(i));
                    if (item != null) queue.add(item);
                }
            }
            boolean hasVal = obj.has("value") && !obj.isNull("value");
            Boolean shuf = obj.has("shuffle") && !obj.isNull("shuffle") ? obj.optBoolean("shuffle") : null;
            return new Command(
                    id,
                    obj.optString("fromId", ""),
                    obj.optString("fromName", ""),
                    obj.optString("fromPlatform", ""),
                    action,
                    obj.optDouble("value", 0.0),
                    hasVal,
                    TrackInfo.fromJson(obj.optJSONObject("track")),
                    queue,
                    obj.optInt("queueIndex", 0),
                    obj.optInt("fromIndex", -1),
                    obj.optInt("toIndex", -1),
                    obj.optString("fromVideoId", ""),
                    obj.optString("toVideoId", ""),
                    obj.optInt("queueOffset", 0),
                    shuf,
                    obj.optInt("positionMs", 0),
                    obj.optBoolean("playing", true),
                    obj.optString("sourceType", "songs"),
                    obj.optString("sourceName", ""),
                    obj.optLong("sentAt", 0L)
            );
        }
    }

    public static final class ConnectSnapshot {
        public final List<DeviceState> onlineDevices;
        public final String activeDeviceId;
        public final long activeUpdatedAt;
        public final Command pendingCommand;

        public ConnectSnapshot(List<DeviceState> onlineDevices, String activeDeviceId,
                               long activeUpdatedAt, Command pendingCommand) {
            this.onlineDevices = onlineDevices;
            this.activeDeviceId = activeDeviceId == null ? "" : activeDeviceId;
            this.activeUpdatedAt = activeUpdatedAt;
            this.pendingCommand = pendingCommand;
        }
    }

    public interface Listener {
        void onConnectStateChanged();
        default void onRemoteProgressTick(int positionMs, int durationMs) {}
        default void onConnectMessage(String message) {}
    }

    public static String safeKey(String deviceId) {
        if (deviceId == null || deviceId.isEmpty()) return "unknown";
        String cleaned = deviceId.replaceAll("[^A-Za-z0-9_-]", "_");
        return cleaned.length() > 48 ? cleaned.substring(0, 48) : cleaned;
    }

    public static String normalizePlatform(String raw) {
        if (raw == null) return PLATFORM_DESKTOP;
        String lower = raw.trim().toLowerCase(Locale.ROOT);
        if (lower.contains("android") || lower.contains("phone") || lower.contains("mobile")) return PLATFORM_ANDROID;
        if (lower.contains("web") || lower.contains("browser")) return PLATFORM_WEB;
        if (lower.contains("win")) return PLATFORM_WINDOWS;
        return PLATFORM_DESKTOP;
    }

    public static String platformLabel(String platform) {
        String norm = normalizePlatform(platform);
        if (PLATFORM_ANDROID.equals(norm)) return "Android";
        if (PLATFORM_WINDOWS.equals(norm)) return "Windows";
        if (PLATFORM_WEB.equals(norm)) return "Web";
        return Tr.t("Computador");
    }

    public static int platformIconRes(String platform) {
        String norm = normalizePlatform(platform);
        if (PLATFORM_ANDROID.equals(norm)) return R.drawable.ic_device_phone;
        if (PLATFORM_WEB.equals(norm)) return R.drawable.ic_device_web;
        return R.drawable.ic_device_desktop;
    }

    public static String friendlyDeviceName() {
        String manufacturer = Build.MANUFACTURER == null ? "" : Build.MANUFACTURER.trim();
        String model = Build.MODEL == null ? "" : Build.MODEL.trim();
        if (model.isEmpty()) return "Android";
        if (!manufacturer.isEmpty() && !model.toLowerCase(Locale.ROOT).startsWith(manufacturer.toLowerCase(Locale.ROOT))) {
            String cap = manufacturer.substring(0, 1).toUpperCase(Locale.ROOT) + manufacturer.substring(1);
            return cap + " " + model;
        }
        return model.substring(0, 1).toUpperCase(Locale.ROOT) + model.substring(1);
    }

    public static boolean shouldExecuteCommand(Command cmd, String myDeviceId, String lastHandledId, long nowMs) {
        if (cmd == null || cmd.cmdId.isEmpty() || cmd.action.isEmpty()) return false;
        if (cmd.cmdId.equals(lastHandledId)) return false;
        if (myDeviceId != null && myDeviceId.equals(cmd.fromId)) return false;
        if (cmd.sentAt <= 0 || Math.abs(nowMs - cmd.sentAt) > COMMAND_MAX_AGE_MS) return false;
        return true;
    }

    public static ConnectSnapshot parseConnectDocument(Map<String, Object> fields, String myDeviceId, long nowMs) {
        List<DeviceState> devices = new ArrayList<>();
        String activeId = "";
        long activeAt = 0L;
        Command myCmd = null;
        String myCmdField = "cmd_" + safeKey(myDeviceId);

        if (fields != null) {
            Object rawActive = fields.get("activeDeviceId");
            if (rawActive instanceof String) activeId = (String) rawActive;
            Object rawAt = fields.get("activeUpdatedAt");
            if (rawAt instanceof Number) activeAt = ((Number) rawAt).longValue();

            for (Map.Entry<String, Object> entry : fields.entrySet()) {
                String key = entry.getKey();
                Object val = entry.getValue();
                if (!(val instanceof String)) continue;
                String json = (String) val;
                if (key.startsWith("dev_")) {
                    try {
                        DeviceState dev = DeviceState.fromJson(new JSONObject(json));
                        if (dev != null && dev.isOnlineAt(nowMs)) devices.add(dev);
                    } catch (Exception ignored) {}
                } else if (key.equals(myCmdField)) {
                    try {
                        myCmd = Command.fromJson(new JSONObject(json));
                    } catch (Exception ignored) {}
                }
            }
        }
        final String resolvedActive = activeId;
        Collections.sort(devices, (a, b) -> {
            if (a.id.equals(resolvedActive) != b.id.equals(resolvedActive)) return a.id.equals(resolvedActive) ? -1 : 1;
            if (a.playing != b.playing) return a.playing ? -1 : 1;
            if (a.id.equals(myDeviceId) != b.id.equals(myDeviceId)) return a.id.equals(myDeviceId) ? -1 : 1;
            return Long.compare(b.heartbeatAt, a.heartbeatAt);
        });
        return new ConnectSnapshot(devices, activeId, activeAt, myCmd);
    }

    private static DeviceConnectManager instance;

    public static synchronized DeviceConnectManager getInstance(Context context) {
        if (instance == null) instance = new DeviceConnectManager(context.getApplicationContext());
        return instance;
    }

    private final Context context;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final List<Listener> listeners = new ArrayList<>();
    private final String deviceId;
    private final String deviceName;

    private DocumentReference connectDoc;
    private ListenerRegistration registration;
    private boolean started;
    private boolean foreground = true;
    private boolean firstSnapshot = true;
    private String lastHandledCmdId = "";
    private String lastPublishedSignature = "";
    private long lastPublishMs;
    private long lastStateChangeMs;

    private List<DeviceState> onlineDevices = new ArrayList<>();
    private String activeDeviceId = "";
    private long activeUpdatedAt;
    private String controlledDeviceId = "";
    private long localPinnedAt;

    // Optimistic remote state overlay to prevent any UI flicker while waiting for remote ack
    private Boolean optimisticPlaying;
    private Integer optimisticPositionMs;
    private Float optimisticVolume;
    private Boolean optimisticMuted;
    private Boolean optimisticShuffle;
    private Integer optimisticRepeat;
    private Boolean optimisticAutoplay;
    private TrackInfo optimisticTrack;
    private List<TrackInfo> optimisticQueue;
    private Integer optimisticQueueIndex;
    private long optimisticUntilMs;
    private long optimisticBaseUpdatedAt;
    private volatile long serverTimeOffsetMs;

    private float volumeBeforeMute = 0.6f;
    private float lastObservedVolume = -1f;
    private ContentObserver volumeObserver;

    private long nowMs() {
        return System.currentTimeMillis() + serverTimeOffsetMs;
    }

    private void calibrateServerClockAsync() {
        new Thread(() -> {
            java.net.HttpURLConnection conn = null;
            try {
                conn = (java.net.HttpURLConnection) new java.net.URL("https://firestore.googleapis.com/").openConnection();
                conn.setRequestMethod("HEAD");
                conn.setConnectTimeout(4000);
                conn.setReadTimeout(4000);
                conn.connect();
                long serverDate = conn.getHeaderFieldDate("Date", 0L);
                if (serverDate > 1_600_000_000_000L) {
                    serverTimeOffsetMs = serverDate - System.currentTimeMillis();
                }
            } catch (Throwable ignored) {
            } finally {
                if (conn != null) conn.disconnect();
            }
        }, "connect-clock-sync").start();
    }

    private void pruneExpiredDevices() {
        if (!started) return;
        long now = nowMs();
        int before = onlineDevices.size();
        List<DeviceState> live = new ArrayList<>(before);
        for (DeviceState d : onlineDevices) {
            if (d.isOnlineAt(now)) live.add(d);
        }
        boolean changed = live.size() != before;
        if (changed) onlineDevices = live;
        if (!controlledDeviceId.isEmpty() && !controlledDeviceId.equals(deviceId) && findDevice(controlledDeviceId) == null) {
            controlledDeviceId = "";
            clearOptimistic();
            changed = true;
        }
        if (changed) {
            syncRemoteTicker();
            notifyChanged();
        }
    }

    private final Runnable publishRunnable = () -> publishLocalState(false, false);
    private final Runnable heartbeatRunnable = new Runnable() {
        @Override public void run() {
            if (!started) return;
            pruneExpiredDevices();
            publishLocalState(true, false);
            handler.postDelayed(this, heartbeatInterval());
        }
    };
    private final Runnable remoteProgressTicker = new Runnable() {
        @Override public void run() {
            if (listeners.isEmpty() || !isControllingRemote()) return;
            DeviceState remote = getControlledDevice();
            if (remote == null || !isDisplayPlaying()) return;
            int pos = getDisplayPositionMs();
            int dur = getDisplayDurationMs();
            for (Listener l : new ArrayList<>(listeners)) l.onRemoteProgressTick(pos, dur);
            handler.postDelayed(this, 450);
        }
    };

    private final PlayerManager.PlaybackListener localPlaybackListener = new PlayerManager.PlaybackListener() {
        @Override public void onTrackChanged(Song song) {
            if (song != null && PlayerManager.getInstance().isPlaying()) {
                claimLocalPlayback();
            }
            schedulePublish(120);
        }
        @Override public void onPlaybackStateChanged(boolean playing) {
            if (playing) {
                claimLocalPlayback();
                ensureListenerState();
            } else {
                ensureListenerState();
            }
            schedulePublish(100);
        }
        @Override public void onProgressUpdate(int position, int duration) {
            if (nowMs() - lastPublishMs > 12_000L && PlayerManager.getInstance().isPlaying()) {
                schedulePublish(200);
            }
        }
        @Override public void onQueueChanged() {
            schedulePublish(180);
        }
    };

    private DeviceConnectManager(Context context) {
        this.context = context;
        this.deviceId = DeviceSessions.deviceId(context);
        this.deviceName = friendlyDeviceName();
    }

    public String getDeviceId() { return deviceId; }
    public String getDeviceName() { return deviceName; }
    public boolean isSignedIn() {
        try { return FirebaseAuth.getInstance().getCurrentUser() != null; }
        catch (Throwable ignored) { return false; }
    }

    public void start() {
        FirebaseUser user;
        try { user = FirebaseAuth.getInstance().getCurrentUser(); }
        catch (Throwable ignored) { return; }
        if (user == null) return;
        DocumentReference doc = FirebaseFirestore.getInstance()
                .collection("users").document(user.getUid())
                .collection("state").document("connect");
        if (started && doc.equals(connectDoc)) {
            ensureListenerState();
            return;
        }
        stop(false);
        connectDoc = doc;
        started = true;
        firstSnapshot = true;
        PlayerManager.getInstance().addListener(localPlaybackListener);
        registerVolumeObserver();
        calibrateServerClockAsync();
        ensureListenerState();
        publishLocalState(true, false);
        handler.removeCallbacks(heartbeatRunnable);
        handler.postDelayed(heartbeatRunnable, HEARTBEAT_INTERVAL_MS);
    }

    public void refreshNow() {
        handler.post(() -> {
            if (!started) {
                start();
                return;
            }
            ensureListenerState();
            publishLocalState(true, false);
        });
    }

    public void setAppForeground(boolean fg) {
        if (this.foreground == fg) return;
        this.foreground = fg;
        handler.post(() -> {
            if (!started) return;
            ensureListenerState();
            publishLocalState(true, false);
            handler.removeCallbacks(heartbeatRunnable);
            handler.postDelayed(heartbeatRunnable, heartbeatInterval());
        });
    }

    public void stop(boolean markOffline) {
        handler.removeCallbacks(publishRunnable);
        handler.removeCallbacks(heartbeatRunnable);
        handler.removeCallbacks(remoteProgressTicker);
        if (markOffline && connectDoc != null) {
            publishOffline();
        }
        if (registration != null) {
            registration.remove();
            registration = null;
        }
        PlayerManager.getInstance().removeListener(localPlaybackListener);
        unregisterVolumeObserver();
        started = false;
        connectDoc = null;
        onlineDevices.clear();
        controlledDeviceId = "";
        activeDeviceId = "";
        clearOptimistic();
        notifyChanged();
    }


    /** En reposo late menos seguido, pero nunca deja de hacerlo: si no, el equipo desaparece. */
    private long heartbeatInterval() {
        return foreground || PlayerManager.getInstance().isPlaying()
                ? HEARTBEAT_INTERVAL_MS : IDLE_HEARTBEAT_INTERVAL_MS;
    }

    private void ensureListenerState() {
        if (!started || connectDoc == null) return;
        if (registration != null) return;
        final DocumentReference watched = connectDoc;
        registration = watched.addSnapshotListener((snapshot, error) -> {
            if (error != null || snapshot == null || !watched.equals(connectDoc)) return;
            Map<String, Object> data = snapshot.exists() ? snapshot.getData() : Collections.emptyMap();
            handleSnapshot(data);
        });
    }

    private void handleSnapshot(Map<String, Object> fields) {
        long now = nowMs();
        ConnectSnapshot parsed = parseConnectDocument(fields, deviceId, now);
        onlineDevices = parsed.onlineDevices;
        activeDeviceId = parsed.activeDeviceId;
        activeUpdatedAt = parsed.activeUpdatedAt;

        if (firstSnapshot) {
            firstSnapshot = false;
            if (parsed.pendingCommand != null && !parsed.pendingCommand.cmdId.isEmpty()
                    && Math.abs(now - parsed.pendingCommand.sentAt) > 10_000L) {
                lastHandledCmdId = parsed.pendingCommand.cmdId;
            }
        }
        if (shouldExecuteCommand(parsed.pendingCommand, deviceId, lastHandledCmdId, now)) {
            lastHandledCmdId = parsed.pendingCommand.cmdId;
            executeIncomingCommand(parsed.pendingCommand);
        }

        // Verify if currently controlled remote device is still online
        if (!controlledDeviceId.isEmpty() && !controlledDeviceId.equals(deviceId)) {
            DeviceState remote = findDevice(controlledDeviceId);
            if (remote == null) {
                controlledDeviceId = "";
                clearOptimistic();
            }
        }

        // Auto-attach to an actively playing remote device if local is idle and user didn't pin local
        boolean localPlaying = PlayerManager.getInstance().isPlaying();
        if (!localPlaying && controlledDeviceId.isEmpty()) {
            DeviceState activeRemote = findBestRemoteActive(now);
            if (activeRemote != null && activeRemote.updatedAt > localPinnedAt) {
                controlledDeviceId = activeRemote.id;
            }
        }

        DeviceState currentRemote = getControlledDevice();
        if (now > optimisticUntilMs || (currentRemote != null && optimisticUntilMs > 0L
                && currentRemote.updatedAt > optimisticBaseUpdatedAt + 50L)) {
            clearOptimistic();
        }
        syncRemoteTicker();
        notifyChanged();
    }

    private DeviceState findBestRemoteActive(long nowMs) {
        if (!activeDeviceId.isEmpty() && !activeDeviceId.equals(deviceId)) {
            DeviceState designated = findDevice(activeDeviceId);
            if (designated != null && designated.isOnlineAt(nowMs) && designated.playing && designated.track != null) {
                return designated;
            }
        }
        for (DeviceState d : onlineDevices) {
            if (!d.id.equals(deviceId) && d.isOnlineAt(nowMs) && d.playing && d.track != null) return d;
        }
        return null;
    }

    private void executeIncomingCommand(Command cmd) {
        PlayerManager pm = PlayerManager.getInstance();
        Log.i(TAG, "Executing remote command: " + cmd.action + " from " + cmd.fromName);
        switch (cmd.action) {
            case "play":
                claimLocalPlayback();
                pm.play();
                break;
            case "pause":
            case "stop_transfer":
                pm.pause();
                break;
            case "toggle":
                if (pm.isPlaying()) pm.pause();
                else { claimLocalPlayback(); pm.play(); }
                break;
            case "next":
                pm.playNext();
                break;
            case "prev":
                pm.playPrevious();
                break;
            case "seek":
                pm.seekTo((int) Math.max(0, cmd.value));
                break;
            case "shuffle":
                if (cmd.hasValue) pm.setShuffle(cmd.value > 0.5);
                else pm.toggleShuffle();
                break;
            case "repeat":
                if (cmd.hasValue) pm.setRepeatMode((int) Math.round(cmd.value));
                else pm.toggleRepeat();
                break;
            case "volume": {
                float v = (float) cmd.value;
                if (v > 0.02f) volumeBeforeMute = v;
                applySystemVolume(v);
                break;
            }
            case "mute": {
                boolean wantMute = cmd.value > 0.5;
                if (wantMute) {
                    float cur = readSystemVolume();
                    if (cur > 0.02f) volumeBeforeMute = cur;
                    applySystemVolume(0f);
                } else {
                    applySystemVolume(volumeBeforeMute > 0.02f ? volumeBeforeMute : 0.6f);
                }
                break;
            }
            case "play_queue_index": {
                claimLocalPlayback();
                int reqIdx = (int) Math.round(cmd.hasValue ? cmd.value : cmd.queueIndex);
                List<Song> q = pm.getQueue();
                int chosen = (reqIdx >= 0 && reqIdx < q.size()) ? reqIdx : -1;
                String hintVid = (cmd.track != null && !cmd.track.videoId.isEmpty()) ? cmd.track.videoId : "";
                if (!hintVid.isEmpty()) {
                    if (chosen >= 0) {
                        TrackInfo atChosen = songToTrackInfo(q.get(chosen));
                        if (atChosen == null || !hintVid.equals(atChosen.videoId)) {
                            for (int i = 0; i < q.size(); i++) {
                                TrackInfo ti = songToTrackInfo(q.get(i));
                                if (ti != null && hintVid.equals(ti.videoId)) { chosen = i; break; }
                            }
                        }
                    } else {
                        for (int i = 0; i < q.size(); i++) {
                            TrackInfo ti = songToTrackInfo(q.get(i));
                            if (ti != null && hintVid.equals(ti.videoId)) { chosen = i; break; }
                        }
                    }
                }
                if (chosen >= 0) pm.playQueueIndex(chosen);
                else if (cmd.track != null) {
                    Song s = cmd.track.toSong(context);
                    pm.playTransferred(s, Collections.singletonList(s), 0, true, cmd.sourceType, cmd.sourceName);
                }
                break;
            }
            case "enqueue_next":
                if (cmd.track != null) pm.enqueue(cmd.track.toSong(context), true);
                break;
            case "enqueue_end":
                if (cmd.track != null) pm.enqueue(cmd.track.toSong(context), false);
                break;
            case "move_queue": {
                List<Song> q = pm.getQueue();
                int from = cmd.fromIndex;
                int to = cmd.toIndex;
                if (!cmd.fromVideoId.isEmpty()) {
                    if (from < 0 || from >= q.size() || !cmd.fromVideoId.equals(songToTrackInfo(q.get(from)).videoId)) {
                        for (int i = 0; i < q.size(); i++) {
                            if (cmd.fromVideoId.equals(songToTrackInfo(q.get(i)).videoId)) { from = i; break; }
                        }
                    }
                }
                if (!cmd.toVideoId.isEmpty() && (to < 0 || to >= q.size())) {
                    for (int i = 0; i < q.size(); i++) {
                        if (cmd.toVideoId.equals(songToTrackInfo(q.get(i)).videoId)) { to = i; break; }
                    }
                }
                if (from >= 0 && to >= 0 && from < q.size() && to < q.size()) pm.moveQueueItem(from, to);
                break;
            }
            case "remove_queue": {
                List<Song> q = pm.getQueue();
                int remIdx = (int) Math.round(cmd.value);
                String hintVid = (cmd.track != null && !cmd.track.videoId.isEmpty()) ? cmd.track.videoId : "";
                if (!hintVid.isEmpty()) {
                    if (remIdx < 0 || remIdx >= q.size() || !hintVid.equals(songToTrackInfo(q.get(remIdx)).videoId)) {
                        for (int i = 0; i < q.size(); i++) {
                            if (hintVid.equals(songToTrackInfo(q.get(i)).videoId)) { remIdx = i; break; }
                        }
                    }
                }
                if (remIdx >= 0 && remIdx < q.size()) pm.removeQueueItem(remIdx);
                break;
            }
            case "clear_queue":
                pm.clearUpcoming();
                break;
            case "autoplay":
                pm.setAutoplay(cmd.value > 0.5);
                break;
            case "play_track":
            case "transfer_here":
                if (cmd.track != null) {
                    claimLocalPlayback();
                    List<Song> songs = new ArrayList<>();
                    java.util.Set<String> seenVids = new java.util.HashSet<>();
                    Song primary = cmd.track.toSong(context);
                    if (!cmd.queue.isEmpty()) {
                        for (TrackInfo t : cmd.queue) {
                            Song s = t.toSong(context);
                            songs.add(s);
                            if (!t.videoId.isEmpty()) seenVids.add(t.videoId);
                            if (!cmd.track.videoId.isEmpty() && cmd.track.videoId.equals(t.videoId)) primary = s;
                        }
                    }
                    if ("playlist".equalsIgnoreCase(cmd.sourceType) && cmd.sourceName != null && !cmd.sourceName.isEmpty()) {
                        try {
                            PlaylistManager plm = PlaylistManager.getInstance(context);
                            List<Song> resolved = plm.resolveSongs(cmd.sourceName, MusicScanner.scanAllMusic(context));
                            if (resolved != null && resolved.size() > songs.size()) {
                                int p0 = -1, p1 = -1;
                                String firstVid = !cmd.queue.isEmpty() ? cmd.queue.get(0).videoId : cmd.track.videoId;
                                String secondVid = cmd.queue.size() > 1 ? cmd.queue.get(1).videoId : "";
                                for (int i = 0; i < resolved.size(); i++) {
                                    String rv = songToTrackInfo(resolved.get(i)).videoId;
                                    if (p0 < 0 && !firstVid.isEmpty() && firstVid.equals(rv)) p0 = i;
                                    if (p1 < 0 && !secondVid.isEmpty() && secondVid.equals(rv)) p1 = i;
                                }
                                List<Song> ordered = new ArrayList<>(resolved);
                                if (p0 >= 0 && p1 >= 0 && p1 < p0) Collections.reverse(ordered);
                                for (Song r : ordered) {
                                    TrackInfo ri = songToTrackInfo(r);
                                    if (ri != null && !ri.videoId.isEmpty() && seenVids.contains(ri.videoId)) continue;
                                    if (ri != null && !ri.videoId.isEmpty()) seenVids.add(ri.videoId);
                                    songs.add(r);
                                }
                            }
                        } catch (Exception ignored) {}
                    }
                    if (songs.isEmpty()) songs.add(primary);
                    pm.playTransferred(primary, songs, cmd.positionMs, cmd.playing, cmd.sourceType, cmd.sourceName, cmd.shuffle);
                }
                break;
            default:
                break;
        }
        schedulePublish(120);
    }

    private void registerVolumeObserver() {
        unregisterVolumeObserver();
        lastObservedVolume = readSystemVolume();
        try {
            volumeObserver = new ContentObserver(handler) {
                @Override public void onChange(boolean selfChange) {
                    float cur = readSystemVolume();
                    if (Math.abs(cur - lastObservedVolume) >= 0.01f) {
                        lastObservedVolume = cur;
                        if (cur > 0.02f) volumeBeforeMute = cur;
                        schedulePublish(180);
                    }
                }
            };
            context.getContentResolver().registerContentObserver(Settings.System.CONTENT_URI, true, volumeObserver);
        } catch (Throwable ignored) {}
    }

    private void unregisterVolumeObserver() {
        if (volumeObserver != null) {
            try { context.getContentResolver().unregisterContentObserver(volumeObserver); } catch (Throwable ignored) {}
            volumeObserver = null;
        }
    }

    private void applySystemVolume(float normalized) {
        AudioManager am = (AudioManager) context.getSystemService(Context.AUDIO_SERVICE);
        if (am == null) return;
        int max = am.getStreamMaxVolume(AudioManager.STREAM_MUSIC);
        if (max <= 0) return;
        int target = Math.round(Math.max(0f, Math.min(1f, normalized)) * max);
        try { am.setStreamVolume(AudioManager.STREAM_MUSIC, target, 0); } catch (Exception ignored) {}
    }

    private float readSystemVolume() {
        AudioManager am = (AudioManager) context.getSystemService(Context.AUDIO_SERVICE);
        if (am == null) return 1f;
        int max = am.getStreamMaxVolume(AudioManager.STREAM_MUSIC);
        if (max <= 0) return 1f;
        return Math.max(0f, Math.min(1f, am.getStreamVolume(AudioManager.STREAM_MUSIC) / (float) max));
    }

    private void claimLocalPlayback() {
        boolean wasRemote = isControllingRemote();
        controlledDeviceId = "";
        localPinnedAt = nowMs();
        clearOptimistic();
        if (wasRemote) {
            syncRemoteTicker();
            notifyChanged();
        }
    }

    public void schedulePublish(long delayMs) {
        if (!started || connectDoc == null) return;
        handler.removeCallbacks(publishRunnable);
        handler.postDelayed(publishRunnable, delayMs);
    }

    public void publishLocalState(boolean force, boolean claimActive) {
        if (!started || connectDoc == null) return;
        long now = nowMs();
        PlayerManager pm = PlayerManager.getInstance();
        Song current = pm.getCurrentSong();
        boolean playing = pm.isPlaying();
        boolean isActive = claimActive || playing || deviceId.equals(activeDeviceId);
        try {
            JSONObject obj = new JSONObject();
            obj.put("id", deviceId);
            obj.put("name", deviceName);
            obj.put("platform", PLATFORM_ANDROID);
            obj.put("online", true);
            obj.put("active", isActive);
            obj.put("playing", playing);
            obj.put("loading", pm.isLoading());
            obj.put("positionMs", pm.getCurrentPosition());
            obj.put("durationMs", pm.getDuration());
            float vol = readSystemVolume();
            obj.put("volume", Math.round(vol * 100f) / 100.0);
            obj.put("muted", vol <= 0.001f);
            obj.put("shuffle", pm.isShuffle());
            obj.put("repeat", pm.getRepeatMode());
            obj.put("autoplay", pm.isAutoplay());
            obj.put("sourceType", pm.getSourceType());
            obj.put("sourceName", pm.getSourceName());
            if (current != null) {
                obj.put("track", songToTrackInfo(current).toJson());
                JSONArray queueArr = new JSONArray();
                List<Song> q = pm.getQueue();
                int qSize = q.size();
                int idx = (pm.getCurrentIndex() >= 0 && pm.getCurrentIndex() < qSize) ? pm.getCurrentIndex() : 0;
                int start = qSize <= MAX_SHARED_QUEUE ? 0 : Math.max(0, idx - 10);
                int mappedIdx = 0;
                if (qSize > 0) {
                    List<Integer> indices = new ArrayList<>();
                    java.util.Set<Integer> used = new java.util.HashSet<>();
                    for (int i = start; i < qSize && indices.size() < MAX_SHARED_QUEUE; i++) {
                        indices.add(i);
                        used.add(i);
                    }
                    if (pm.getRepeatMode() == 1 && indices.size() < MAX_SHARED_QUEUE) {
                        for (int i = 0; i < qSize && indices.size() < MAX_SHARED_QUEUE; i++) {
                            if (used.add(i)) indices.add(i);
                        }
                    }
                    for (int origIdx : indices) {
                        if (origIdx == idx) mappedIdx = queueArr.length();
                        queueArr.put(songToTrackInfo(q.get(origIdx)).toCompactJson());
                    }
                }
                obj.put("queue", queueArr);
                obj.put("queueIndex", mappedIdx);
                obj.put("queueOffset", start);
                obj.put("queueTotal", qSize);
            } else {
                obj.put("track", JSONObject.NULL);
                obj.put("queue", new JSONArray());
                obj.put("queueIndex", 0);
                obj.put("queueOffset", 0);
                obj.put("queueTotal", 0);
            }

            String signature = obj.toString();
            boolean changed = !signature.equals(lastPublishedSignature) || claimActive;
            if (!force && !changed && (now - lastPublishMs) < HEARTBEAT_INTERVAL_MS - 1000) {
                return;
            }
            if (changed || lastStateChangeMs <= 0L) {
                lastStateChangeMs = now;
            }
            lastPublishedSignature = signature;
            lastPublishMs = now;
            obj.put("updatedAt", lastStateChangeMs);
            obj.put("heartbeatAt", now);

            Map<String, Object> patch = new HashMap<>();
            patch.put("dev_" + safeKey(deviceId), obj.toString());
            if (claimActive || playing) {
                patch.put("activeDeviceId", deviceId);
                patch.put("activeUpdatedAt", now);
            }
            connectDoc.set(patch, SetOptions.merge());
        } catch (Exception error) {
            Log.w(TAG, "No se pudo publicar el estado de Connect", error);
        }
    }

    private void publishOffline() {
        try {
            long now = nowMs();
            JSONObject obj = new JSONObject();
            obj.put("id", deviceId);
            obj.put("name", deviceName);
            obj.put("platform", PLATFORM_ANDROID);
            obj.put("online", false);
            obj.put("active", false);
            obj.put("playing", false);
            obj.put("updatedAt", now);
            obj.put("heartbeatAt", 0L);
            Map<String, Object> patch = new HashMap<>();
            patch.put("dev_" + safeKey(deviceId), obj.toString());
            connectDoc.set(patch, SetOptions.merge());
        } catch (Exception ignored) {}
    }

    public TrackInfo songToTrackInfo(Song song) {
        if (song == null) return null;
        String videoId = song.isOnline() ? song.getVideoId() : PlaylistManager.getInstance(context).videoIdFor(song.getPath());
        if (videoId == null) videoId = "";
        String thumb = "";
        if (!videoId.isEmpty()) {
            thumb = song.isOnline() ? song.getCoverPath() : ("https://i.ytimg.com/vi/" + videoId + "/hqdefault.jpg");
        }
        return new TrackInfo(videoId, song.getTitle(), song.getArtist(), song.getAlbum(),
                (int) Math.max(0L, song.getDuration()), thumb, videoId.isEmpty());
    }

    // ── Public UI & Control API ───────────────────────────────────────────

    public boolean isControllingRemote() {
        return !controlledDeviceId.isEmpty() && !controlledDeviceId.equals(deviceId) && findDevice(controlledDeviceId) != null;
    }

    public DeviceState getControlledDevice() {
        if (controlledDeviceId.isEmpty() || controlledDeviceId.equals(deviceId)) return null;
        return findDevice(controlledDeviceId);
    }

    public List<DeviceState> getAvailableDevices() {
        long now = nowMs();
        List<DeviceState> result = new ArrayList<>();
        boolean hasSelf = false;
        for (DeviceState d : onlineDevices) {
            if (d.id.equals(deviceId)) hasSelf = true;
            if (d.isOnlineAt(now)) result.add(d);
        }
        if (!hasSelf) {
            PlayerManager pm = PlayerManager.getInstance();
            Song current = pm.getCurrentSong();
            result.add(0, new DeviceState(
                    deviceId, deviceName, PLATFORM_ANDROID, true, !isControllingRemote(),
                    pm.isPlaying(), pm.isLoading(), pm.getCurrentPosition(), pm.getDuration(),
                    readSystemVolume(), false, pm.isShuffle(), pm.getRepeatMode(),
                    pm.getSourceType(), pm.getSourceName(), now, now,
                    current == null ? null : songToTrackInfo(current), Collections.emptyList(), 0));
        }
        return result;
    }

    public int getOtherOnlineCount() {
        long now = nowMs();
        int count = 0;
        for (DeviceState d : onlineDevices) {
            if (!d.id.equals(deviceId) && d.isOnlineAt(now)) count++;
        }
        return count;
    }

    public DeviceState findDevice(String id) {
        if (id == null || id.isEmpty()) return null;
        for (DeviceState d : onlineDevices) if (id.equals(d.id)) return d;
        return null;
    }

    public TrackInfo getDisplayTrack() {
        DeviceState remote = getControlledDevice();
        if (remote != null) {
            if (optimisticTrack != null && nowMs() < optimisticUntilMs) return optimisticTrack;
            return remote.track;
        }
        Song local = PlayerManager.getInstance().getCurrentSong();
        return local == null ? null : songToTrackInfo(local);
    }

    public Song getDisplaySong() {
        DeviceState remote = getControlledDevice();
        if (remote == null) return PlayerManager.getInstance().getCurrentSong();
        TrackInfo ti = getDisplayTrack();
        return ti == null ? null : ti.toSong(context);
    }

    public List<Song> getDisplayQueue() {
        DeviceState remote = getControlledDevice();
        if (remote == null) return PlayerManager.getInstance().getQueue();
        List<TrackInfo> src = (optimisticQueue != null && nowMs() < optimisticUntilMs)
                ? optimisticQueue : remote.queue;
        List<Song> out = new ArrayList<>();
        if (src != null) {
            for (TrackInfo t : src) if (t != null) out.add(t.toSong(context));
        }
        if (out.isEmpty()) {
            TrackInfo cur = getDisplayTrack();
            if (cur != null) out.add(cur.toSong(context));
        }
        return out;
    }

    public List<TrackInfo> getDisplayQueueInfo() {
        DeviceState remote = getControlledDevice();
        if (remote == null) return Collections.emptyList();
        if (optimisticQueue != null && nowMs() < optimisticUntilMs) return new ArrayList<>(optimisticQueue);
        List<TrackInfo> out = new ArrayList<>(remote.queue);
        if (out.isEmpty() && remote.track != null) out.add(remote.track);
        return out;
    }

    public int getDisplayQueueIndex() {
        DeviceState remote = getControlledDevice();
        if (remote == null) return PlayerManager.getInstance().getCurrentIndex();
        List<TrackInfo> q = getDisplayQueueInfo();
        if (q.isEmpty()) return -1;
        int idx = (optimisticQueueIndex != null && nowMs() < optimisticUntilMs)
                ? optimisticQueueIndex : remote.queueIndex;
        return Math.max(0, Math.min(idx, q.size() - 1));
    }

    public int getDisplayQueueOffset() {
        DeviceState remote = getControlledDevice();
        return remote == null ? 0 : remote.queueOffset;
    }

    public int getDisplayQueueTotal() {
        DeviceState remote = getControlledDevice();
        if (remote == null) return PlayerManager.getInstance().getQueue().size();
        int shown = getDisplayQueueInfo().size();
        return Math.max(shown, remote.queueTotal);
    }

    public boolean isDisplayAutoplay() {
        DeviceState remote = getControlledDevice();
        if (remote == null) return PlayerManager.getInstance().isAutoplay();
        if (optimisticAutoplay != null && nowMs() < optimisticUntilMs) return optimisticAutoplay;
        return remote.autoplay;
    }

    public String getDisplaySourceType() {
        DeviceState remote = getControlledDevice();
        if (remote == null) return PlayerManager.getInstance().getSourceType();
        return remote.sourceType;
    }

    public String getDisplaySourceName() {
        DeviceState remote = getControlledDevice();
        if (remote == null) return PlayerManager.getInstance().getSourceName();
        return remote.sourceName;
    }

    public boolean isDisplayPlaying() {
        DeviceState remote = getControlledDevice();
        if (remote == null) return PlayerManager.getInstance().isPlaying();
        if (optimisticPlaying != null && nowMs() < optimisticUntilMs) return optimisticPlaying;
        return remote.playing;
    }

    public boolean isDisplayLoading() {
        DeviceState remote = getControlledDevice();
        if (remote == null) return PlayerManager.getInstance().isLoading();
        return remote.loading;
    }

    public int getDisplayPositionMs() {
        DeviceState remote = getControlledDevice();
        if (remote == null) return PlayerManager.getInstance().getCurrentPosition();
        if (optimisticPositionMs != null && nowMs() < optimisticUntilMs) return optimisticPositionMs;
        return remote.estimatedPositionMs(nowMs());
    }

    public int getDisplayDurationMs() {
        DeviceState remote = getControlledDevice();
        if (remote == null) return PlayerManager.getInstance().getDuration();
        return remote.durationMs > 0 ? remote.durationMs : (remote.track == null ? 0 : remote.track.durationMs);
    }

    public float getDisplayVolume() {
        DeviceState remote = getControlledDevice();
        if (remote == null) return readSystemVolume();
        if (optimisticVolume != null && nowMs() < optimisticUntilMs) return optimisticVolume;
        return remote.volume;
    }

    public boolean isDisplayShuffle() {
        DeviceState remote = getControlledDevice();
        if (remote == null) return PlayerManager.getInstance().isShuffle();
        if (optimisticShuffle != null && nowMs() < optimisticUntilMs) return optimisticShuffle;
        return remote.shuffle;
    }

    public int getDisplayRepeat() {
        DeviceState remote = getControlledDevice();
        if (remote == null) return PlayerManager.getInstance().getRepeatMode();
        if (optimisticRepeat != null && nowMs() < optimisticUntilMs) return optimisticRepeat;
        return remote.repeat;
    }

    // ── Remote & Transfer Commands ────────────────────────────────────────

    public void togglePlayPause() {
        DeviceState remote = getControlledDevice();
        if (remote == null) { PlayerManager.getInstance().togglePlayPause(); return; }
        boolean next = !isDisplayPlaying();
        setOptimistic();
        optimisticPlaying = next;
        optimisticPositionMs = getDisplayPositionMs();
        sendCommand(remote.id, next ? "play" : "pause", 0, null, null, 0, 0, next, "", "");
        syncRemoteTicker();
        notifyChanged();
    }

    public void playNext() {
        DeviceState remote = getControlledDevice();
        if (remote == null) { PlayerManager.getInstance().playNext(); return; }
        sendCommand(remote.id, "next", 0, null, null, 0, 0, true, "", "");
    }

    public void playPrevious() {
        DeviceState remote = getControlledDevice();
        if (remote == null) { PlayerManager.getInstance().playPrevious(); return; }
        sendCommand(remote.id, "prev", 0, null, null, 0, 0, true, "", "");
    }

    public void seekTo(int positionMs) {
        DeviceState remote = getControlledDevice();
        if (remote == null) { PlayerManager.getInstance().seekTo(positionMs); return; }
        int clamped = Math.max(0, positionMs);
        setOptimistic();
        optimisticPositionMs = clamped;
        sendCommand(remote.id, "seek", clamped, null, null, 0, clamped, isDisplayPlaying(), "", "");
        notifyChanged();
    }

    public void setRemoteVolume(float volume) {
        DeviceState remote = getControlledDevice();
        if (remote == null) { applySystemVolume(volume); return; }
        float clamped = Math.max(0f, Math.min(1f, volume));
        setOptimistic();
        optimisticVolume = clamped;
        optimisticMuted = clamped <= 0.001f;
        sendCommand(remote.id, "volume", clamped, null, null, 0, 0, true, "", "");
        notifyChanged();
    }

    public boolean toggleShuffle() {
        DeviceState remote = getControlledDevice();
        if (remote == null) return PlayerManager.getInstance().toggleShuffle();
        boolean next = !isDisplayShuffle();
        setOptimistic();
        optimisticShuffle = next;
        sendCommand(remote.id, "shuffle", next ? 1 : 0, null, null, 0, 0, true, "", "");
        notifyChanged();
        return next;
    }

    public int toggleRepeat() {
        DeviceState remote = getControlledDevice();
        if (remote == null) return PlayerManager.getInstance().toggleRepeat();
        int next = (getDisplayRepeat() + 1) % 3;
        setOptimistic();
        optimisticRepeat = next;
        sendCommand(remote.id, "repeat", next, null, null, 0, 0, true, "", "");
        notifyChanged();
        return next;
    }

    /** Plays a song on the currently selected output device (remote or local). */
    public void playSong(Song song, List<Song> queue, String sourceType, String sourceName) {
        playSong(song, queue, sourceType, sourceName, null);
    }

    public void playSong(Song song, List<Song> queue, String sourceType, String sourceName, Boolean forceShuffle) {
        if (song == null) return;
        DeviceState remote = getControlledDevice();
        if (remote == null) {
            PlayerManager pm = PlayerManager.getInstance();
            pm.setPlaybackSource(sourceType, sourceName);
            if (forceShuffle != null) pm.setShuffle(forceShuffle);
            pm.playSong(song, queue);
            return;
        }
        TrackInfo info = songToTrackInfo(song);
        if (info.localOnly) {
            claimLocalPlayback();
            PlayerManager pm = PlayerManager.getInstance();
            pm.setPlaybackSource(sourceType, sourceName);
            if (forceShuffle != null) pm.setShuffle(forceShuffle);
            pm.playSong(song, queue);
            emitMessage(Tr.t("Esta pista solo está en este dispositivo; se reproduce aquí."));
            return;
        }
        List<TrackInfo> portableQueue = new ArrayList<>();
        int targetIndex = 0;
        if (queue != null && !queue.isEmpty()) {
            int foundIdx = 0;
            for (int i = 0; i < queue.size(); i++) {
                if (song.getPath().equals(queue.get(i).getPath())) { foundIdx = i; break; }
            }
            int start = queue.size() <= MAX_SHARED_QUEUE
                    ? 0
                    : Math.max(0, Math.min(foundIdx - 10, Math.max(0, queue.size() - MAX_SHARED_QUEUE)));
            for (int i = start; i < queue.size() && portableQueue.size() < MAX_SHARED_QUEUE; i++) {
                TrackInfo item = songToTrackInfo(queue.get(i));
                if (!item.localOnly) {
                    if (song.getPath().equals(queue.get(i).getPath())) targetIndex = portableQueue.size();
                    portableQueue.add(item);
                }
            }
        }
        if (portableQueue.isEmpty()) portableQueue.add(info);
        setOptimistic();
        optimisticPlaying = true;
        optimisticPositionMs = 0;
        optimisticTrack = info;
        optimisticQueue = new ArrayList<>(portableQueue);
        optimisticQueueIndex = targetIndex;
        if (forceShuffle != null) optimisticShuffle = forceShuffle;
        sendCommand(remote.id, "play_track", 0, info, portableQueue, targetIndex, 0, true,
                sourceType, sourceName, -1, -1, 0, forceShuffle);
        notifyChanged();
    }

    public void playQueueIndex(int localIndex) {
        DeviceState remote = getControlledDevice();
        if (remote == null) { PlayerManager.getInstance().playQueueIndex(localIndex); return; }
        List<TrackInfo> q = getDisplayQueueInfo();
        if (localIndex < 0 || localIndex >= q.size()) return;
        TrackInfo target = q.get(localIndex);
        int offset = getDisplayQueueOffset();
        setOptimistic();
        optimisticTrack = target;
        optimisticQueueIndex = localIndex;
        optimisticPlaying = true;
        optimisticPositionMs = 0;
        sendCommand(remote.id, "play_queue_index", offset + localIndex, target, null, 0, 0, true,
                "", "", -1, -1, offset, null);
        syncRemoteTicker();
        notifyChanged();
    }

    public void moveQueueItem(int fromLocal, int toLocal) {
        DeviceState remote = getControlledDevice();
        if (remote == null) { PlayerManager.getInstance().moveQueueItem(fromLocal, toLocal); return; }
        List<TrackInfo> q = new ArrayList<>(getDisplayQueueInfo());
        if (fromLocal < 0 || toLocal < 0 || fromLocal >= q.size() || toLocal >= q.size() || fromLocal == toLocal) return;
        int playing = getDisplayQueueIndex();
        TrackInfo moved = q.remove(fromLocal);
        q.add(toLocal, moved);
        if (fromLocal == playing) playing = toLocal;
        else if (fromLocal < playing && playing <= toLocal) playing--;
        else if (toLocal <= playing && playing < fromLocal) playing++;
        int offset = getDisplayQueueOffset();
        TrackInfo neighbor = (toLocal == 0 && q.size() > 1) ? q.get(1) : (toLocal > 0 ? q.get(toLocal - 1) : null);
        setOptimistic();
        optimisticQueue = q;
        optimisticQueueIndex = playing;
        sendCommand(remote.id, "move_queue", 0, null, null, 0, 0, true,
                "", "", offset + fromLocal, offset + toLocal,
                moved != null ? moved.videoId : "",
                neighbor != null ? neighbor.videoId : "",
                offset, null);
        notifyChanged();
    }

    public void removeQueueItem(int localIndex) {
        DeviceState remote = getControlledDevice();
        if (remote == null) { PlayerManager.getInstance().removeQueueItem(localIndex); return; }
        List<TrackInfo> q = new ArrayList<>(getDisplayQueueInfo());
        int playing = getDisplayQueueIndex();
        if (localIndex < 0 || localIndex >= q.size() || localIndex == playing) return;
        TrackInfo removed = q.remove(localIndex);
        if (localIndex < playing) playing--;
        int offset = getDisplayQueueOffset();
        setOptimistic();
        optimisticQueue = q;
        optimisticQueueIndex = playing;
        sendCommand(remote.id, "remove_queue", offset + localIndex, removed, null, 0, 0, true,
                "", "", -1, -1, offset, null);
        notifyChanged();
    }

    public void clearQueue() {
        DeviceState remote = getControlledDevice();
        if (remote == null) { PlayerManager.getInstance().clearUpcoming(); return; }
        TrackInfo cur = getDisplayTrack();
        setOptimistic();
        optimisticQueue = cur == null ? new ArrayList<>() : new ArrayList<>(Collections.singletonList(cur));
        optimisticQueueIndex = cur == null ? -1 : 0;
        sendCommand(remote.id, "clear_queue", 0, null, null, 0, 0, true, "", "");
        notifyChanged();
    }

    public void enqueueSong(Song song, boolean playNext) {
        if (song == null) return;
        DeviceState remote = getControlledDevice();
        if (remote == null) { PlayerManager.getInstance().enqueue(song, playNext); return; }
        TrackInfo info = songToTrackInfo(song);
        if (info == null || info.localOnly) {
            emitMessage(Tr.t("Esta canción es solo local y no se puede enviar a otro dispositivo."));
            return;
        }
        List<TrackInfo> q = new ArrayList<>(getDisplayQueueInfo());
        int playing = getDisplayQueueIndex();
        if (playNext) q.add(Math.max(0, Math.min(playing + 1, q.size())), info);
        else q.add(info);
        setOptimistic();
        optimisticQueue = q;
        optimisticQueueIndex = playing;
        sendCommand(remote.id, playNext ? "enqueue_next" : "enqueue_end", 0, info, null, 0, 0, true, "", "");
        notifyChanged();
    }

    public void setAutoplay(boolean enabled) {
        DeviceState remote = getControlledDevice();
        if (remote == null) {
            PlayerManager.getInstance().setAutoplay(enabled);
            schedulePublish(200);
            return;
        }
        setOptimistic();
        optimisticAutoplay = enabled;
        sendCommand(remote.id, "autoplay", enabled ? 1 : 0, null, null, 0, 0, true, "", "");
        notifyChanged();
    }

    /**
     * Switches playback/control to [targetDeviceId].
     * - Selecting this device pulls playback here and pauses the previous remote device.
     * - Selecting another device transfers local playback (if any) there, or attaches remote controls.
     */
    public void selectDevice(String targetDeviceId) {
        if (targetDeviceId == null || targetDeviceId.isEmpty()) return;
        PlayerManager pm = PlayerManager.getInstance();
        long now = nowMs();

        if (targetDeviceId.equals(deviceId)) {
            DeviceState previousRemote = getControlledDevice();
            controlledDeviceId = "";
            localPinnedAt = now;
            clearOptimistic();
            if (previousRemote != null && previousRemote.track != null) {
                if (previousRemote.track.localOnly) {
                    emitMessage(Tr.t("Esa pista solo existe localmente en ") + previousRemote.name);
                } else {
                    int pos = previousRemote.estimatedPositionMs(now);
                    boolean wasPlaying = previousRemote.playing;
                    sendCommand(previousRemote.id, "stop_transfer", 0, null, null, 0, 0, false, "", "");
                    List<Song> songs = new ArrayList<>();
                    for (TrackInfo t : previousRemote.queue) {
                        if (!t.localOnly) songs.add(t.toSong(context));
                    }
                    Song primary = previousRemote.track.toSong(context);
                    if (songs.isEmpty()) songs.add(primary);
                    pm.playTransferred(primary, songs, pos, wasPlaying, previousRemote.sourceType, previousRemote.sourceName);
                    publishLocalState(true, true);
                }
            } else {
                publishLocalState(true, true);
            }
            syncRemoteTicker();
            notifyChanged();
            return;
        }

        DeviceState target = findDevice(targetDeviceId);
        if (target == null) return;

        // If switching from another remote device, pause the old one and transfer its track to target
        DeviceState currentRemote = getControlledDevice();
        if (currentRemote != null && !currentRemote.id.equals(targetDeviceId)) {
            if (currentRemote.playing && currentRemote.track != null && !currentRemote.track.localOnly) {
                int pos = currentRemote.estimatedPositionMs(now);
                sendCommand(currentRemote.id, "stop_transfer", 0, null, null, 0, 0, false, "", "");
                sendCommand(targetDeviceId, "transfer_here", 0, currentRemote.track, currentRemote.queue,
                        currentRemote.queueIndex, pos, true, currentRemote.sourceType, currentRemote.sourceName);
            }
            controlledDeviceId = targetDeviceId;
            clearOptimistic();
            syncRemoteTicker();
            notifyChanged();
            return;
        }

        // Switching from THIS device to target
        Song localSong = pm.getCurrentSong();
        boolean localActive = localSong != null && (pm.isPlaying() || target.track == null);
        if (localActive) {
            TrackInfo info = songToTrackInfo(localSong);
            if (info.localOnly) {
                if (target.track != null) {
                    pm.pause();
                    controlledDeviceId = targetDeviceId;
                    emitMessage(Tr.t("Controlando ") + target.name);
                } else {
                    emitMessage(Tr.t("Esta canción es solo local y no se puede transferir a otro dispositivo."));
                    return;
                }
            } else {
                int pos = pm.getCurrentPosition();
                boolean wasPlaying = pm.isPlaying();
                List<TrackInfo> portableQueue = new ArrayList<>();
                List<Song> q = pm.getQueue();
                int idx = Math.max(0, pm.getCurrentIndex());
                int start = Math.max(0, idx - 2);
                int targetIndex = 0;
                for (int i = start; i < q.size() && portableQueue.size() < MAX_SHARED_QUEUE; i++) {
                    TrackInfo item = songToTrackInfo(q.get(i));
                    if (!item.localOnly) {
                        if (i == idx) targetIndex = portableQueue.size();
                        portableQueue.add(item);
                    }
                }
                if (portableQueue.isEmpty()) portableQueue.add(info);
                pm.pause();
                sendCommand(targetDeviceId, "transfer_here", 0, info, portableQueue, targetIndex, pos,
                        wasPlaying || true, pm.getSourceType(), pm.getSourceName());
                controlledDeviceId = targetDeviceId;
                setOptimistic();
                optimisticPlaying = true;
                optimisticPositionMs = pos;
                publishLocalState(true, false);
            }
        } else {
            controlledDeviceId = targetDeviceId;
            clearOptimistic();
        }
        syncRemoteTicker();
        notifyChanged();
    }

    private void sendCommand(String targetDeviceId, String action, double value, TrackInfo track,
                             List<TrackInfo> queue, int queueIndex, int positionMs, boolean playing,
                             String sourceType, String sourceName) {
        sendCommand(targetDeviceId, action, value, track, queue, queueIndex, positionMs, playing,
                sourceType, sourceName, -1, -1, 0, null);
    }

    private void sendCommand(String targetDeviceId, String action, double value, TrackInfo track,
                             List<TrackInfo> queue, int queueIndex, int positionMs, boolean playing,
                             String sourceType, String sourceName,
                             int fromIndex, int toIndex, int queueOffset, Boolean shuffle) {
        sendCommand(targetDeviceId, action, value, track, queue, queueIndex, positionMs, playing,
                sourceType, sourceName, fromIndex, toIndex, "", "", queueOffset, shuffle);
    }

    private void sendCommand(String targetDeviceId, String action, double value, TrackInfo track,
                             List<TrackInfo> queue, int queueIndex, int positionMs, boolean playing,
                             String sourceType, String sourceName,
                             int fromIndex, int toIndex, String fromVideoId, String toVideoId,
                             int queueOffset, Boolean shuffle) {
        if (!started || connectDoc == null || targetDeviceId == null || targetDeviceId.isEmpty()) return;
        try {
            long now = nowMs();
            JSONObject cmd = new JSONObject();
            cmd.put("cmdId", UUID.randomUUID().toString());
            cmd.put("fromId", deviceId);
            cmd.put("fromName", deviceName);
            cmd.put("fromPlatform", PLATFORM_ANDROID);
            cmd.put("action", action);
            cmd.put("value", value);
            cmd.put("positionMs", Math.max(0, positionMs));
            cmd.put("playing", playing);
            cmd.put("queueIndex", Math.max(0, queueIndex));
            cmd.put("sourceType", sourceType == null ? "" : sourceType);
            cmd.put("sourceName", sourceName == null ? "" : sourceName);
            cmd.put("sentAt", now);
            if (fromIndex >= 0) cmd.put("fromIndex", fromIndex);
            if (toIndex >= 0) cmd.put("toIndex", toIndex);
            if (fromVideoId != null && !fromVideoId.isEmpty()) cmd.put("fromVideoId", fromVideoId);
            if (toVideoId != null && !toVideoId.isEmpty()) cmd.put("toVideoId", toVideoId);
            if (queueOffset > 0) cmd.put("queueOffset", queueOffset);
            if (shuffle != null) cmd.put("shuffle", shuffle);
            if (track != null) cmd.put("track", track.toJson());
            if (queue != null && !queue.isEmpty()) {
                JSONArray arr = new JSONArray();
                for (TrackInfo t : queue) arr.put(t.toCompactJson());
                cmd.put("queue", arr);
            }
            Map<String, Object> patch = new HashMap<>();
            patch.put("cmd_" + safeKey(targetDeviceId), cmd.toString());
            if ("transfer_here".equals(action) || "play_track".equals(action)) {
                patch.put("activeDeviceId", targetDeviceId);
                patch.put("activeUpdatedAt", now);
            }
            connectDoc.set(patch, SetOptions.merge());
        } catch (Exception error) {
            Log.w(TAG, "No se pudo enviar comando Connect", error);
        }
    }

    private void setOptimistic() {
        DeviceState remote = getControlledDevice();
        optimisticBaseUpdatedAt = remote == null ? 0L : remote.updatedAt;
        optimisticUntilMs = nowMs() + OPTIMISTIC_TTL_MS;
    }

    private void clearOptimistic() {
        optimisticPlaying = null;
        optimisticPositionMs = null;
        optimisticVolume = null;
        optimisticMuted = null;
        optimisticShuffle = null;
        optimisticRepeat = null;
        optimisticAutoplay = null;
        optimisticTrack = null;
        optimisticQueue = null;
        optimisticQueueIndex = null;
        optimisticUntilMs = 0L;
        optimisticBaseUpdatedAt = 0L;
    }

    public void addListener(Listener listener) {
        if (listener == null || listeners.contains(listener)) return;
        listeners.add(listener);
        syncRemoteTicker();
    }

    public void removeListener(Listener listener) {
        listeners.remove(listener);
        syncRemoteTicker();
    }

    private void syncRemoteTicker() {
        handler.removeCallbacks(remoteProgressTicker);
        if (!listeners.isEmpty() && isControllingRemote() && isDisplayPlaying()) {
            handler.postDelayed(remoteProgressTicker, 450);
        }
    }

    private void notifyChanged() {
        handler.post(() -> {
            for (Listener l : new ArrayList<>(listeners)) l.onConnectStateChanged();
        });
    }

    private void emitMessage(String msg) {
        handler.post(() -> {
            for (Listener l : new ArrayList<>(listeners)) l.onConnectMessage(msg);
        });
    }
}
