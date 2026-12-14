package cl.arichard.descargador.util;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import org.junit.After;
import org.junit.Before;
import org.junit.Test;

/** Lectura del código del QR y entrega del permiso: sin Android y contra un servidor local mínimo. */
public class LinkApprovalTest {
    /** Servidor de una sola petición: guarda el cuerpo recibido y responde con el estado pedido. */
    private static final class TinyServer implements AutoCloseable {
        private final ServerSocket socket;
        final String body = "";
        volatile String received = "";
        volatile int status = 200;

        TinyServer() throws IOException {
            socket = new ServerSocket(0, 1, InetAddress.getByName("127.0.0.1"));
            Thread thread = new Thread(this::serve, "tiny-http");
            thread.setDaemon(true);
            thread.start();
        }

        private void serve() {
            try (Socket client = socket.accept()) {
                InputStream in = client.getInputStream();
                StringBuilder head = new StringBuilder();
                int character;
                while ((character = in.read()) != -1) {
                    head.append((char) character);
                    if (head.toString().endsWith("\r\n\r\n")) break;
                }
                int length = 0;
                for (String line : head.toString().split("\r\n")) {
                    if (line.toLowerCase().startsWith("content-length:")) {
                        length = Integer.parseInt(line.substring(line.indexOf(':') + 1).trim());
                    }
                }
                byte[] buffer = new byte[length];
                int read = 0;
                while (read < length) {
                    int chunk = in.read(buffer, read, length - read);
                    if (chunk < 0) break;
                    read += chunk;
                }
                received = new String(buffer, 0, read, StandardCharsets.UTF_8);
                byte[] payload = "{\"ok\":true}".getBytes(StandardCharsets.UTF_8);
                String response = "HTTP/1.1 " + status + " Result\r\nContent-Type: application/json\r\n"
                        + "Content-Length: " + payload.length + "\r\nConnection: close\r\n\r\n";
                OutputStream out = client.getOutputStream();
                out.write(response.getBytes(StandardCharsets.US_ASCII));
                out.write(payload);
                out.flush();
            } catch (IOException ignored) {
                // La prueba ya terminó o el cliente cortó: no hay nada que responder.
            }
        }

        int port() {
            return socket.getLocalPort();
        }

        @Override public void close() throws IOException {
            socket.close();
        }
    }

    private TinyServer server;

    @Before public void startServer() throws Exception {
        server = new TinyServer();
    }

    @After public void stopServer() throws Exception {
        server.close();
    }

    private String url() {
        return "http://127.0.0.1:" + server.port() + "/api/auth/link/approve";
    }

    @Test public void reads_the_code_from_the_link_shown_in_the_qr() {
        assertEquals("ABC123", LinkApproval.codeFrom("https://openmusicbox.duckdns.org/link/?c=ABC123"));
        assertEquals("ABC123", LinkApproval.codeFrom("https://openmusicbox.duckdns.org/link/?c=abc123"));
        assertEquals("K7P2QM", LinkApproval.codeFrom("http://127.0.0.1:8010/link/?c=K7P2QM&v=3"));
        assertEquals("ABC123", LinkApproval.codeFrom("  https://x.test/link/?c=ABC123  "));
    }

    @Test public void accepts_a_code_typed_alone() {
        assertEquals("ABC123", LinkApproval.codeFrom("ABC123"));
        assertEquals("ABC123", LinkApproval.codeFrom("abc123"));
    }

    @Test public void ignores_anything_else() {
        assertEquals("", LinkApproval.codeFrom(null));
        assertEquals("", LinkApproval.codeFrom(""));
        assertEquals("", LinkApproval.codeFrom("https://openmusicbox.duckdns.org/link/"));
        assertEquals("", LinkApproval.codeFrom("https://openmusicbox.duckdns.org/link/?c=ABC"));
        assertEquals("", LinkApproval.codeFrom("https://openmusicbox.duckdns.org/link/?c=ABC1234"));
        assertEquals("", LinkApproval.codeFrom("una canción cualquiera"));
    }

    @Test public void builds_the_payload_with_escaped_values() {
        String payload = LinkApproval.payload("ABC123", "token", "uid-1", "a\"b@test", "Per\\sona\nSegunda");
        assertEquals("{\"code\":\"ABC123\",\"session\":{\"google_id_token\":\"token\","
                + "\"user\":{\"uid\":\"uid-1\",\"email\":\"a\\\"b@test\",\"name\":\"Per\\\\sona\\nSegunda\"}}}", payload);
    }

    @Test public void delivers_the_permission_to_the_server() throws Exception {
        String body = LinkApproval.payload("ABC123", "permiso", "uid-1", "a@b.test", "Persona");
        assertEquals("{\"ok\":true}", LinkApproval.approve(url(), body, 5000));
        assertEquals(body, server.received);
    }

    @Test public void an_expired_code_is_reported_as_such() {
        server.status = 404;
        try {
            LinkApproval.approve(url(), LinkApproval.payload("ABC123", "permiso", "u", "", ""), 5000);
        } catch (LinkApproval.Failure failure) {
            assertTrue(failure.isExpired());
            assertEquals(404, failure.status);
            return;
        }
        throw new AssertionError("Debía fallar con 404");
    }

    @Test public void a_used_code_is_reported_as_expired() {
        server.status = 409;
        try {
            LinkApproval.approve(url(), LinkApproval.payload("ABC123", "permiso", "u", "", ""), 5000);
        } catch (LinkApproval.Failure failure) {
            assertTrue(failure.isExpired());
            return;
        }
        throw new AssertionError("Debía fallar con 409");
    }

    @Test public void other_failures_are_not_confused_with_an_expired_code() {
        server.status = 500;
        try {
            LinkApproval.approve(url(), LinkApproval.payload("ABC123", "permiso", "u", "", ""), 5000);
        } catch (LinkApproval.Failure failure) {
            assertFalse(failure.isExpired());
            assertEquals(500, failure.status);
            return;
        }
        throw new AssertionError("Debía fallar con 500");
    }

    @Test public void an_unreachable_server_is_a_failure_without_status() {
        try {
            LinkApproval.approve("http://127.0.0.1:1/api/auth/link/approve", "{}", 1500);
        } catch (LinkApproval.Failure failure) {
            assertEquals(0, failure.status);
            assertFalse(failure.isExpired());
            return;
        }
        throw new AssertionError("Debía fallar sin conexión");
    }

    @Test public void the_default_endpoint_is_the_production_one() {
        assertEquals("https://openmusicbox.duckdns.org/api/auth/link/approve", LinkApproval.approveUrl());
    }

    @Test public void approve_url_honors_official_and_lan_qr_hosts_but_rejects_untrusted_domains() {
        assertEquals("https://openmusicbox.duckdns.org/api/auth/link/approve",
                LinkApproval.approveUrlFrom("https://openmusicbox.duckdns.org/link/?c=ABC123"));
        assertEquals("http://192.168.1.50:8015/api/auth/link/approve",
                LinkApproval.approveUrlFrom("http://192.168.1.50:8015/link/?c=ABC123"));
        assertEquals("http://10.0.0.5:8005/api/auth/link/approve",
                LinkApproval.approveUrlFrom("http://10.0.0.5:8005/link/?c=ABC123"));
        // Dominio ajeno o código suelto: siempre vuelve al servidor oficial por seguridad.
        assertEquals("https://openmusicbox.duckdns.org/api/auth/link/approve",
                LinkApproval.approveUrlFrom("https://evil.example/link/?c=ABC123"));
        assertEquals("https://openmusicbox.duckdns.org/api/auth/link/approve",
                LinkApproval.approveUrlFrom("ABC123"));
    }
}
