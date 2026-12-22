package cl.arichard.descargador.data;

import android.content.Context;
import android.content.SharedPreferences;
import cl.arichard.descargador.AnimatedArtwork;
import android.os.Handler;
import android.os.Looper;
import android.os.Build;
import android.provider.Settings;
import com.google.firebase.auth.FirebaseAuth;
import com.google.firebase.auth.FirebaseUser;
import com.google.firebase.firestore.DocumentReference;
import com.google.firebase.firestore.DocumentSnapshot;
import com.google.firebase.firestore.FirebaseFirestore;
import com.google.firebase.firestore.FirebaseFirestoreException;
import com.google.firebase.firestore.ListenerRegistration;
import com.google.firebase.firestore.MetadataChanges;
import com.google.firebase.firestore.SetOptions;
import com.google.firebase.firestore.Source;
import org.json.JSONObject;
import java.util.HashMap;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Sincroniza metadatos con transacciones y una base por dispositivo; los archivos permanecen locales. */
public final class CloudSyncManager {
    private final Context context;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final ExecutorService stateExecutor = Executors.newSingleThreadExecutor();
    private final PlaylistManager playlists;
    private final SearchHistoryManager history;
    private final ClickStats clicks;
    private volatile boolean needsUpload;
    private final Runnable uiChanged;
    private volatile DocumentReference document;
    private ListenerRegistration registration, revocationWatch;
    private static volatile CloudSyncManager active;
    private volatile boolean stateLoaded, uploading;
    private volatile JSONObject playlistBase;
    private boolean skippedSnapshot;
    private long snapshotGeneration;
    private JSONObject lastUiState;
    private final Runnable pendingUpload = this::uploadNow;
    private final SharedPreferences.OnSharedPreferenceChangeListener playerPreferences = this::onPlayerPreferenceChanged;
    private final java.util.Map<String, Object> importedPlayerValues = new java.util.concurrent.ConcurrentHashMap<>();
    private void onPlayerPreferenceChanged(SharedPreferences prefs, String key) {
        String shared = null;
        if ("crossfade_seconds".equals(key)) shared = "crossfadeSeconds";
        else if ("crossfade_show_zone".equals(key)) shared = "crossfadeBar";
        else if ("autoplay".equals(key)) shared = "autoplay";
        else if (AnimatedArtwork.DOWNLOAD_PREFERENCE.equals(key)) shared = "downloadAnimatedArtwork";
        else if ("zoom_mp3".equals(key)) shared = "zoomMp3";
        else if ("lyrics_shown".equals(key)) shared = "lyricsShown";
        if (shared == null) return;
        try {
            if (PlaylistSync.same(localPreferences().opt(shared), importedPlayerValues.remove(shared))) return;
        } catch (Exception ignored) {}
        preferenceChanged(context, shared);
    }

    public CloudSyncManager(Context context, Runnable uiChanged) {
        this.context = context.getApplicationContext();
        this.uiChanged = uiChanged;
        playlists = PlaylistManager.getInstance(context);
        history = SearchHistoryManager.getInstance(context);
        clicks = ClickStats.getInstance(context);
        lastUiState = currentLibraryUiState();
    }

    /** Listening milliseconds and device heartbeats have their own live views, not a library rescan. */
    static JSONObject libraryUiState(JSONObject playlists, JSONObject history, JSONObject clicks) {
        return libraryUiState(playlists, history, clicks, "DEFAULT:1");
    }

    static JSONObject libraryUiState(JSONObject playlists, JSONObject history, JSONObject clicks, String sort) {
        JSONObject state = new JSONObject();
        try {
            state.put("playlists", playlists).put("history", history)
                    .put("plays", clicks.optJSONObject("devices"))
                    .put("titles", clicks.optJSONObject("titles")).put("librarySort", sort);
            return new JSONObject(state.toString());
        } catch (Exception exception) { return state; }
    }

    private JSONObject currentLibraryUiState() {
        String sort = context.getSharedPreferences("musicbox_prefs", Context.MODE_PRIVATE)
                .getString("library_sort", "DEFAULT:1");
        return libraryUiState(playlists.exportJson(), history.exportJson(), clicks.exportJson(), sort);
    }

    public void start() {
        FirebaseUser user = FirebaseAuth.getInstance().getCurrentUser();
        if (user == null) return;
        SharedPreferences owner = context.getSharedPreferences("musicbox_cloud", Context.MODE_PRIVATE);
        String previousUid = owner.getString("owner_uid", "");
        if (!previousUid.isEmpty() && !previousUid.equals(user.getUid())) {
            playlists.resetForAccount(); history.resetForAccount(); clicks.resetForAccount();
            owner.edit().remove("playlists_base").remove("preference_changes").remove("needs_upload").apply();
        }
        try {
            String stored = owner.getString("playlists_base", "");
            if (!stored.isEmpty()) playlistBase = new JSONObject(stored);
        } catch (Exception ignored) { playlistBase = null; }
        needsUpload = owner.getBoolean("needs_upload", false);
        owner.edit().putString("owner_uid", user.getUid()).apply();
        document = FirebaseFirestore.getInstance().collection("users").document(user.getUid())
                .collection("state").document("musicbox");
        active = this;
        context.getSharedPreferences("player", Context.MODE_PRIVATE).registerOnSharedPreferenceChangeListener(playerPreferences);
        playlists.setChangeListener(this::scheduleUpload);
        history.setChangeListener(this::scheduleUpload);
        clicks.setChangeListener(this::scheduleUpload);
        if (appForeground) attachListeners();
    }

    private static volatile boolean appForeground = true;

    public static void setAppForeground(boolean foreground) {
        if (appForeground == foreground) return;
        appForeground = foreground;
        CloudSyncManager current = active;
        if (current != null) current.onForegroundChanged(foreground);
    }

    private void setNeedsUpload(boolean dirty) {
        needsUpload = dirty;
        context.getSharedPreferences("musicbox_cloud", Context.MODE_PRIVATE)
                .edit().putBoolean("needs_upload", dirty).apply();
    }

    private void onForegroundChanged(boolean foreground) {
        handler.post(() -> {
            if (document == null) return;
            if (foreground) {
                attachListeners();
                SharedPreferences owner = context.getSharedPreferences("musicbox_cloud", Context.MODE_PRIVATE);
                boolean localDiverged = playlistBase != null && !PlaylistSync.same(playlists.exportJson(), playlistBase);
                if (needsUpload || localDiverged || pendingPreferences(owner).length() > 0) scheduleUpload();
            } else {
                handler.removeCallbacks(pendingUpload);
                if (needsUpload && stateLoaded && !uploading) uploadNow();
                detachListeners();
            }
        });
    }

    private void attachListeners() {
        final DocumentReference watched = document;
        if (watched == null || registration != null) return;
        final SharedPreferences owner = context.getSharedPreferences("musicbox_cloud", Context.MODE_PRIVATE);
        if (revocationWatch == null) revocationWatch = DeviceSessions.watch(context);
        registration = watched.addSnapshotListener(MetadataChanges.INCLUDE, (snapshot, error) -> {
            if (error != null || snapshot == null) return;
            if (document == watched) stateExecutor.execute(() -> receiveSnapshot(watched, owner, snapshot));
        });
    }

    private void detachListeners() {
        if (registration != null) { registration.remove(); registration = null; }
        if (revocationWatch != null) { revocationWatch.remove(); revocationWatch = null; }
    }

    private void receiveSnapshot(DocumentReference watched, SharedPreferences owner, DocumentSnapshot snapshot) {
        if (document != watched || snapshot.getMetadata().hasPendingWrites() || snapshot.getMetadata().isFromCache()) return;
        snapshotGeneration++;
        if (uploading) {
            skippedSnapshot = true;
            return;
        }
        try {
            String payload = snapshot.getString("payload");
            JSONObject root = payload == null || payload.isEmpty() ? new JSONObject() : new JSONObject(payload);
            JSONObject incoming = root.optJSONObject("playlists");
            if (incoming != null) {
                applyConfirmedPlaylists(owner, playlistBase, incoming);
            } else if (!snapshot.exists()) {
                rememberBase(owner, new JSONObject());
                setNeedsUpload(true);
            }
            history.importActivity(root.optJSONObject("activity"));
            needsUpload |= clicks.merge(root.optJSONObject("clicks"));
            applyPreferences(root, owner);
            owner.edit().putString("devices_json", root.optJSONObject("devices") == null ? "{}" : root.optJSONObject("devices").toString()).apply();
            boolean first = !stateLoaded;
            stateLoaded = true;
            if (needsUpload || first) scheduleUpload();
            notifyLibraryChanged();
        } catch (Exception errorParsing) {
            android.util.Log.w("MusicBoxSync", "No se pudo leer el estado remoto; se conserva la copia local", errorParsing);
        }
    }

    private void applyConfirmedPlaylists(SharedPreferences owner, JSONObject base, JSONObject incoming) throws Exception {
        synchronized (playlists) {
            JSONObject local = playlists.exportJson();
            JSONObject merged = PlaylistSync.merge(base, local, incoming, playlists.verifiedAliases());
            if (!PlaylistSync.same(local, merged) && !playlists.importJson(merged)) {
                setNeedsUpload(true);
                return;
            }
            rememberBase(owner, incoming);
            if (!PlaylistSync.same(merged, incoming)) setNeedsUpload(true);
        }
    }

    private void rememberBase(SharedPreferences owner, JSONObject confirmed) {
        playlistBase = confirmed;
        owner.edit().putString("playlists_base", confirmed.toString()).apply();
    }

    private void notifyLibraryChanged() {
        JSONObject visible = currentLibraryUiState();
        if (!PlaylistSync.same(lastUiState, visible)) {
            lastUiState = visible;
            if (uiChanged != null) handler.post(uiChanged);
        }
    }

    private static synchronized JSONObject pendingPreferences(SharedPreferences owner) {
        try { return new JSONObject(owner.getString("preference_changes", "{}")); }
        catch (Exception ignored) { return new JSONObject(); }
    }

    public static synchronized void preferenceChanged(Context context, String key) {
        SharedPreferences owner = context.getSharedPreferences("musicbox_cloud", Context.MODE_PRIVATE);
        JSONObject pending = pendingPreferences(owner);
        try {
            pending.put(key, java.util.UUID.randomUUID().toString());
            owner.edit().putString("preference_changes", pending.toString()).apply();
        } catch (org.json.JSONException ignored) {}
        requestUpload();
    }

    private static synchronized void acknowledge(SharedPreferences owner, JSONObject sent) {
        JSONObject pending = pendingPreferences(owner);
        java.util.Iterator<String> keys = sent.keys();
        while (keys.hasNext()) {
            String key = keys.next();
            if (pending.optString(key).equals(sent.optString(key))) pending.remove(key);
        }
        owner.edit().putString("preference_changes", pending.toString()).apply();
    }

    private JSONObject localPreferences() throws org.json.JSONException {
        SharedPreferences p = context.getSharedPreferences("musicbox_prefs", Context.MODE_PRIVATE);
        String language = androidx.appcompat.app.AppCompatDelegate.getApplicationLocales().toLanguageTags();
        SharedPreferences player = context.getSharedPreferences("player", Context.MODE_PRIVATE);
        return new JSONObject().put("autoFormat", p.getString("autoFormat", "MP3"))
                .put("darkMode", p.getBoolean("dark_mode", true))
                .put("accentColor", cl.arichard.descargador.util.AccentColors.selected(context))
                .put("language", p.getString("language", language.isEmpty() ? "auto" : language))
                .put("quality_mp3", p.getString("quality_mp3", "192 kbps"))
                .put("quality_mp4", p.getString("quality_mp4", "1080p"))
                .put("autoplay", player.getBoolean("autoplay", true))
                .put("downloadAnimatedArtwork", AnimatedArtwork.downloadsEnabled(context))
                .put("crossfadeSeconds", player.getInt("crossfade_seconds", 0))
                .put("crossfadeBar", player.getBoolean("crossfade_show_zone", true))
                .put("zoomMp3", player.getBoolean("zoom_mp3", false))
                .put("lyricsShown", player.getBoolean("lyrics_shown", true))
                .put("librarySort", p.getString("library_sort", "DEFAULT:1").toLowerCase(java.util.Locale.ROOT));
    }

    private void applyPreferences(JSONObject root, SharedPreferences owner) {
        JSONObject remote = root.optJSONObject("preferences");
        if (remote == null) remote = new JSONObject();
        JSONObject pending = pendingPreferences(owner);
        SharedPreferences p = context.getSharedPreferences("musicbox_prefs", Context.MODE_PRIVATE);
        SharedPreferences.Editor edit = p.edit();
        for (String key : new String[]{"autoFormat", "language", "quality_mp3", "quality_mp4"}) {
            if (remote.has(key) && !pending.has(key)) edit.putString(key, remote.optString(key));
        }
        if (!pending.has("darkMode") && (remote.has("darkMode") || root.has("darkMode")))
            edit.putBoolean("dark_mode", remote.optBoolean("darkMode", root.optBoolean("darkMode", true)));
        if (!pending.has("librarySort") && remote.optString("librarySort").matches("(default|title|artist|recent|plays|duration):[01]"))
            edit.putString("library_sort", remote.optString("librarySort").toUpperCase(java.util.Locale.ROOT));
        SharedPreferences player = context.getSharedPreferences("player", Context.MODE_PRIVATE);
        SharedPreferences.Editor playback = player.edit();
        String[][] bools = {{"autoplay","autoplay"},{"crossfadeBar","crossfade_show_zone"},{"zoomMp3","zoom_mp3"},
                {"lyricsShown","lyrics_shown"},{"downloadAnimatedArtwork",AnimatedArtwork.DOWNLOAD_PREFERENCE}};
        for (String[] pair : bools) if (!pending.has(pair[0]) && remote.opt(pair[0]) instanceof Boolean
                && player.getBoolean(pair[1], !"zoom_mp3".equals(pair[1])
                        && !AnimatedArtwork.DOWNLOAD_PREFERENCE.equals(pair[1])) != remote.optBoolean(pair[0])) {
            importedPlayerValues.put(pair[0], remote.optBoolean(pair[0]));
            playback.putBoolean(pair[1], remote.optBoolean(pair[0]));
        }
        if (!pending.has("crossfadeSeconds") && remote.opt("crossfadeSeconds") instanceof Number) {
            int seconds = remote.optInt("crossfadeSeconds");
            if (seconds >= 0 && seconds <= 12 && player.getInt("crossfade_seconds", 0) != seconds) {
                importedPlayerValues.put("crossfadeSeconds", seconds);playback.putInt("crossfade_seconds", seconds);
            }
        }
        playback.apply();
        String accent = remote.optString("accentColor", "");
        if (!pending.has("accentColor") && cl.arichard.descargador.util.AccentColors.isValid(accent))
            edit.putString("accentColor", accent);
        edit.apply();
        handler.post(() -> {
            if (active != this) return;
            if (p.contains("language")) {
                String language = p.getString("language", "auto");
                androidx.appcompat.app.AppCompatDelegate.setApplicationLocales(
                        androidx.core.os.LocaleListCompat.forLanguageTags("auto".equals(language) ? "" : language));
            }
            androidx.appcompat.app.AppCompatDelegate.setDefaultNightMode(p.getBoolean("dark_mode", true)
                    ? androidx.appcompat.app.AppCompatDelegate.MODE_NIGHT_YES : androidx.appcompat.app.AppCompatDelegate.MODE_NIGHT_NO);
        });
    }

    public static void requestUpload() {
        CloudSyncManager current = active;
        if (current != null) current.scheduleUpload();
    }

    public void scheduleUpload() {
        if (document == null) return;
        setNeedsUpload(true);
        if (!appForeground) return;
        handler.removeCallbacks(pendingUpload);
        handler.postDelayed(pendingUpload, 650);
    }

    private void uploadNow() {
        if (document != null) stateExecutor.execute(this::runUpload);
    }

    private void runUpload() {
        FirebaseUser user = FirebaseAuth.getInstance().getCurrentUser();
        if (document == null || user == null || !stateLoaded || uploading) return;
        uploading = true;
        needsUpload = false;
        final DocumentReference target = document;
        final String uid = user.getUid();
        try {
            final JSONObject base = playlistBase == null ? new JSONObject() : new JSONObject(playlistBase.toString());
            final JSONObject local;
            final Map<String, String> aliases;
            synchronized (playlists) {
                local = playlists.exportJson();
                aliases = playlists.verifiedAliases();
            }
            final JSONObject localActivity = history.exportActivity();
            final SharedPreferences owner = context.getSharedPreferences("musicbox_cloud", Context.MODE_PRIVATE);
            final JSONObject changes = pendingPreferences(owner);
            final JSONObject localPrefs = localPreferences();
            String id = Settings.Secure.getString(context.getContentResolver(), Settings.Secure.ANDROID_ID);
            final String deviceId = id == null ? "android" : id;
            FirebaseFirestore.getInstance().runTransaction(transaction -> {
                try {
                    FirebaseUser current = FirebaseAuth.getInstance().getCurrentUser();
                    if (current == null || !uid.equals(current.getUid()))
                        throw new IllegalStateException("La sesión cambió durante la sincronización");
                    com.google.firebase.firestore.DocumentSnapshot snapshot = transaction.get(target);
                    String payload = snapshot.getString("payload");
                    JSONObject root = payload == null ? new JSONObject() : new JSONObject(payload);
                    JSONObject previous = root.optJSONObject("playlists");
                    JSONObject merged = PlaylistSync.merge(base, local, previous, aliases);
                    root.put("schema", 2).put("playlists", merged).put("activity", AccountActivity.merge(root.optJSONObject("activity"), localActivity));
                    JSONObject lists = merged.optJSONObject("playlists");
                    if (lists != null && lists.has("Favoritos")) root.put("favorites", lists.getJSONArray("Favoritos"));
                    clicks.merge(root.optJSONObject("clicks"));
                    root.put("clicks", clicks.exportJson());
                    JSONObject preferences = root.optJSONObject("preferences");
                    if (preferences == null) preferences = new JSONObject();
                    java.util.Iterator<String> keys = localPrefs.keys();
                    while (keys.hasNext()) {
                        String key = keys.next();
                        if (!preferences.has(key) || changes.has(key)) preferences.put(key, localPrefs.get(key));
                    }
                    root.put("preferences", preferences).put("darkMode", preferences.optBoolean("darkMode", true));
                    JSONObject devices = root.optJSONObject("devices");
                    if (devices == null) devices = new JSONObject();
                    devices.put(deviceId, new JSONObject().put("name", Build.MANUFACTURER + " " + Build.MODEL)
                            .put("platform", "Android").put("lastSeen", System.currentTimeMillis()));
                    root.put("devices", devices);
                    PlaylistSync.appendAudit(root, previous, merged, deviceId, System.currentTimeMillis());
                    Map<String, Object> update = new HashMap<>(); update.put("payload", root.toString());
                    transaction.set(target, update, SetOptions.merge());
                    return merged.toString();
                } catch (Exception failure) {
                    throw new FirebaseFirestoreException("No se pudo sincronizar sin perder cambios",
                            FirebaseFirestoreException.Code.ABORTED, failure);
                }
            }).addOnSuccessListener(syncedPlaylists -> {
                if (document != target) return;
                stateExecutor.execute(() -> {
                    try {
                        if (document != target) return;
                        // Reincorpora lo recibido por la transacción y conserva las ediciones posteriores al envío.
                        applyConfirmedPlaylists(owner, local, new JSONObject(syncedPlaylists));
                        acknowledge(owner, changes);
                        synchronized (playlists) {
                            if (needsUpload || pendingPreferences(owner).length() > 0) scheduleUpload();
                            else setNeedsUpload(false);
                        }
                        notifyLibraryChanged();
                    } catch (Exception error) {
                        scheduleUpload();
                        android.util.Log.w("MusicBoxSync", "No se pudo aplicar la copia confirmada", error);
                    } finally {
                        finishUpload(target, owner);
                    }
                });
            }).addOnFailureListener(error -> {
                if (document != target) return;
                stateExecutor.execute(() -> {
                    if (document != target) return;
                    finishUpload(target, owner);
                    setNeedsUpload(true);
                    if (appForeground) handler.postDelayed(pendingUpload, 5000);
                    android.util.Log.w("MusicBoxSync", "Se conservan los cambios locales para reintentar", error);
                });
            });
        } catch (Exception error) {
            uploading = false; setNeedsUpload(true);
            android.util.Log.w("MusicBoxSync", "No se pudo preparar la sincronización", error);
        }
    }

    private void finishUpload(DocumentReference target, SharedPreferences owner) {
        uploading = false;
        if (!skippedSnapshot || document != target || !appForeground) return;
        skippedSnapshot = false;
        long generation = snapshotGeneration;
        // La notificación omitida puede ser anterior a la transacción. Lee la versión actual del servidor.
        target.get(Source.SERVER).addOnSuccessListener(snapshot -> {
            if (document != target) return;
            stateExecutor.execute(() -> {
                if (snapshotGeneration == generation) receiveSnapshot(target, owner, snapshot);
            });
        });
    }

    public void stop() {
        handler.removeCallbacks(pendingUpload);
        context.getSharedPreferences("player", Context.MODE_PRIVATE).unregisterOnSharedPreferenceChangeListener(playerPreferences);
        playlists.setChangeListener(null); history.setChangeListener(null); clicks.setChangeListener(null);
        detachListeners();
        document = null;
        stateExecutor.shutdownNow();
        if (active == this) active = null;
    }
}
