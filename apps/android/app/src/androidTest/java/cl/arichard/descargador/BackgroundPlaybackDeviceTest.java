package cl.arichard.descargador;

import android.app.Notification;
import android.app.NotificationManager;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.Bundle;
import android.os.SystemClock;
import android.service.notification.StatusBarNotification;
import android.view.KeyEvent;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import androidx.test.uiautomator.UiDevice;
import cl.arichard.descargador.model.Song;
import cl.arichard.descargador.player.PlayerManager;
import cl.arichard.descargador.service.MusicService;
import java.io.File;
import java.io.FileOutputStream;
import java.lang.reflect.Field;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.Arrays;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.Test;
import org.junit.runner.RunWith;
import static org.junit.Assert.*;

/**
 * Verificación exhaustiva en dispositivo real de la reproducción en segundo plano:
 * notificación persistente, pausa/reanudación con pantalla en Home, controles de audífonos
 * (ACTION_MEDIA_BUTTON), cambio de canción en segundo plano, onTaskRemoved y ACTION_STOP.
 */
@RunWith(AndroidJUnit4.class)
public class BackgroundPlaybackDeviceTest {

    @Test
    public void fullBackgroundPlaybackNotificationAndHeadphoneControlsFlow() throws Exception {
        var instrumentation = InstrumentationRegistry.getInstrumentation();
        var context = instrumentation.getTargetContext();
        assertEquals("cl.arichard.descargador.verification", context.getPackageName());

        if (Build.VERSION.SDK_INT >= 33) {
            instrumentation.getUiAutomation().grantRuntimePermission(
                    context.getPackageName(), "android.permission.POST_NOTIFICATIONS");
        }

        var device = UiDevice.getInstance(instrumentation);
        device.wakeUp();
        var activity = instrumentation.startActivitySync(new Intent(context, SettingsActivity.class)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));

        File track1File = createSilentWav(new File(context.getCacheDir(), "bg-test-track1.wav"), 60);
        File track2File = createSilentWav(new File(context.getCacheDir(), "bg-test-track2.wav"), 60);

        Song track1 = new Song(0, "Pista Uno BG", "Artista Verificación", "", 60_000, track1File.getPath(), "", 0);
        Song track2 = new Song(1, "Pista Dos BG", "Artista Verificación", "", 60_000, track2File.getPath(), "", 0);
        PlayerManager player = PlayerManager.getInstance();
        NotificationManager nm = (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);

        try {
            // 1. Iniciar reproducción en primer plano
            instrumentation.runOnMainSync(() -> {
                player.setCrossfadeSeconds(0);
                player.playSong(track1, Arrays.asList(track1, track2), false);
            });
            waitFor("Track 1 starts playing", () -> onMainBoolean(instrumentation, player::isPlaying), 6000);
            waitFor("MusicService enters foreground", MusicService::isInForeground, 4000);
            waitFor("Notification is posted with Track 1 title",
                    () -> "Pista Uno BG".equals(activeNotificationTitle(nm)), 4000);

            // 2. Ir a segundo plano (Home) y verificar que sigue sonando y la notificación persiste
            device.pressHome();
            SystemClock.sleep(800);
            int posBeforeBg = onMainInt(instrumentation, player::getCurrentPosition);
            SystemClock.sleep(3000);
            int posAfterBg = onMainInt(instrumentation, player::getCurrentPosition);
            assertTrue("Audio must keep advancing in background, delta=" + (posAfterBg - posBeforeBg),
                    posAfterBg - posBeforeBg >= 2000);
            assertTrue("MusicService must remain in foreground in background", MusicService.isInForeground());
            assertEquals("Notification must remain visible in background",
                    "Pista Uno BG", activeNotificationTitle(nm));

            // 3. Pausar en segundo plano: el servicio y la notificación NO deben desaparecer
            instrumentation.runOnMainSync(player::pause);
            waitFor("Playback pauses", () -> !onMainBoolean(instrumentation, player::isPlaying), 3000);
            SystemClock.sleep(4000);
            assertTrue("MusicService must stay in foreground while paused in background",
                    MusicService.isInForeground());
            assertEquals("Notification must remain visible while paused in background",
                    "Pista Uno BG", activeNotificationTitle(nm));

            // 4. Reanudar desde notificación (ACTION_TOGGLE) en segundo plano
            Intent toggleIntent = new Intent(context, MusicService.class).setAction(MusicService.ACTION_TOGGLE);
            context.startService(toggleIntent);
            waitFor("ACTION_TOGGLE resumes playback in background",
                    () -> onMainBoolean(instrumentation, player::isPlaying), 4000);
            int posAfterToggle = onMainInt(instrumentation, player::getCurrentPosition);
            SystemClock.sleep(2000);
            assertTrue("Audio advances after notification resume",
                    onMainInt(instrumentation, player::getCurrentPosition) - posAfterToggle >= 1200);
            assertTrue("MusicService stays in foreground after notification resume", MusicService.isInForeground());

            // 5. Pausar y reanudar con botones de audífonos (ACTION_MEDIA_BUTTON) en segundo plano
            sendMediaButton(context, KeyEvent.KEYCODE_MEDIA_PAUSE);
            waitFor("Headphone PAUSE pauses playback in background",
                    () -> !onMainBoolean(instrumentation, player::isPlaying), 4000);
            SystemClock.sleep(2000);
            assertTrue("MusicService stays in foreground after headphone pause", MusicService.isInForeground());
            assertEquals("Notification stays visible after headphone pause",
                    "Pista Uno BG", activeNotificationTitle(nm));

            sendMediaButton(context, KeyEvent.KEYCODE_MEDIA_PLAY);
            waitFor("Headphone PLAY resumes playback in background",
                    () -> onMainBoolean(instrumentation, player::isPlaying), 4000);
            int posAfterHeadphonePlay = onMainInt(instrumentation, player::getCurrentPosition);
            SystemClock.sleep(2000);
            assertTrue("Audio advances after headphone play",
                    onMainInt(instrumentation, player::getCurrentPosition) - posAfterHeadphonePlay >= 1200);

            // 6. Cambiar a la siguiente canción en segundo plano (ACTION_NEXT)
            Intent nextIntent = new Intent(context, MusicService.class).setAction(MusicService.ACTION_NEXT);
            context.startService(nextIntent);
            waitFor("ACTION_NEXT switches to Track 2 and plays in background", () -> {
                AtomicBoolean ok = new AtomicBoolean();
                instrumentation.runOnMainSync(() -> {
                    Song current = player.getCurrentSong();
                    ok.set(current != null && "Pista Dos BG".equals(current.getTitle()) && player.isPlaying());
                });
                return ok.get();
            }, 6000);
            waitFor("Notification updates to Track 2 title",
                    () -> "Pista Dos BG".equals(activeNotificationTitle(nm)), 4000);
            assertTrue("MusicService remains in foreground across track transition", MusicService.isInForeground());

            // 7. Simular cierre desde Recientes (onTaskRemoved) mientras suena -> debe seguir sonando
            MusicService serviceInstance = activeMusicService();
            assertNotNull("Active MusicService instance must exist", serviceInstance);
            instrumentation.runOnMainSync(() -> serviceInstance.onTaskRemoved(new Intent()));
            SystemClock.sleep(2000);
            assertTrue("Playback must continue after onTaskRemoved while playing",
                    onMainBoolean(instrumentation, player::isPlaying));
            assertTrue("MusicService must stay in foreground after onTaskRemoved while playing",
                    MusicService.isInForeground());
            assertEquals("Notification must remain visible after onTaskRemoved while playing",
                    "Pista Dos BG", activeNotificationTitle(nm));

            // 8. Descartar notificación (ACTION_STOP) -> pausa, quita notificación y detiene el servicio
            Intent stopIntent = new Intent(context, MusicService.class).setAction(MusicService.ACTION_STOP);
            context.startService(stopIntent);
            waitFor("ACTION_STOP exits foreground", () -> !MusicService.isInForeground(), 4000);
            waitFor("ACTION_STOP removes notification", () -> activeNotificationTitle(nm) == null, 4000);
            assertFalse("ACTION_STOP pauses playback", onMainBoolean(instrumentation, player::isPlaying));

            Bundle report = new Bundle();
            report.putString("status", "ALL_BACKGROUND_CHECKS_PASSED");
            report.putString("device_model", Build.MODEL);
            report.putInt("sdk_int", Build.VERSION.SDK_INT);
            instrumentation.sendStatus(0, report);
        } finally {
            instrumentation.runOnMainSync(() -> {
                player.stopAndRelease();
                activity.finish();
            });
            track1File.delete();
            track2File.delete();
        }
    }

    /**
     * Prueba exhaustiva de uso real en Samsung:
     * 1) Reproduce música y abre OTRA app real (Ajustes de Android).
     * 2) Bloquea la pantalla mientras suena (15 s) y verifica que el audio avanza con pantalla apagada.
     * 3) Pausa y deja la pantalla BLOQUEADA + otra app abierta durante 70 segundos (superando el límite
     *    de 60 s de servicios en segundo plano de Android).
     * 4) Con la pantalla TODAVÍA BLOQUEADA, envía KEYCODE_MEDIA_PLAY y KEYCODE_MEDIA_NEXT a nivel
     *    de sistema (como audífonos Bluetooth reales) y verifica que reanuda, avanza y cambia de pista.
     * 5) Comprueba dumpsys (servicio foreground + MediaSession activa) y cero ForegroundServiceStartNotAllowedException.
     */
    @Test
    public void longPausedWithLockedScreenAndOtherAppSurvivesAndRespondsToSystemMediaKeys() throws Exception {
        var instrumentation = InstrumentationRegistry.getInstrumentation();
        var context = instrumentation.getTargetContext();
        assertEquals("cl.arichard.descargador.verification", context.getPackageName());

        if (Build.VERSION.SDK_INT >= 33) {
            instrumentation.getUiAutomation().grantRuntimePermission(
                    context.getPackageName(), "android.permission.POST_NOTIFICATIONS");
        }

        var device = UiDevice.getInstance(instrumentation);
        device.wakeUp();
        device.executeShellCommand("logcat -c");
        var activity = instrumentation.startActivitySync(new Intent(context, SettingsActivity.class)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));

        File track1File = createSilentWav(new File(context.getCacheDir(), "bg-stress-track1.wav"), 120);
        File track2File = createSilentWav(new File(context.getCacheDir(), "bg-stress-track2.wav"), 120);

        Song track1 = new Song(0, "Stress Pista 1", "Samsung Test", "", 120_000, track1File.getPath(), "", 0);
        Song track2 = new Song(1, "Stress Pista 2", "Samsung Test", "", 120_000, track2File.getPath(), "", 0);
        PlayerManager player = PlayerManager.getInstance();
        NotificationManager nm = (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);

        try {
            // 1. Iniciar reproducción
            instrumentation.runOnMainSync(() -> {
                player.setCrossfadeSeconds(0);
                player.playSong(track1, Arrays.asList(track1, track2), false);
            });
            waitFor("Track 1 starts playing", () -> onMainBoolean(instrumentation, player::isPlaying), 6000);
            waitFor("MusicService enters foreground", MusicService::isInForeground, 4000);
            waitFor("Notification active", () -> "Stress Pista 1".equals(activeNotificationTitle(nm)), 4000);

            // 2. Abrir OTRA app real (Ajustes de Android) y bloquear la pantalla mientras suena
            device.executeShellCommand("am start -a android.settings.SETTINGS");
            SystemClock.sleep(1500);
            device.sleep();
            SystemClock.sleep(1000);
            assertFalse("Screen should be off/locked", device.isScreenOn());

            int posLockedStart = onMainInt(instrumentation, player::getCurrentPosition);
            SystemClock.sleep(15_000);
            int posLockedEnd = onMainInt(instrumentation, player::getCurrentPosition);
            assertTrue("Audio must keep playing smoothly for 15s with screen locked and another app open, delta="
                    + (posLockedEnd - posLockedStart), posLockedEnd - posLockedStart >= 13_000);
            assertTrue("MusicService stays foreground while playing with screen locked", MusicService.isInForeground());

            // 3. Pausar usando tecla multimedia del sistema con pantalla BLOQUEADA y esperar 70 segundos
            device.executeShellCommand("cmd media_session dispatch pause");
            waitFor("System KEYCODE_MEDIA_PAUSE pauses playback while locked",
                    () -> !onMainBoolean(instrumentation, player::isPlaying), MEDIA_KEY_TIMEOUT_MS);

            // Esperar 70 segundos completos con pantalla bloqueada y otra app abierta
            SystemClock.sleep(70_000);
            if (device.isScreenOn()) {
                device.sleep();
                SystemClock.sleep(500);
            }

            assertTrue("MusicService MUST still be in foreground after 70s paused with screen locked",
                    MusicService.isInForeground());
            assertEquals("Notification MUST still be present after 70s paused with screen locked",
                    "Stress Pista 1", activeNotificationTitle(nm));

            // Verificar en dumpsys del sistema que el servicio sigue en foreground y MediaSession activa
            String svcDump = device.executeShellCommand("dumpsys activity services cl.arichard.descargador.verification");
            assertTrue("dumpsys must show MusicService isForeground=true after 70s paused",
                    svcDump.contains("isForeground=true"));
            String sessionDump = device.executeShellCommand("dumpsys media_session");
            assertTrue("dumpsys must show MusicBoxSession active=true after 70s paused",
                    sessionDump.contains("MusicBoxSession") && sessionDump.contains("active=true"));

            // 4. Con pantalla TODAVÍA BLOQUEADA, reanudar con KEYCODE_MEDIA_PLAY del sistema (como audífonos)
            device.executeShellCommand("cmd media_session dispatch play");
            waitFor("System KEYCODE_MEDIA_PLAY resumes playback after 70s paused with screen locked",
                    () -> onMainBoolean(instrumentation, player::isPlaying), MEDIA_KEY_TIMEOUT_MS);
            int posResumedStart = onMainInt(instrumentation, player::getCurrentPosition);
            SystemClock.sleep(5_000);
            int posResumedEnd = onMainInt(instrumentation, player::getCurrentPosition);
            assertTrue("Audio must advance after locked-screen headphone resume, delta="
                    + (posResumedEnd - posResumedStart), posResumedEnd - posResumedStart >= 3_500);

            // 5. Cambiar a la siguiente pista con KEYCODE_MEDIA_NEXT con pantalla TODAVÍA BLOQUEADA
            device.executeShellCommand("cmd media_session dispatch next");
            waitFor("System KEYCODE_MEDIA_NEXT advances to Track 2 while locked", () -> {
                AtomicBoolean ok = new AtomicBoolean();
                instrumentation.runOnMainSync(() -> {
                    Song current = player.getCurrentSong();
                    ok.set(current != null && "Stress Pista 2".equals(current.getTitle()) && player.isPlaying());
                });
                return ok.get();
            }, MEDIA_KEY_TIMEOUT_MS);
            waitFor("Notification updates to Track 2 while locked",
                    () -> "Stress Pista 2".equals(activeNotificationTitle(nm)), 4000);
            int posTrack2Start = onMainInt(instrumentation, player::getCurrentPosition);
            SystemClock.sleep(4_000);
            int posTrack2End = onMainInt(instrumentation, player::getCurrentPosition);
            assertTrue("Track 2 advances smoothly while screen locked, delta="
                    + (posTrack2End - posTrack2Start), posTrack2End - posTrack2Start >= 2_500);

            // 6. Verificar logcat sin ForegroundServiceStartNotAllowedException ni crashes de servicio
            String logcat = device.executeShellCommand("logcat -d -s AndroidRuntime:E MusicService:W MusicBoxPlayer:E");
            assertFalse("No ForegroundServiceStartNotAllowedException allowed:\n" + logcat,
                    logcat.contains("ForegroundServiceStartNotAllowedException"));
            assertFalse("No ForegroundServiceDidNotStartInTimeException allowed:\n" + logcat,
                    logcat.contains("ForegroundServiceDidNotStartInTimeException"));

            Bundle report = new Bundle();
            report.putString("status", "LONG_LOCKED_STRESS_PASSED");
            report.putInt("locked_play_delta_ms", posLockedEnd - posLockedStart);
            report.putInt("resumed_after_70s_delta_ms", posResumedEnd - posResumedStart);
            report.putInt("track2_locked_delta_ms", posTrack2End - posTrack2Start);
            report.putString("device_model", Build.MODEL);
            report.putInt("sdk_int", Build.VERSION.SDK_INT);
            instrumentation.sendStatus(0, report);
        } finally {
            instrumentation.runOnMainSync(() -> {
                player.stopAndRelease();
                activity.finish();
            });
            device.wakeUp();
            track1File.delete();
            track2File.delete();
        }
    }

    /**
     * Prueba de streaming online real (YouTube) en segundo plano con pantalla bloqueada:
     * 1) Resuelve y reproduce pista online 1 (Thunder) con ExoPlayer.
     * 2) Abre Ajustes + bloquea pantalla y verifica streaming fluido durante 10 s.
     * 3) Pausa 15 s con pantalla bloqueada (KEYCODE_MEDIA_PAUSE) y reanuda (KEYCODE_MEDIA_PLAY).
     * 4) Cambia a pista online 2 (No sabía) con KEYCODE_MEDIA_NEXT con pantalla bloqueada
     *    (resolución HTTP/yt-dlp en segundo plano sin perder foreground).
     * 5) Salta cerca del final de la pista 2 en segundo plano y verifica avance natural al terminar.
     */
    @Test
    public void onlineStreamingInBackgroundWithLockedScreenPauseResumeAndNext() throws Exception {
        var instrumentation = InstrumentationRegistry.getInstrumentation();
        var context = instrumentation.getTargetContext();
        assertEquals("cl.arichard.descargador.verification", context.getPackageName());

        if (Build.VERSION.SDK_INT >= 33) {
            instrumentation.getUiAutomation().grantRuntimePermission(
                    context.getPackageName(), "android.permission.POST_NOTIFICATIONS");
        }

        var device = UiDevice.getInstance(instrumentation);
        device.wakeUp();
        device.executeShellCommand("logcat -c");
        var activity = instrumentation.startActivitySync(new Intent(context, SettingsActivity.class)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));

        Song online1 = new Song(0, "Thunder", "Imagine Dragons", "YouTube", 0, "youtube:fKopy74weus", "YouTube", 0);
        Song online2 = new Song(1, "No sabía", "Luis Jara", "YouTube", 0, "youtube:n0vo-mLGe6I", "YouTube", 0);
        PlayerManager player = PlayerManager.getInstance();
        boolean autoplayBefore = player.isAutoplay();
        NotificationManager nm = (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);
        java.util.List<String> errors = new java.util.concurrent.CopyOnWriteArrayList<>();
        PlayerManager.PlaybackListener errorListener = new PlayerManager.PlaybackListener() {
            @Override public void onTrackChanged(Song song) {}
            @Override public void onPlaybackStateChanged(boolean playing) {}
            @Override public void onProgressUpdate(int position, int duration) {}
            @Override public void onPlaybackError(String message) { errors.add(message); }
        };

        try {
            long startAt = SystemClock.elapsedRealtime();
            instrumentation.runOnMainSync(() -> {
                player.addListener(errorListener);
                player.setCrossfadeSeconds(0);
                player.setRepeatMode(PlayerManager.REPEAT_ALL);
                // La reproducción automática tiene prioridad sobre repetir; aquí se comprueba el bucle de la cola.
                player.setAutoplay(false);
                player.playSong(online1, Arrays.asList(online1, online2), false);
            });
            waitFor("Online track 1 resolves and starts playing (errors=" + errors + ")",
                    () -> onMainBoolean(instrumentation, player::isPlaying), 60_000);
            long track1ResolveMs = SystemClock.elapsedRealtime() - startAt;
            assertTrue("Online streaming must use ExoPlayer", onMainBoolean(instrumentation, player::isUsingExoPlayer));
            waitFor("MusicService in foreground for online stream", MusicService::isInForeground, 4000);
            waitFor("Notification shows Thunder", () -> "Thunder".equals(activeNotificationTitle(nm)), 4000);

            // Abrir otra app y bloquear pantalla mientras reproduce streaming online
            device.executeShellCommand("am start -a android.settings.SETTINGS");
            SystemClock.sleep(1200);
            device.sleep();
            SystemClock.sleep(800);

            int pos1Start = onMainInt(instrumentation, player::getCurrentPosition);
            SystemClock.sleep(10_000);
            int pos1End = onMainInt(instrumentation, player::getCurrentPosition);
            assertTrue("Online stream 1 must advance smoothly while locked, delta=" + (pos1End - pos1Start)
                    + ", errors=" + errors, pos1End - pos1Start >= 7_000);
            assertTrue("MusicService remains foreground during locked online stream", MusicService.isInForeground());

            // Pausar 15 s y reanudar con teclas multimedia del sistema con pantalla bloqueada
            device.executeShellCommand("cmd media_session dispatch pause");
            waitFor("Online stream pauses via KEYCODE_MEDIA_PAUSE",
                    () -> !onMainBoolean(instrumentation, player::isPlaying), MEDIA_KEY_TIMEOUT_MS);
            SystemClock.sleep(15_000);
            if (device.isScreenOn()) {
                device.sleep();
                SystemClock.sleep(500);
            }
            assertTrue("MusicService stays foreground while online stream is paused", MusicService.isInForeground());
            assertEquals("Notification stays visible while online stream is paused",
                    "Thunder", activeNotificationTitle(nm));

            device.executeShellCommand("cmd media_session dispatch play");
            waitFor("Online stream resumes via KEYCODE_MEDIA_PLAY while locked",
                    () -> onMainBoolean(instrumentation, player::isPlaying), MEDIA_KEY_TIMEOUT_MS);
            int posResumeStart = onMainInt(instrumentation, player::getCurrentPosition);
            SystemClock.sleep(4_000);
            int posResumeEnd = onMainInt(instrumentation, player::getCurrentPosition);
            assertTrue("Online stream advances after locked resume, delta=" + (posResumeEnd - posResumeStart),
                    posResumeEnd - posResumeStart >= 2_500);

            // Cambiar a pista online 2 con KEYCODE_MEDIA_NEXT con pantalla bloqueada (resolución online en segundo plano)
            long nextStartAt = SystemClock.elapsedRealtime();
            device.executeShellCommand("cmd media_session dispatch next");
            waitFor("Online track 2 resolves and plays in background while locked (errors=" + errors + ")", () -> {
                AtomicBoolean ok = new AtomicBoolean();
                instrumentation.runOnMainSync(() -> {
                    Song current = player.getCurrentSong();
                    ok.set(current != null && "No sabía".equals(current.getTitle()) && player.isPlaying());
                });
                return ok.get();
            }, 60_000);
            long track2ResolveMs = SystemClock.elapsedRealtime() - nextStartAt;
            assertTrue("MusicService never lost foreground across online track switch", MusicService.isInForeground());
            waitFor("Notification updates to No sabía while locked",
                    () -> "No sabía".equals(activeNotificationTitle(nm)), 4000);

            int pos2Start = onMainInt(instrumentation, player::getCurrentPosition);
            SystemClock.sleep(4_000);
            int pos2End = onMainInt(instrumentation, player::getCurrentPosition);
            assertTrue("Online track 2 advances smoothly while locked, delta=" + (pos2End - pos2Start),
                    pos2End - pos2Start >= 2_500);

            // Saltar a la mitad de la pista 2 (seek online en segundo plano) y confirmar que la MediaSession actualiza posición
            int dur2 = onMainInt(instrumentation, player::getDuration);
            assertTrue("Online track 2 must report valid duration, got " + dur2, dur2 > 30_000);
            int midTarget = dur2 / 2;
            instrumentation.runOnMainSync(() -> player.seekTo(midTarget));
            waitFor("Online track 2 seeks to midpoint while locked",
                    () -> Math.abs(onMainInt(instrumentation, player::getCurrentPosition) - midTarget) < 5_000, 10_000);
            // Tras saltar, el flujo en línea vuelve a llenar el búfer; lo que importa es que retome sin errores.
            waitFor("Online track 2 plays after midpoint seek while locked, target=" + midTarget,
                    () -> onMainInt(instrumentation, player::getCurrentPosition) >= midTarget + 1_200, 20_000);
            String sessionAfterSeek = device.executeShellCommand("dumpsys media_session");
            assertTrue("MediaSession must stay active after locked online seek",
                    sessionAfterSeek.contains("MusicBoxSession") && sessionAfterSeek.contains("active=true"));

            // Saltar cerca del final de pista 2 y confirmar avance natural en segundo plano (REPEAT_ALL -> vuelve a Thunder)
            instrumentation.runOnMainSync(() -> player.seekTo(dur2 - 2_500));
            waitFor("Natural completion advances back to Thunder in background while locked (errors=" + errors + ")", () -> {
                AtomicBoolean ok = new AtomicBoolean();
                instrumentation.runOnMainSync(() -> {
                    Song current = player.getCurrentSong();
                    ok.set(current != null && "Thunder".equals(current.getTitle()) && player.isPlaying());
                });
                return ok.get();
            }, 60_000);
            assertTrue("MusicService stays foreground after natural online track completion",
                    MusicService.isInForeground());
            assertTrue("Zero playback errors during full online background flow: " + errors, errors.isEmpty());

            String logcat = device.executeShellCommand("logcat -d -s AndroidRuntime:E MusicService:W MusicBoxPlayer:E");
            assertFalse("No ForegroundServiceStartNotAllowedException allowed:\n" + logcat,
                    logcat.contains("ForegroundServiceStartNotAllowedException"));
            assertFalse("No ForegroundServiceDidNotStartInTimeException allowed:\n" + logcat,
                    logcat.contains("ForegroundServiceDidNotStartInTimeException"));

            Bundle report = new Bundle();
            report.putString("status", "ONLINE_STREAMING_BACKGROUND_PASSED");
            report.putLong("track1_resolve_ms", track1ResolveMs);
            report.putLong("track2_resolve_ms", track2ResolveMs);
            report.putInt("locked_stream1_delta_ms", pos1End - pos1Start);
            report.putInt("locked_resume_delta_ms", posResumeEnd - posResumeStart);
            report.putInt("locked_stream2_delta_ms", pos2End - pos2Start);
            instrumentation.sendStatus(0, report);
        } finally {
            instrumentation.runOnMainSync(() -> {
                player.removeListener(errorListener);
                player.stopAndRelease();
                player.setAutoplay(autoplayBefore);
                activity.finish();
            });
            device.wakeUp();
        }
    }

    /**
     * Verifica en dispositivo real:
     * 1) Ambos clientes rápidos InnerTube (VISIONOS y ANDROID_VR) resuelven audio real en YouTube.
     * 2) Deslizar hacia abajo en NowPlayingActivity (tanto flick rápido como arrastre moderado)
     *    cierra el reproductor al primer intento sin rebotar.
     */
    @Test
    public void fastFallbackClientsAndNowPlayingSwipeDownWorkOnRealDevice() throws Exception {
        var instrumentation = InstrumentationRegistry.getInstrumentation();
        var context = instrumentation.getTargetContext();
        assertEquals("cl.arichard.descargador.verification", context.getPackageName());

        // 1. Verificar ambos clientes rápidos InnerTube en vivo
        org.json.JSONObject visionInfo = cl.arichard.descargador.util.YoutubeApi.resolveAudioStream(
                "fKopy74weus", cl.arichard.descargador.util.YoutubeApi.FAST_CLIENT_VISIONOS);
        org.json.JSONObject vrInfo = cl.arichard.descargador.util.YoutubeApi.resolveAudioStream(
                "fKopy74weus", cl.arichard.descargador.util.YoutubeApi.FAST_CLIENT_ANDROID_VR);
        assertNotNull("VISIONOS fast client should resolve stream", visionInfo);
        assertFalse("VISIONOS URL must not be empty", visionInfo.optString("url", "").isEmpty());
        assertNotNull("ANDROID_VR 2nd fast client should resolve stream", vrInfo);
        assertFalse("ANDROID_VR URL must not be empty", vrInfo.optString("url", "").isEmpty());

        // 2. Verificar swipe-down real en NowPlayingActivity (flick rápido + arrastre moderado)
        var device = UiDevice.getInstance(instrumentation);
        device.wakeUp();
        File trackFile = createSilentWav(new File(context.getCacheDir(), "swipe-test-track.wav"), 30);
        Song track = new Song(0, "Swipe Test", "MusicBox", "", 30_000, trackFile.getPath(), "", 0);
        PlayerManager player = PlayerManager.getInstance();
        try {
            instrumentation.runOnMainSync(() -> {
                player.setCrossfadeSeconds(0);
                player.playSong(track, Arrays.asList(track), false);
            });
            waitFor("Track starts before opening NowPlayingActivity",
                    () -> onMainBoolean(instrumentation, player::isPlaying), 6000);

            int w = device.getDisplayWidth();
            int h = device.getDisplayHeight();

            // Caso A: flick rápido corto hacia abajo sobre la portada
            var act1 = instrumentation.startActivitySync(new Intent(context, NowPlayingActivity.class)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            SystemClock.sleep(600);
            device.swipe(w / 2, (int) (h * 0.35f), (int) (w * 0.48f), (int) (h * 0.48f), 6);
            waitFor("Quick downward flick must dismiss NowPlayingActivity without bouncing",
                    () -> onMainBoolean(instrumentation, () -> act1.isFinishing() || act1.isDestroyed()), 3000);

            // Caso B: arrastre lento/moderado hacia abajo desde el centro
            var act2 = instrumentation.startActivitySync(new Intent(context, NowPlayingActivity.class)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            SystemClock.sleep(600);
            device.swipe(w / 2, (int) (h * 0.32f), (int) (w * 0.54f), (int) (h * 0.55f), 28);
            waitFor("Moderate downward drag must dismiss NowPlayingActivity without bouncing",
                    () -> onMainBoolean(instrumentation, () -> act2.isFinishing() || act2.isDestroyed()), 3000);

            Bundle report = new Bundle();
            report.putString("status", "FALLBACK_AND_SWIPE_DISMISS_PASSED");
            report.putBoolean("visionos_ok", true);
            report.putBoolean("android_vr_ok", true);
            instrumentation.sendStatus(0, report);
        } finally {
            instrumentation.runOnMainSync(player::stopAndRelease);
            trackFile.delete();
        }
    }

    private static void sendMediaButton(Context context, int keyCode) {
        Intent down = new Intent(context, MusicService.class)
                .setAction(Intent.ACTION_MEDIA_BUTTON)
                .putExtra(Intent.EXTRA_KEY_EVENT, new KeyEvent(KeyEvent.ACTION_DOWN, keyCode));
        Intent up = new Intent(context, MusicService.class)
                .setAction(Intent.ACTION_MEDIA_BUTTON)
                .putExtra(Intent.EXTRA_KEY_EVENT, new KeyEvent(KeyEvent.ACTION_UP, keyCode));
        context.startService(down);
        context.startService(up);
    }

    private static MusicService activeMusicService() throws Exception {
        Field field = MusicService.class.getDeclaredField("active");
        field.setAccessible(true);
        return (MusicService) field.get(null);
    }

    private static String activeNotificationTitle(NotificationManager nm) {
        if (nm == null) return null;
        for (StatusBarNotification sbn : nm.getActiveNotifications()) {
            if (sbn.getId() == MusicService.NOTIFICATION_ID) {
                CharSequence title = sbn.getNotification().extras.getCharSequence(Notification.EXTRA_TITLE);
                return title == null ? "" : title.toString();
            }
        }
        return null;
    }

    private static File createSilentWav(File file, int seconds) throws Exception {
        int bytes = 16000 * 2 * seconds;
        ByteBuffer wave = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN);
        wave.put(new byte[]{'R','I','F','F'}).putInt(36 + bytes).put(new byte[]{'W','A','V','E','f','m','t',' '});
        wave.putInt(16).putShort((short) 1).putShort((short) 1).putInt(16000).putInt(32000);
        wave.putShort((short) 2).putShort((short) 16).put(new byte[]{'d','a','t','a'}).putInt(bytes);
        try (FileOutputStream output = new FileOutputStream(file)) {
            output.write(wave.array());
            byte[] silence = new byte[32000];
            for (int second = 0; second < seconds; second++) output.write(silence);
        }
        return file;
    }

    private interface Check { boolean ok(); }
    private interface BoolSupplier { boolean get(); }
    private interface IntSupplier { int get(); }

    private static boolean onMainBoolean(android.app.Instrumentation inst, BoolSupplier fn) {
        AtomicBoolean result = new AtomicBoolean();
        inst.runOnMainSync(() -> result.set(fn.get()));
        return result.get();
    }

    private static int onMainInt(android.app.Instrumentation inst, IntSupplier fn) {
        AtomicInteger result = new AtomicInteger();
        inst.runOnMainSync(() -> result.set(fn.get()));
        return result.get();
    }

    /**
     * Las teclas se envían por el servicio de sesiones multimedia, la misma ruta que un botón de auriculares o Bluetooth.
     * Con la pantalla bloqueada Android 15 descarta «input keyevent» por no haber ventana con foco.
     */
    private static final long MEDIA_KEY_TIMEOUT_MS = 6_000;

    private static void waitFor(String description, Check check, long timeoutMs) {
        long deadline = SystemClock.elapsedRealtime() + timeoutMs;
        while (!check.ok() && SystemClock.elapsedRealtime() < deadline) SystemClock.sleep(60);
        assertTrue(description, check.ok());
    }
}
