package cl.arichard.descargador.util;

import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Autorización de otro equipo desde el teléfono: lee el código del QR y entrega el permiso de Google
 * que el equipo que espera canjea por su propia sesión.
 */
public final class LinkApproval {
    public static final String API_BASE = "https://openmusicbox.duckdns.org";
    private static final Pattern IN_LINK = Pattern.compile("[?&]c=([A-Za-z0-9]{6})(?![A-Za-z0-9])");
    private static final Pattern ALONE = Pattern.compile("[A-Za-z0-9]{6}");

    private LinkApproval() {}

    /** Código de seis caracteres dentro del enlace del QR, o cadena vacía si no lo parece. */
    public static String codeFrom(String scanned) {
        if (scanned == null) return "";
        String text = scanned.trim();
        Matcher link = IN_LINK.matcher(text);
        if (link.find()) return link.group(1).toUpperCase(Locale.ROOT);
        return ALONE.matcher(text).matches() ? text.toUpperCase(Locale.ROOT) : "";
    }

    public static String approveUrl() {
        return API_BASE + "/api/auth/link/approve";
    }

    /**
     * Resuelve el endpoint de aprobación a partir del contenido del QR: permite el servidor oficial
     * (HTTPS) y servidores locales en red privada (LAN) para pruebas, y rechaza dominios ajenos
     * para no enviar nunca un token de Google a un tercero.
     */
    public static String approveUrlFrom(String scanned) {
        if (scanned == null) return approveUrl();
        String text = scanned.trim();
        if (!text.startsWith("http://") && !text.startsWith("https://")) return approveUrl();
        try {
            URL parsed = new URL(text);
            String scheme = parsed.getProtocol().toLowerCase(Locale.ROOT);
            String host = parsed.getHost() == null ? "" : parsed.getHost().toLowerCase(Locale.ROOT);
            int port = parsed.getPort();
            boolean official = "https".equals(scheme) && "openmusicbox.duckdns.org".equals(host);
            boolean lan = ("http".equals(scheme) || "https".equals(scheme)) && isPrivateHost(host);
            if (!official && !lan) return approveUrl();
            String portPart = (port > 0 && !("https".equals(scheme) && port == 443) && !("http".equals(scheme) && port == 80))
                    ? ":" + port : "";
            return scheme + "://" + host + portPart + "/api/auth/link/approve";
        } catch (Exception ignored) {
            return approveUrl();
        }
    }

    private static boolean isPrivateHost(String host) {
        if (host.isEmpty()) return false;
        if ("localhost".equals(host) || "127.0.0.1".equals(host)) return true;
        if (host.startsWith("192.168.") || host.startsWith("10.")) return true;
        if (host.startsWith("172.")) {
            String[] parts = host.split("\\.");
            if (parts.length == 4) {
                try {
                    int second = Integer.parseInt(parts[1]);
                    return second >= 16 && second <= 31;
                } catch (NumberFormatException ignored) {
                    return false;
                }
            }
        }
        return false;
    }

    /** Cuerpo JSON del permiso; se escribe a mano para no depender del JSON de Android en las pruebas. */
    public static String payload(String code, String googleIdToken, String uid, String email, String name) {
        return "{\"code\":" + quote(code)
                + ",\"session\":{\"google_id_token\":" + quote(googleIdToken)
                + ",\"user\":{\"uid\":" + quote(uid)
                + ",\"email\":" + quote(email)
                + ",\"name\":" + quote(name) + "}}}";
    }

    /** Envía el permiso. Devuelve la respuesta del servidor o lanza {@link Failure} con el estado HTTP. */
    public static String approve(String url, String body, int timeoutMs) throws Failure {
        HttpURLConnection connection = null;
        try {
            connection = (HttpURLConnection) new URL(url).openConnection();
            connection.setRequestMethod("POST");
            connection.setConnectTimeout(timeoutMs);
            connection.setReadTimeout(timeoutMs);
            connection.setDoOutput(true);
            connection.setRequestProperty("Content-Type", "application/json; charset=utf-8");
            try (OutputStream out = connection.getOutputStream()) {
                out.write(body.getBytes(StandardCharsets.UTF_8));
            }
            int status = connection.getResponseCode();
            InputStream stream = status >= 400 ? connection.getErrorStream() : connection.getInputStream();
            String text = read(stream);
            if (status >= 200 && status < 300) return text;
            throw new Failure(status, text);
        } catch (Failure failure) {
            throw failure;
        } catch (Exception error) {
            throw new Failure(0, error.getMessage() == null ? error.getClass().getSimpleName() : error.getMessage());
        } finally {
            if (connection != null) connection.disconnect();
        }
    }

    private static String read(InputStream stream) throws java.io.IOException {
        if (stream == null) return "";
        StringBuilder text = new StringBuilder();
        byte[] buffer = new byte[4096];
        int read;
        while ((read = stream.read(buffer)) > 0) text.append(new String(buffer, 0, read, StandardCharsets.UTF_8));
        stream.close();
        return text.toString();
    }

    private static String quote(String value) {
        String text = value == null ? "" : value;
        StringBuilder out = new StringBuilder(text.length() + 2).append('"');
        for (int i = 0; i < text.length(); i++) {
            char character = text.charAt(i);
            switch (character) {
                case '"': out.append("\\\""); break;
                case '\\': out.append("\\\\"); break;
                case '\n': out.append("\\n"); break;
                case '\r': out.append("\\r"); break;
                case '\t': out.append("\\t"); break;
                default:
                    if (character < 0x20) out.append(String.format(Locale.ROOT, "\\u%04x", (int) character));
                    else out.append(character);
            }
        }
        return out.append('"').toString();
    }

    /** Error del servidor: 404 o 409 significan que el código caducó o ya se usó. */
    public static final class Failure extends Exception {
        public final int status;

        public Failure(int status, String detail) {
            super(status + (detail == null || detail.isEmpty() ? "" : " " + detail));
            this.status = status;
        }

        public boolean isExpired() {
            return status == 404 || status == 409;
        }
    }
}
