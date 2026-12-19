package cl.arichard.descargador.util;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.ArrayList;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import cl.arichard.descargador.model.SearchResult;

/** Consultas rápidas al endpoint web interno de YouTube (~0.1-0.5 s, frente a muchos segundos con yt-dlp). */
public final class YoutubeApi {
    private static final String BASE = "https://www.youtube.com/youtubei/v1/";
    private static final String USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36";
    private static final String VISIONOS_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 15_7_3) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Safari/605.1.15";
    private static final String ANDROID_VR_UA = "com.google.android.apps.youtube.vr.oculus/1.65.10 (Linux; U; Android 12L; eureka-user Build/SQ3A.220605.009.A1) gzip";
    public static final String FAST_CLIENT_VISIONOS = "visionos";
    public static final String FAST_CLIENT_ANDROID_VR = "android_vr";
    private static final Pattern VISITOR_PATTERN = Pattern.compile("\"(Cg[a-zA-Z0-9_%-]{20,})\"");
    private static final long VISITOR_TTL_MS = 30L * 60L * 1000L;
    private static final Object VISITOR_LOCK = new Object();
    private static String cachedVisitorData = "";
    private static long visitorFetchedAtMs = 0L;

    private YoutubeApi() {}

    public static final class SearchPage {
        public final List<SearchResult> videos = new ArrayList<>();
        public String continuation = "";
    }

    private static void collect(Object node, String key, List<JSONObject> out) {
        if (node instanceof JSONObject) {
            JSONObject object = (JSONObject) node;
            if (object.has(key) && object.opt(key) instanceof JSONObject) out.add(object.optJSONObject(key));
            JSONArray names = object.names();
            for (int i = 0; names != null && i < names.length(); i++) collect(object.opt(names.optString(i)), key, out);
        } else if (node instanceof JSONArray) {
            JSONArray array = (JSONArray) node;
            for (int i = 0; i < array.length(); i++) collect(array.opt(i), key, out);
        }
    }

    private static JSONObject post(String endpoint, JSONObject fields) throws Exception {
        JSONObject client = new JSONObject().put("clientName", "WEB").put("clientVersion", "2.20250101.00.00")
                .put("hl", "es").put("gl", "CL");
        fields.put("context", new JSONObject().put("client", client));
        HttpURLConnection conn = (HttpURLConnection) new URL(BASE + endpoint + "?prettyPrint=false").openConnection();
        try {
            conn.setConnectTimeout(6000);
            conn.setReadTimeout(8000);
            conn.setRequestMethod("POST");
            conn.setDoOutput(true);
            conn.setRequestProperty("Content-Type", "application/json");
            conn.setRequestProperty("User-Agent", USER_AGENT);
            conn.getOutputStream().write(fields.toString().getBytes("UTF-8"));
            if (conn.getResponseCode() != 200) throw new IOException("HTTP " + conn.getResponseCode());
            ByteArrayOutputStream buf = new ByteArrayOutputStream();
            try (InputStream in = conn.getInputStream()) {
                byte[] chunk = new byte[8192]; int n;
                while ((n = in.read(chunk)) > 0) buf.write(chunk, 0, n);
            }
            return new JSONObject(buf.toString("UTF-8"));
        } finally {
            conn.disconnect();
        }
    }

    private static long seconds(JSONObject length) {
        if (length == null) return 0;
        long seconds = 0;
        try {
            for (String part : length.optString("simpleText", "0").split(":")) seconds = seconds * 60 + Long.parseLong(part.trim());
        } catch (NumberFormatException e) {
            return 0;
        }
        return seconds;
    }

    private static String firstRun(JSONObject text, String fallback) {
        if (text == null) return fallback;
        JSONArray runs = text.optJSONArray("runs");
        if (runs != null && runs.length() > 0) return runs.optJSONObject(0).optString("text", fallback);
        return text.optString("simpleText", fallback);
    }

    /** Búsqueda de videos (solo videos), hasta {@code limit} resultados. */
    public static List<SearchResult> search(String query, int limit) throws Exception {
        return searchPage(query, "", limit).videos;
    }

    public static SearchPage searchPage(String query, String continuation, int limit) throws Exception {
        JSONObject response = continuation == null || continuation.isEmpty()
                ? post("search", new JSONObject().put("query", query).put("params", "EgIQAQ%3D%3D"))
                : post("search", new JSONObject().put("continuation", continuation));
        SearchPage page = new SearchPage();
        List<JSONObject> videos = new ArrayList<>(); collect(response, "videoRenderer", videos);
        java.util.Set<String> seen = new java.util.HashSet<>();
        for (JSONObject video : videos) {
            if (page.videos.size() >= limit) break;
            String id = video.optString("videoId", "");
            if (id.isEmpty() || !seen.add(id)) continue;
            page.videos.add(new SearchResult(id, firstRun(video.optJSONObject("title"), ""), firstRun(video.optJSONObject("ownerText"), "YouTube"),
                    seconds(video.optJSONObject("lengthText")), "https://i.ytimg.com/vi/" + id + "/mqdefault.jpg",
                    "https://www.youtube.com/watch?v=" + id));
        }
        List<JSONObject> tokens = new ArrayList<>(); collect(response, "nextContinuationData", tokens);
        if (!tokens.isEmpty()) page.continuation = tokens.get(0).optString("continuation", "");
        if (page.continuation.isEmpty()) {
            tokens.clear(); collect(response, "continuationCommand", tokens);
            if (!tokens.isEmpty()) page.continuation = tokens.get(0).optString("token", "");
        }
        return page;
    }

    /** Canciones relacionadas: la lista Mix de YouTube ({@code RD<id>}) que arranca en ese video, sin incluirlo. */
    public static List<SearchResult> related(String videoId, int limit) throws Exception {
        JSONObject response = post("next", new JSONObject().put("videoId", videoId).put("playlistId", "RD" + videoId));
        JSONArray items = response.getJSONObject("contents").getJSONObject("twoColumnWatchNextResults")
                .getJSONObject("playlist").getJSONObject("playlist").getJSONArray("contents");
        List<SearchResult> found = new ArrayList<>();
        for (int i = 0; i < items.length() && found.size() < limit; i++) {
            JSONObject v = items.getJSONObject(i).optJSONObject("playlistPanelVideoRenderer");
            if (v == null) continue;
            String id = v.optString("videoId", "");
            if (id.isEmpty() || id.equals(videoId)) continue;
            found.add(new SearchResult(id, firstRun(v.optJSONObject("title"), ""), firstRun(v.optJSONObject("longBylineText"), "YouTube"),
                    seconds(v.optJSONObject("lengthText")), "https://i.ytimg.com/vi/" + id + "/mqdefault.jpg",
                    "https://www.youtube.com/watch?v=" + id));
        }
        return found;
    }

    public static void resetVisitorData() {
        synchronized (VISITOR_LOCK) {
            cachedVisitorData = "";
            visitorFetchedAtMs = 0L;
        }
    }

    private static String getVisitorData(boolean forceRefresh) throws Exception {
        long now = System.currentTimeMillis();
        synchronized (VISITOR_LOCK) {
            if (!forceRefresh && !cachedVisitorData.isEmpty() && (now - visitorFetchedAtMs) < VISITOR_TTL_MS) {
                return cachedVisitorData;
            }
        }
        HttpURLConnection conn = (HttpURLConnection) new URL("https://www.youtube.com/sw.js_data").openConnection();
        try {
            conn.setConnectTimeout(5000);
            conn.setReadTimeout(6000);
            conn.setRequestProperty("User-Agent", VISIONOS_UA);
            if (conn.getResponseCode() != 200) return "";
            ByteArrayOutputStream buf = new ByteArrayOutputStream();
            try (InputStream in = conn.getInputStream()) {
                byte[] chunk = new byte[8192]; int n;
                while ((n = in.read(chunk)) > 0) buf.write(chunk, 0, n);
            }
            Matcher m = VISITOR_PATTERN.matcher(buf.toString("UTF-8"));
            if (!m.find()) return "";
            String visitor = m.group(1);
            synchronized (VISITOR_LOCK) {
                cachedVisitorData = visitor;
                visitorFetchedAtMs = System.currentTimeMillis();
            }
            return visitor;
        } finally {
            conn.disconnect();
        }
    }

    /**
     * Resuelve el enlace directo de audio vía InnerTube rápido (~150-300 ms, sin arrancar Python/yt-dlp ni base.js).
     * Prueba VISIONOS y, si falla, ANDROID_VR. Devuelve JSON compatible con PlayerManager o {@code null}.
     */
    public static JSONObject resolveAudioStream(String videoId) {
        JSONObject info = resolveAudioStream(videoId, FAST_CLIENT_VISIONOS);
        if (info != null) return info;
        return resolveAudioStream(videoId, FAST_CLIENT_ANDROID_VR);
    }

    /**
     * Resuelve el enlace directo de audio vía un cliente InnerTube rápido específico
     * ({@link #FAST_CLIENT_VISIONOS} o {@link #FAST_CLIENT_ANDROID_VR}).
     */
    public static JSONObject resolveAudioStream(String videoId, String clientId) {
        if (videoId == null || !videoId.matches("[A-Za-z0-9_-]{11}")) return null;
        boolean androidVr = FAST_CLIENT_ANDROID_VR.equals(clientId);
        String ua = androidVr ? ANDROID_VR_UA : VISIONOS_UA;
        String headerClientName = androidVr ? "28" : "101";
        String headerClientVersion = androidVr ? "1.65.10" : "1.02";
        for (int attempt = 0; attempt < 2; attempt++) {
            HttpURLConnection conn = null;
            try {
                String visitor = getVisitorData(attempt > 0);
                if (visitor == null || visitor.isEmpty()) return null;
                JSONObject client = androidVr
                        ? new JSONObject()
                                .put("clientName", "ANDROID_VR")
                                .put("clientVersion", "1.65.10")
                                .put("deviceMake", "Oculus")
                                .put("deviceModel", "Quest 3")
                                .put("userAgent", ua)
                                .put("osName", "Android")
                                .put("osVersion", "12L")
                                .put("androidSdkVersion", 32)
                                .put("visitorData", visitor)
                                .put("hl", "es")
                                .put("gl", "CL")
                        : new JSONObject()
                                .put("clientName", "VISIONOS")
                                .put("clientVersion", "1.02")
                                .put("deviceMake", "Apple")
                                .put("deviceModel", "RealityDevice17,1")
                                .put("userAgent", ua)
                                .put("osName", "visionOS")
                                .put("osVersion", "26.5.23O471")
                                .put("visitorData", visitor)
                                .put("hl", "es")
                                .put("gl", "CL");
                JSONObject fields = new JSONObject()
                        .put("videoId", videoId)
                        .put("context", new JSONObject().put("client", client))
                        .put("contentCheckOk", true)
                        .put("racyCheckOk", true);
                conn = (HttpURLConnection) new URL(BASE + "player?prettyPrint=false").openConnection();
                conn.setConnectTimeout(5000);
                conn.setReadTimeout(7000);
                conn.setRequestMethod("POST");
                conn.setDoOutput(true);
                conn.setRequestProperty("Content-Type", "application/json");
                conn.setRequestProperty("User-Agent", ua);
                conn.setRequestProperty("X-YouTube-Client-Name", headerClientName);
                conn.setRequestProperty("X-YouTube-Client-Version", headerClientVersion);
                conn.setRequestProperty("X-Goog-Visitor-Id", visitor);
                conn.getOutputStream().write(fields.toString().getBytes("UTF-8"));
                if (conn.getResponseCode() != 200) continue;
                ByteArrayOutputStream buf = new ByteArrayOutputStream();
                try (InputStream in = conn.getInputStream()) {
                    byte[] chunk = new byte[8192]; int n;
                    while ((n = in.read(chunk)) > 0) buf.write(chunk, 0, n);
                }
                JSONObject data = new JSONObject(buf.toString("UTF-8"));
                JSONObject playability = data.optJSONObject("playabilityStatus");
                String status = playability == null ? "" : playability.optString("status", "");
                if ("LOGIN_REQUIRED".equals(status) && attempt == 0) continue;
                if (!"OK".equals(status)) return null;
                JSONObject streaming = data.optJSONObject("streamingData");
                JSONArray adaptive = streaming == null ? null : streaming.optJSONArray("adaptiveFormats");
                if (adaptive == null) return null;
                JSONObject best = null;
                boolean bestIsMp4 = false;
                int bestBitrate = -1;
                for (int i = 0; i < adaptive.length(); i++) {
                    JSONObject fmt = adaptive.optJSONObject(i);
                    if (fmt == null) continue;
                    String mime = fmt.optString("mimeType", "");
                    String url = fmt.optString("url", "");
                    if (!mime.startsWith("audio/") || url.isEmpty()) continue;
                    boolean isMp4 = mime.contains("mp4");
                    int bitrate = fmt.optInt("bitrate", 0);
                    if (best == null || (isMp4 && !bestIsMp4) || (isMp4 == bestIsMp4 && bitrate > bestBitrate)) {
                        best = fmt;
                        bestIsMp4 = isMp4;
                        bestBitrate = bitrate;
                    }
                }
                if (best == null) return null;
                long size = 0;
                try {
                    String clen = best.optString("contentLength", "");
                    if (!clen.isEmpty()) size = Long.parseLong(clen);
                } catch (NumberFormatException ignored) {}
                JSONObject details = data.optJSONObject("videoDetails");
                double duration = 0;
                if (details != null) {
                    try { duration = Double.parseDouble(details.optString("lengthSeconds", "0")); }
                    catch (NumberFormatException ignored) {}
                }
                if (duration <= 0) {
                    try { duration = Double.parseDouble(best.optString("approxDurationMs", "0")) / 1000.0; }
                    catch (NumberFormatException ignored) {}
                }
                JSONObject result = new JSONObject();
                result.put("url", best.getString("url"));
                result.put("http_headers", new JSONObject().put("User-Agent", ua));
                result.put("fast_client", androidVr ? FAST_CLIENT_ANDROID_VR : FAST_CLIENT_VISIONOS);
                if (size > 0) result.put("filesize", size);
                if (duration > 0) result.put("duration", duration);
                result.put("protocol", "https");
                return result;
            } catch (Exception ignored) {
                if (attempt == 0) continue;
                return null;
            } finally {
                if (conn != null) conn.disconnect();
            }
        }
        return null;
    }
}
