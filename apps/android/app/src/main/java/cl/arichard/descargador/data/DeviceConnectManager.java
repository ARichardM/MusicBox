package cl.arichard.descargador.data;

import android.content.Context;
import android.media.AudioManager;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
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
    public static final long DEVICE_ONLINE_WINDOW_MS = 65_000L;
    public static final long COMMAND_MAX_AGE_MS = 35_000L;
    private static final long OPTIMISTIC_TTL_MS = 2_400L;
    private static final int MAX_SHARED_QUEUE = 25;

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
            if (!thumbnail.isEmpty()) return thumbnail;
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
        public final String sourceType;
        public final String sourceName;
        public final long updatedAt;
        public final long heartbeatAt;
        public final TrackInfo track;
        public final List<TrackInfo> queue;
        public final int queueIndex;

        public DeviceState(String id, String name, String platform, boolean online, boolean active,
                           boolean playing, boolean loading, int positionMs, int durationMs,
                           float volume, boolean muted, boolean shuffle, int repeat,
                           String sourceType, String sourceName, long updatedAt, long heartbeatAt,
                           TrackInfo track, List<TrackInfo> queue, int queueIndex) {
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
            this.sourceType = sourceType == null ? "songs" : sourceType;
            this.sourceName = sourceName == null ? "" : sourceName;
            this.updatedAt = updatedAt;
            this.heartbeatAt = heartbeatAt;
            this.track = track;
            this.queue = queue == null ? Collections.emptyList() : queue;
            this.queueIndex = queueIndex;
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
                    obj.optInt("repeat", 1),
                    obj.optString("sourceType", "songs"),
                    obj.optString("sourceName", ""),
                    obj.optLong("updatedAt", 0L),
                    obj.optLong("heartbeatAt", obj.optLong("updatedAt", 0L)),
                    track,
                    queue,
                    obj.optInt("queueIndex", 0)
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
        public final TrackInfo track;
        public final List<TrackInfo> queue;
        public final int queueIndex;
        public final int positionMs;
        public final boolean playing;
        public final String sourceType;
        public final String sourceName;
        public final long sentAt;

        public Command(String cmdId, String fromId, String fromName, String fromPlatform, String action,
                       double value, TrackInfo track, List<TrackInfo> queue, int queueIndex,
                       int positionMs, boolean playing, String sourceType, String sourceName, long sentAt) {
            this.cmdId = cmdId == null ? "" : cmdId;
            this.fromId = fromId == null ? "" : fromId;
            this.fromName = fromName == null ? "" : fromName;
            this.fromPlatform = normalizePlatform(fromPlatform);
            this.action = action == null ? "" : action;
            this.value = value;
            this.track = track;
            this.queue = queue == null ? Collections.emptyList() : queue;
            this.queueIndex = queueIndex;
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
            return new Command(
                    id,
                    obj.optString("fromId", ""),
                    obj.optString("fromName", ""),
                    obj.optString("fromPlatform", ""),
                    action,
                    obj.optDouble("value", 0.0),
                    TrackInfo.fromJson(obj.optJSONObject("track")),
                    queue,
                    obj.optInt("queueIndex", 0),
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
        if (cmd.sentAt <= 0 || (nowMs - cmd.sentAt) > COMMAND_MAX_AGE_MS) return false;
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
    private String lastHandledCmdId = "";
    private String lastPublishedSignature = "";
    private long lastPublishMs;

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
    private long optimisticUntilMs;

    private final Runnable publishRunnable = () -> publishLocalState(false, false);
    private final Runnable heartbeatRunnable = new Runnable() {
        @Override public void run() {
            if (!started) return;
            if (foreground || PlayerManager.getInstance().isPlaying()) {
                publishLocalState(true, false);
                handler.postDelayed(this, HEARTBEAT_INTERVAL_MS);
            }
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
            if (System.currentTimeMillis() - lastPublishMs > 12_000L && PlayerManager.getInstance().isPlaying()) {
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
        PlayerManager.getInstance().addListener(localPlaybackListener);
        ensureListenerState();
        publishLocalState(true, false);
        handler.removeCallbacks(heartbeatRunnable);
        handler.postDelayed(heartbeatRunnable, HEARTBEAT_INTERVAL_MS);
    }

    public void setAppForeground(boolean fg) {
        if (this.foreground == fg) return;
        this.foreground = fg;
        handler.post(() -> {
            if (!started) return;
            ensureListenerState();
            if (fg) {
                publishLocalState(true, false);
                handler.removeCallbacks(heartbeatRunnable);
                handler.postDelayed(heartbeatRunnable, HEARTBEAT_INTERVAL_MS);
            }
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
        started = false;
        connectDoc = null;
        onlineDevices.clear();
        controlledDeviceId = "";
        activeDeviceId = "";
        clearOptimistic();
        notifyChanged();
    }

    private void ensureListenerState() {
        if (!started || connectDoc == null) return;
        boolean shouldWatch = foreground || PlayerManager.getInstance().isPlaying();
        if (shouldWatch && registration == null) {
            final DocumentReference watched = connectDoc;
            registration = watched.addSnapshotListener((snapshot, error) -> {
                if (error != null || snapshot == null || !watched.equals(connectDoc)) return;
                Map<String, Object> data = snapshot.exists() ? snapshot.getData() : Collections.emptyMap();
                handleSnapshot(data);
            });
        } else if (!shouldWatch && registration != null) {
            registration.remove();
            registration = null;
            handler.removeCallbacks(heartbeatRunnable);
        }
    }

    private void handleSnapshot(Map<String, Object> fields) {
        long now = System.currentTimeMillis();
        ConnectSnapshot parsed = parseConnectDocument(fields, deviceId, now);
        onlineDevices = parsed.onlineDevices;
        activeDeviceId = parsed.activeDeviceId;
        activeUpdatedAt = parsed.activeUpdatedAt;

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

        if (System.currentTimeMillis() > optimisticUntilMs) clearOptimistic();
        syncRemoteTicker();
        notifyChanged();
    }

    private DeviceState findBestRemoteActive(long nowMs) {
        if (!activeDeviceId.isEmpty() && !activeDeviceId.equals(deviceId)) {
            DeviceState designated = findDevice(activeDeviceId);
            if (designated != null && designated.isOnlineAt(nowMs) && (designated.playing || designated.track != null)) {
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
                pm.toggleShuffle();
                break;
            case "repeat":
                pm.toggleRepeat();
                break;
            case "volume":
                applySystemVolume((float) cmd.value);
                break;
            case "mute":
                applySystemVolume(cmd.value > 0 ? 0f : 0.6f);
                break;
            case "play_queue_index":
                pm.playQueueIndex((int) cmd.value);
                break;
            case "play_track":
            case "transfer_here":
                if (cmd.track != null) {
                    claimLocalPlayback();
                    List<Song> songs = new ArrayList<>();
                    Song primary = cmd.track.toSong(context);
                    if (!cmd.queue.isEmpty()) {
                        for (TrackInfo t : cmd.queue) songs.add(t.toSong(context));
                    }
                    if (songs.isEmpty()) songs.add(primary);
                    pm.playTransferred(primary, songs, cmd.positionMs, cmd.playing, cmd.sourceType, cmd.sourceName);
                }
                break;
            default:
                break;
        }
        schedulePublish(120);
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
        localPinnedAt = System.currentTimeMillis();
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
        long now = System.currentTimeMillis();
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
            obj.put("sourceType", pm.getSourceType());
            obj.put("sourceName", pm.getSourceName());
            if (current != null) {
                obj.put("track", songToTrackInfo(current).toJson());
                JSONArray queueArr = new JSONArray();
                List<Song> q = pm.getQueue();
                int idx = Math.max(0, pm.getCurrentIndex());
                int start = Math.max(0, idx - 3);
                int end = Math.min(q.size(), start + MAX_SHARED_QUEUE);
                for (int i = start; i < end; i++) {
                    queueArr.put(songToTrackInfo(q.get(i)).toJson());
                }
                obj.put("queue", queueArr);
                obj.put("queueIndex", Math.max(0, idx - start));
            } else {
                obj.put("track", JSONObject.NULL);
                obj.put("queue", new JSONArray());
                obj.put("queueIndex", 0);
            }

            String signature = obj.toString();
            if (!force && signature.equals(lastPublishedSignature) && (now - lastPublishMs) < HEARTBEAT_INTERVAL_MS - 1000) {
                return;
            }
            lastPublishedSignature = signature;
            lastPublishMs = now;
            obj.put("updatedAt", now);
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
            long now = System.currentTimeMillis();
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
        long now = System.currentTimeMillis();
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
        long now = System.currentTimeMillis();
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
        if (remote != null) return remote.track;
        Song local = PlayerManager.getInstance().getCurrentSong();
        return local == null ? null : songToTrackInfo(local);
    }

    public boolean isDisplayPlaying() {
        DeviceState remote = getControlledDevice();
        if (remote == null) return PlayerManager.getInstance().isPlaying();
        if (optimisticPlaying != null && System.currentTimeMillis() < optimisticUntilMs) return optimisticPlaying;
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
        if (optimisticPositionMs != null && System.currentTimeMillis() < optimisticUntilMs) return optimisticPositionMs;
        return remote.estimatedPositionMs(System.currentTimeMillis());
    }

    public int getDisplayDurationMs() {
        DeviceState remote = getControlledDevice();
        if (remote == null) return PlayerManager.getInstance().getDuration();
        return remote.durationMs > 0 ? remote.durationMs : (remote.track == null ? 0 : remote.track.durationMs);
    }

    public float getDisplayVolume() {
        DeviceState remote = getControlledDevice();
        if (remote == null) return readSystemVolume();
        if (optimisticVolume != null && System.currentTimeMillis() < optimisticUntilMs) return optimisticVolume;
        return remote.volume;
    }

    public boolean isDisplayShuffle() {
        DeviceState remote = getControlledDevice();
        if (remote == null) return PlayerManager.getInstance().isShuffle();
        if (optimisticShuffle != null && System.currentTimeMillis() < optimisticUntilMs) return optimisticShuffle;
        return remote.shuffle;
    }

    public int getDisplayRepeat() {
        DeviceState remote = getControlledDevice();
        if (remote == null) return PlayerManager.getInstance().getRepeatMode();
        if (optimisticRepeat != null && System.currentTimeMillis() < optimisticUntilMs) return optimisticRepeat;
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
        if (song == null) return;
        DeviceState remote = getControlledDevice();
        if (remote == null) {
            PlayerManager pm = PlayerManager.getInstance();
            pm.setPlaybackSource(sourceType, sourceName);
            pm.playSong(song, queue);
            return;
        }
        TrackInfo info = songToTrackInfo(song);
        if (info.localOnly) {
            claimLocalPlayback();
            PlayerManager pm = PlayerManager.getInstance();
            pm.setPlaybackSource(sourceType, sourceName);
            pm.playSong(song, queue);
            emitMessage(Tr.t("Esta pista solo está en este dispositivo; se reproduce aquí."));
            return;
        }
        List<TrackInfo> portableQueue = new ArrayList<>();
        int targetIndex = 0;
        if (queue != null && !queue.isEmpty()) {
            int start = 0;
            for (int i = 0; i < queue.size(); i++) {
                if (song.getPath().equals(queue.get(i).getPath())) { start = Math.max(0, i - 2); break; }
            }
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
        sendCommand(remote.id, "play_track", 0, info, portableQueue, targetIndex, 0, true, sourceType, sourceName);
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
        long now = System.currentTimeMillis();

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
        if (!started || connectDoc == null || targetDeviceId == null || targetDeviceId.isEmpty()) return;
        try {
            long now = System.currentTimeMillis();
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
            if (track != null) cmd.put("track", track.toJson());
            if (queue != null && !queue.isEmpty()) {
                JSONArray arr = new JSONArray();
                for (TrackInfo t : queue) arr.put(t.toJson());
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
        optimisticUntilMs = System.currentTimeMillis() + OPTIMISTIC_TTL_MS;
    }

    private void clearOptimistic() {
        optimisticPlaying = null;
        optimisticPositionMs = null;
        optimisticVolume = null;
        optimisticMuted = null;
        optimisticShuffle = null;
        optimisticRepeat = null;
        optimisticUntilMs = 0L;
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
