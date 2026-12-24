package cl.arichard.descargador;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.graphics.Rect;
import android.view.View;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;
import androidx.appcompat.widget.AppCompatAutoCompleteTextView;
import androidx.recyclerview.widget.RecyclerView;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import androidx.test.uiautomator.By;
import androidx.test.uiautomator.Configurator;
import androidx.test.uiautomator.UiDevice;
import androidx.test.uiautomator.UiObject2;
import androidx.test.uiautomator.Until;
import cl.arichard.descargador.data.ClickStats;
import cl.arichard.descargador.data.MusicScanner;
import cl.arichard.descargador.data.PlaylistManager;
import cl.arichard.descargador.data.SearchHistoryManager;
import cl.arichard.descargador.model.SearchResult;
import cl.arichard.descargador.model.Song;
import cl.arichard.descargador.player.PlayerManager;
import cl.arichard.descargador.util.PlaylistPicker;
import cl.arichard.descargador.util.Tr;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.Supplier;
import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import static org.junit.Assert.*;
import static org.junit.Assume.*;

@RunWith(AndroidJUnit4.class)
public class HomePolishDeviceTest {
    private Context context;
    private UiDevice device;
    private String pkg;
    private List<Song> samples;
    private final PlayerManager player = PlayerManager.getInstance();
    private static final String SHORT = "Verificación breve";
    private static final String LONG = "Verificación de una playlist con un nombre bastante largo para ocupar varias líneas";

    private <T> T main(Supplier<T> action) {
        AtomicReference<T> result = new AtomicReference<>();
        InstrumentationRegistry.getInstrumentation().runOnMainSync(() -> result.set(action.get()));
        return result.get();
    }

    private void action(Runnable action) { main(() -> { action.run(); return true; }); }

    private void waitFor(Supplier<Boolean> condition) throws Exception {
        long deadline = System.currentTimeMillis() + 20000;
        while (!condition.get() && System.currentTimeMillis() < deadline) Thread.sleep(100);
        assertTrue("Expected polished interface state", condition.get());
    }

    private UiObject2 view(String id) {
        UiObject2 result = device.wait(Until.findObject(By.res(pkg, id)), 10000);
        assertNotNull("Visible: " + id, result);
        return result;
    }

    private Activity launch(Class<? extends Activity> type) throws Exception {
        Activity activity = InstrumentationRegistry.getInstrumentation().startActivitySync(
                new Intent(context, type).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK));
        waitFor(() -> main(activity::hasWindowFocus));
        if (activity instanceof MainActivity) waitFor(() -> main(() -> {
            android.view.ViewGroup root = activity.findViewById(android.R.id.content);
            for (int index = 0; index < root.getChildCount(); index++)
                if (root.getChildAt(index) instanceof cl.arichard.descargador.util.AnimatedSplashView) return false;
            return true;
        }));
        if (activity instanceof MainActivity) waitFor(() -> main(() ->
                new androidx.lifecycle.ViewModelProvider((MainActivity) activity).get(MainUiState.class).libraryLoaded));
        return activity;
    }

    @Before public void setup() throws Exception {
        context = InstrumentationRegistry.getInstrumentation().getTargetContext();
        pkg = context.getPackageName();
        assumeTrue("Independent verification only", pkg.equals("cl.arichard.descargador.verification"));
        device = UiDevice.getInstance(InstrumentationRegistry.getInstrumentation());
        Configurator.getInstance().setWaitForIdleTimeout(0).setWaitForSelectorTimeout(2000);
        device.wakeUp();
        device.pressHome();
        samples = new ArrayList<>();
        for (Song song : MusicScanner.scanAllMusic(context))
            if (song.getPath().contains("/" + pkg + "/files/Music/Verification/")) samples.add(song);
        assumeTrue("Synthetic verification samples exist", samples.size() >= 3);
        context.getSharedPreferences("musicbox_prefs", 0).edit().putBoolean("dark_mode", true).commit();
        // La app reabre la última carpeta visitada; cada prueba debe empezar en Inicio y no donde terminó la anterior.
        context.getSharedPreferences("library_navigation", 0).edit().clear().commit();
    }

    @After public void stopAudio() { action(player::stopAndRelease); }

    private static List<View> mixCards(View view, List<View> found) {
        if ("homeMixCard".equals(view.getTag())) found.add(view);
        if (view instanceof android.view.ViewGroup)
            for (int i = 0; i < ((android.view.ViewGroup) view).getChildCount(); i++) mixCards(((android.view.ViewGroup) view).getChildAt(i), found);
        return found;
    }

    @Test public void homeMixesShowCoversAndWeeklyMixSkipsSongsSavedLater() throws Exception {
        String[] ids = {"JVQxUFuvLSg", "N5SC0seO8jg", "Q0TEUMPIhk8", "fHI8X4OXluQ", "kTJczUoc26U", "TUVcZfQe-Kw"};
        List<SearchResult> pool = new ArrayList<>();
        for (int i = 0; i < ids.length; i++)
            pool.add(new SearchResult(ids[i], "Mix verificación " + i, "Artista " + i, 200,
                    "https://i.ytimg.com/vi/" + ids[i] + "/mqdefault.jpg", "https://www.youtube.com/watch?v=" + ids[i]));
        String playlist = "Verificación mix semanal";
        PlaylistManager manager = PlaylistManager.getInstance(context);
        context.getSharedPreferences("recommendations", 0).edit().remove("weekly:guest").commit();
        MainActivity activity = (MainActivity) launch(PreviewMainActivity.class);
        Class<?> mixType = Class.forName("cl.arichard.descargador.data.RecommendationEngine$Mix");
        java.lang.reflect.Constructor<?> newMix = mixType.getDeclaredConstructor(String.class, String.class, List.class);
        newMix.setAccessible(true);
        List<Object> mixes = new ArrayList<>();
        mixes.add(newMix.newInstance("Semilla", "Taylor Swift", new ArrayList<>(pool)));
        mixes.add(newMix.newInstance("Otra semilla", "", new ArrayList<>(pool.subList(0, 3))));
        java.lang.reflect.Constructor<?> newResult = cl.arichard.descargador.data.RecommendationEngine.Result.class
                .getDeclaredConstructor(List.class, List.class, String.class, List.class, List.class);
        newResult.setAccessible(true);
        Object result = newResult.newInstance(new ArrayList<>(pool), new ArrayList<>(), "seeds", mixes, new ArrayList<>(pool));
        Method render = MainActivity.class.getDeclaredMethod("populateHomeMixes"); render.setAccessible(true);
        Method ensure = MainActivity.class.getDeclaredMethod("ensureRecommender"); ensure.setAccessible(true);
        MainUiState state = main(() -> new androidx.lifecycle.ViewModelProvider(activity).get(MainUiState.class));
        Runnable apply = () -> action(() -> {
            state.forYou = (cl.arichard.descargador.data.RecommendationEngine.Result) result;
            try { ensure.invoke(activity); render.invoke(activity); } catch (Exception e) { throw new AssertionError(e); } });
        Thread.sleep(1500);
        try {
            apply.run();
            LinearLayout host = activity.findViewById(R.id.homeMixes);
            List<View> cards = main(() -> mixCards(host, new ArrayList<>()));
            assertTrue("Weekly and quick mixes are shown", cards.size() >= 3);
            assertEquals(Tr.t("Tu mix semanal") + ", 6" + Tr.t(" canciones"), main(() -> cards.get(0).getContentDescription().toString()));
            assertEquals(Tr.t("Mix de %1").replace("%1", "Taylor Swift") + ", 6" + Tr.t(" canciones"),
                    main(() -> cards.get(1).getContentDescription().toString()));
            assertTrue("Cover collage is square", main(() -> {
                View art = ((android.view.ViewGroup) cards.get(0)).getChildAt(0);
                return art.getWidth() > 0 && art.getWidth() == art.getHeight();
            }));
            action(() -> { View scroll = activity.findViewById(R.id.homeMixes);
                int[] at = new int[2]; scroll.getLocationInWindow(at);
                for (android.view.ViewParent parent = scroll.getParent(); parent != null; parent = parent.getParent())
                    if (parent instanceof android.widget.ScrollView || parent instanceof androidx.core.widget.NestedScrollView) {
                        ((View) parent).scrollTo(0, Math.max(0, scroll.getTop() - 40)); break; } });
            Thread.sleep(2500);
            apply.run();
            Thread.sleep(1500);
            device.takeScreenshot(new java.io.File(context.getExternalFilesDir(null), "home-mixes.png"));
            // Llamar populateHomeMixes sin cambios no destruye ni recrea las tarjetas (cero parpadeo al volver de pestaña).
            View firstCardBefore = cards.get(0);
            apply.run();
            List<View> cardsAfterNoChange = main(() -> mixCards(host, new ArrayList<>()));
            assertSame("Mix cards are preserved when unchanged", firstCardBefore, cardsAfterNoChange.get(0));
            // Guardar una canción después de generar el mix la quita de la tarjeta y de la cola.
            manager.createPlaylist(playlist);
            manager.addSongToPlaylist(playlist, "youtube:" + ids[0]);
            apply.run();
            List<View> refreshed = main(() -> mixCards(host, new ArrayList<>()));
            assertEquals(Tr.t("Tu mix semanal") + ", 5" + Tr.t(" canciones"), main(() -> refreshed.get(0).getContentDescription().toString()));
            // Tocar el botón circular de play reproduce directo saltando la canción guardada.
            View playCircle = main(() -> refreshed.get(0).findViewWithTag("homeMixPlay"));
            assertNotNull("Play button exists on mix card", playCircle);
            action(playCircle::performClick);
            waitFor(() -> !player.getQueue().isEmpty());
            for (Song song : player.getQueue()) assertNotEquals("youtube:" + ids[0], song.getPath());
            assertEquals(5, player.getQueue().size());
            // Volver a MainActivity y tocar la tarjeta abre la página dedicada del Mix.
            device.pressBack();
            Thread.sleep(600);
            android.app.Instrumentation.ActivityMonitor mixMonitor =
                    InstrumentationRegistry.getInstrumentation().addMonitor(ArtistActivity.class.getName(), null, false);
            try {
                action(() -> refreshed.get(0).performClick());
                ArtistActivity mixActivity = (ArtistActivity) mixMonitor.waitForActivityWithTimeout(8000);
                assertNotNull("Clicking a mix card opens its dedicated detail page", mixActivity);
                try {
                    View titleView = main(() -> mixActivity.getWindow().getDecorView().findViewWithTag("mixPageTitle"));
                    assertNotNull("Mix page renders title", titleView);
                    assertEquals(Tr.t("Tu mix semanal"), main(() -> ((android.widget.TextView) titleView).getText().toString()));
                } finally {
                    action(mixActivity::finish);
                }
            } finally {
                InstrumentationRegistry.getInstrumentation().removeMonitor(mixMonitor);
            }
        } finally {
            manager.deletePlaylist(playlist);
            context.getSharedPreferences("recommendations", 0).edit().remove("weekly:guest").commit();
            action(activity::finish);
        }
    }

    @Test public void recentPlaysRenderAsTwoColumnGridWithoutNestedScroll() throws Exception {
        SearchHistoryManager history = SearchHistoryManager.getInstance(context);
        List<Song> subset = samples.size() >= 4 ? new ArrayList<>(samples.subList(0, 4)) : new ArrayList<>(samples);
        for (Song song : subset) history.recordPlayedSong(song);
        MainActivity activity = (MainActivity) launch(PreviewMainActivity.class);
        try {
            View section = activity.findViewById(R.id.sectionRecentPlays);
            LinearLayout grid = activity.findViewById(R.id.layoutRecentPlaysCards);
            waitFor(() -> main(() -> section.getVisibility() == View.VISIBLE && grid.getChildCount() > 0));
            assertEquals("Recent plays section visible", View.VISIBLE, (int) main(section::getVisibility));
            assertFalse("No nested HorizontalScrollView around recent plays",
                    main(() -> grid.getParent() instanceof android.widget.HorizontalScrollView));
            int expectedRows = (subset.size() + 1) / 2;
            assertEquals("Two-column grid row count", expectedRows, (int) main(grid::getChildCount));
            List<View> cards = main(() -> {
                List<View> found = new ArrayList<>();
                for (int r = 0; r < grid.getChildCount(); r++) {
                    View row = grid.getChildAt(r);
                    if (row instanceof android.view.ViewGroup) {
                        android.view.ViewGroup rg = (android.view.ViewGroup) row;
                        for (int c = 0; c < rg.getChildCount(); c++) {
                            View child = rg.getChildAt(c);
                            if ("recentPlayCard".equals(child.getTag())) found.add(child);
                        }
                    }
                }
                return found;
            });
            assertEquals("All recent songs rendered as cards", subset.size(), cards.size());
            waitFor(() -> main(() -> cards.get(0).getWidth() > 100 && cards.get(0).getHeight() > cards.get(0).getWidth()));
            action(() -> {
                for (android.view.ViewParent parent = section.getParent(); parent != null; parent = parent.getParent()) {
                    if (parent instanceof android.widget.ScrollView || parent instanceof androidx.core.widget.NestedScrollView) {
                        Rect pos = new Rect();
                        section.getDrawingRect(pos);
                        ((android.view.ViewGroup) parent).offsetDescendantRectToMyCoords(section, pos);
                        ((View) parent).scrollTo(0, Math.max(0, pos.top - 32));
                        break;
                    }
                }
            });
            Thread.sleep(600);
            device.takeScreenshot(new java.io.File(context.getExternalFilesDir(null), "home-recent.png"));
        } finally {
            context.getSharedPreferences("search_history_prefs", 0).edit().clear().commit();
            action(activity::finish);
        }
    }

    @Test public void topLibraryShowsOneRowForThreeCopiesWithoutMutatingTheLibrary() throws Exception {
        MainActivity activity = (MainActivity) launch(PreviewMainActivity.class);
        waitFor(() -> main(() -> new androidx.lifecycle.ViewModelProvider(activity).get(MainUiState.class).libraryLoaded));
        Field libraryField = MainActivity.class.getDeclaredField("allSongs"); libraryField.setAccessible(true);
        Method render = MainActivity.class.getDeclaredMethod("populateTopLibrary"); render.setAccessible(true);
        @SuppressWarnings("unchecked") List<Song> library = (List<Song>) libraryField.get(activity);
        List<Song> original = main(() -> new ArrayList<>(library));
        Song raw = new Song(1, "Muestra duplicada [dupFixture1]", null, "", 9000, "/fixture/a [dupFixture1].mp3", "A", 3);
        Song tagged = new Song(2, "Muestra duplicada", "Artista de prueba", "", 9000, "/fixture/b [dupFixture1].mp3", "B", 2);
        Song third = new Song(3, tagged.getTitle(), tagged.getArtist(), "", 9000, "/fixture/c [dupFixture1].mp3", "C", 1);
        ClickStats stats = ClickStats.getInstance(context);
        stats.record(tagged);
        String before = stats.exportJson().toString();
        try {
            action(() -> { library.clear(); library.addAll(java.util.Arrays.asList(raw, tagged, third));
                try { render.invoke(activity); } catch (Exception e) { throw new AssertionError(e); } });
            Field listField = MainActivity.class.getDeclaredField("layoutTopLibraryList"); listField.setAccessible(true);
            LinearLayout list = (LinearLayout) listField.get(activity);
            waitFor(() -> main(() -> list.getChildCount() == 1
                    && "Muestra duplicada".contentEquals(((TextView) list.getChildAt(0).findViewById(R.id.txtSongTitle)).getText())));
            assertEquals("Muestra duplicada", main(() -> ((TextView) list.getChildAt(0).findViewById(R.id.txtSongTitle)).getText().toString()));
            assertEquals(3, (int) main(library::size));
            assertEquals(before, stats.exportJson().toString());
        } finally { action(() -> { library.clear(); library.addAll(original); activity.finish(); }); }
    }

    @Test public void topCollectionsOpenCorrectSongsAndKeepEqualCardHeights() throws Exception {
        PlaylistManager manager = PlaylistManager.getInstance(context);
        for (String name : new String[]{SHORT, LONG}) {
            manager.createPlaylist(name);
            manager.addSongToPlaylist(name, samples.get(0).getPath());
        }
        for (int count = 0; count < 20; count++) ClickStats.getInstance(context).record(samples.get(0));
        MainActivity activity = (MainActivity) launch(PreviewMainActivity.class);
        waitFor(() -> main(() -> collection(activity, SHORT) != null && collection(activity, LONG) != null));
        waitFor(() -> main(() -> collection(activity, SHORT).getHeight() > 0));
        assertEquals(main(() -> collection(activity, SHORT).getHeight()), main(() -> collection(activity, LONG).getHeight()));
        action(() -> collection(activity, LONG).performClick());
        waitFor(() -> main(() -> ((TextView) activity.findViewById(R.id.txtLibraryTitle)).getText().toString().equals(LONG)));
        assertTrue(main(() -> ((RecyclerView) activity.findViewById(R.id.recyclerLibrary)).getAdapter().getItemCount() > 0));
        action(() -> activity.findViewById(R.id.navTabSearch).performClick());
        waitFor(() -> main(() -> collection(activity, samples.get(0).getFolder()) != null));
        action(() -> collection(activity, samples.get(0).getFolder()).performClick());
        waitFor(() -> main(() -> ((TextView) activity.findViewById(R.id.txtLibraryTitle)).getText().toString().equals(samples.get(0).getFolder())));
        assertTrue(main(() -> ((RecyclerView) activity.findViewById(R.id.recyclerLibrary)).getAdapter().getItemCount() >= 3));
    }

    private View collection(MainActivity activity, String name) {
        LinearLayout cards = activity.findViewById(R.id.layoutTopCollections);
        for (int index = 0; index < cards.getChildCount(); index++) {
            View card = cards.getChildAt(index);
            if (name.equals(((TextView) card.findViewById(R.id.txtFolderName)).getText().toString())) return card;
        }
        return null;
    }

    /** Con la música en pausa la pantalla no debe recalcular el diseño en cada cuadro: gasta batería e impide quedar inactiva. */
    @Test public void nowPlayingStaysIdleWhilePaused() throws Exception {
        action(() -> player.playSong(samples.get(0), Collections.singletonList(samples.get(0))));
        waitFor(() -> main(() -> !player.isLoading()));
        action(player::pause);
        context.startActivity(new Intent(context, NowPlayingActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK));
        AtomicReference<android.app.Activity> resumed = new AtomicReference<>();
        waitFor(() -> main(() -> {
            for (android.app.Activity a : androidx.test.runner.lifecycle.ActivityLifecycleMonitorRegistry.getInstance()
                    .getActivitiesInStage(androidx.test.runner.lifecycle.Stage.RESUMED))
                if (a instanceof NowPlayingActivity) resumed.set(a);
            return resumed.get() != null;
        }));
        Thread.sleep(2500);
        View root = main(() -> resumed.get().getWindow().getDecorView());
        int[] layouts = {0};
        android.view.ViewTreeObserver.OnGlobalLayoutListener listener = () -> layouts[0]++;
        action(() -> root.getViewTreeObserver().addOnGlobalLayoutListener(listener));
        Thread.sleep(700);
        action(() -> root.getViewTreeObserver().removeOnGlobalLayoutListener(listener));
        action(() -> resumed.get().finish());
        assertTrue("Layout passes while paused: " + layouts[0], layouts[0] <= 2);
    }

    @Test public void queueArtworkHasAnInsetAndRoundedClipping() throws Exception {
        action(() -> player.playSong(samples.get(0), Collections.singletonList(samples.get(0))));
        waitFor(() -> main(() -> !player.isLoading()));
        action(player::pause);
        NowPlayingActivity activity = (NowPlayingActivity) launch(NowPlayingActivity.class);
        Field panelField = NowPlayingActivity.class.getDeclaredField("queuePanel");
        panelField.setAccessible(true);
        Object panel = panelField.get(activity);
        Field recyclerField = panel.getClass().getDeclaredField("recycler");
        recyclerField.setAccessible(true);
        RecyclerView list = (RecyclerView) recyclerField.get(panel);
        action(() -> com.google.android.material.bottomsheet.BottomSheetBehavior.from(
                activity.findViewById(R.id.queueSheet)).setState(com.google.android.material.bottomsheet.BottomSheetBehavior.STATE_EXPANDED));
        waitFor(() -> main(() -> list.findViewHolderForAdapterPosition(0) != null));
        action(() -> {
            android.view.ViewGroup row = (android.view.ViewGroup) list.findViewHolderForAdapterPosition(0).itemView;
            ImageView cover = (ImageView) row.getChildAt(0);
            assertTrue("Cover is inset from the highlighted card", cover.getLeft() >= row.getPaddingLeft() && row.getPaddingLeft() > 0);
            assertTrue("Artwork is clipped to rounded outline", cover.getClipToOutline());
        });
    }

    @Test public void recentQueriesStayBelowTheSearchFieldWithKeyboardVisible() throws Exception {
        SearchHistoryManager history = SearchHistoryManager.getInstance(context);
        for (int index = 0; index < 12; index++) history.addSearchQuery("Verificación reciente " + index);
        MainActivity activity = (MainActivity) launch(PreviewMainActivity.class);
        action(() -> activity.findViewById(R.id.navTabSearch).performClick());
        waitFor(() -> main(() -> activity.findViewById(R.id.tabSearch).getTranslationX() == 0f));
        AppCompatAutoCompleteTextView input = activity.findViewById(R.id.inputSearch);
        waitFor(() -> main(() -> input.getAdapter() != null && input.getAdapter().getCount() > 0));
        view("inputSearch").click();
        waitFor(() -> main(input::isPopupShowing));
        waitFor(() -> main(() -> {
            Rect visible = new Rect();
            input.getWindowVisibleDisplayFrame(visible);
            return visible.bottom < device.getDisplayHeight() * .85;
        }));
        Thread.sleep(400);
        // El popup es otra ventana: accesibilidad puede ocultar el árbol de la actividad.
        Rect field = main(() -> {
            View anchor = activity.findViewById(R.id.searchField);
            int[] location = new int[2];
            anchor.getLocationOnScreen(location);
            return new Rect(location[0], location[1], location[0] + anchor.getWidth(), location[1] + anchor.getHeight());
        });
        AtomicReference<String> popupGeometry = new AtomicReference<>("");
        try { waitFor(() -> {
            List<UiObject2> queries = device.findObjects(By.text(java.util.regex.Pattern.compile("Verificación reciente .*")));
            Rect available = main(() -> { Rect frame = new Rect(); input.getWindowVisibleDisplayFrame(frame); return frame; });
            popupGeometry.set("field=" + field + "; available=" + available + "; rows=" + queries.size()
                    + "; showing=" + main(input::isPopupShowing));
            if (queries.isEmpty()) return false;
            try {
                for (UiObject2 query : queries) {
                    Rect row = query.getVisibleBounds();
                    popupGeometry.set(popupGeometry.get() + "; row=" + row);
                    if (row.height() == 0 || row.top < field.bottom || row.bottom > available.bottom) return false;
                }
                return true;
            } catch (androidx.test.uiautomator.StaleObjectException changingKeyboardLayout) {
                return false; // El teclado puede recrear las filas mientras se consulta accesibilidad.
            }
        }); } catch (AssertionError failure) {
            device.takeScreenshot(new java.io.File(context.getExternalFilesDir(null), "recent-queries-missing.png"));
            device.dumpWindowHierarchy(new java.io.File(context.getExternalFilesDir(null), "recent-queries-missing.xml"));
            throw new AssertionError(popupGeometry.get(), failure);
        }
        assertTrue(main(input::getDropDownHeight) <= Math.round(216 * context.getResources().getDisplayMetrics().density));
        action(() -> { input.dismissDropDown(); input.clearFocus(); });
        device.pressBack();
    }

    @Test public void artistKeepsMiniPlayerAndPlaybackControlsAcrossScreens() throws Exception {
        // Desde Android 15 solo la app en primer plano recibe el foco de audio: se reproduce con la pantalla ya abierta.
        ArtistActivity activity = (ArtistActivity) launch(ArtistActivity.class);
        action(() -> player.playSong(samples.get(0), new ArrayList<>(samples.subList(0, 3))));
        waitFor(() -> main(() -> !player.isLoading()));
        view("miniPlayerLayout");
        assertEquals(samples.get(0).getTitle(), view("txtMiniTitle").getText());
        waitFor(() -> main(player::isPlaying));
        view("btnMiniPlayPause").click();
        waitFor(() -> main(() -> !player.isPlaying()));
        view("btnMiniNext").click();
        waitFor(() -> main(() -> samples.get(1).getPath().equals(player.getCurrentSong().getPath())));
        waitFor(() -> samples.get(1).getTitle().equals(view("txtMiniTitle").getText()));
        view("btnMiniQueue").click();
        assertNotNull(device.wait(Until.findObject(By.textContains(Tr.t("Cola · "))), 10000));
        device.pressBack();
        view("txtMiniTitle").click();
        view("seekBar");
        device.pressBack();
        view("miniPlayerLayout");
        assertFalse(activity.isFinishing());
    }

    @Test public void playlistPickerShowsCoversAndKeepsSelectionAndCreateSeparate() throws Exception {
        PlaylistManager manager = PlaylistManager.getInstance(context);
        String name = "Verificación portada sin reproducciones";
        manager.createPlaylist(name);
        manager.addSongToPlaylist(name, samples.get(2).getPath());
        MainActivity activity = (MainActivity) launch(PreviewMainActivity.class);
        AtomicReference<String> selected = new AtomicReference<>("unchanged");
        androidx.appcompat.app.AlertDialog dialog = main(() -> PlaylistPicker.show(activity, Tr.t("Agregar a playlist"), true, selected::set));
        int position = manager.getPlaylistNames().indexOf(name);
        action(() -> dialog.getListView().setSelection(position));
        waitFor(() -> main(() -> {
            View row = dialog.getListView().getChildAt(position - dialog.getListView().getFirstVisiblePosition());
            return row != null && ((android.view.ViewGroup) row.findViewById(R.id.playlistChoiceCover)).getChildCount() > 0
                    && ((android.view.ViewGroup) row.findViewById(R.id.playlistChoiceCover)).getChildAt(0) instanceof ImageView
                    && row.findViewById(R.id.playlistChoiceCover).getContentDescription() != null;
        }));
        action(() -> dialog.getListView().performItemClick(null, position, position));
        assertEquals(name, selected.get());
        assertFalse(main(dialog::isShowing));
        androidx.appcompat.app.AlertDialog create = main(() -> PlaylistPicker.show(activity, Tr.t("Agregar a playlist"), true, selected::set));
        int last = main(() -> create.getListView().getAdapter().getCount() - 1);
        action(() -> create.getListView().performItemClick(null, last, last));
        assertNull(selected.get());

        String source = "Verificación origen del movimiento";
        manager.createPlaylist(source);
        manager.addSongToPlaylist(source, samples.get(2).getPath());
        action(() -> cl.arichard.descargador.util.SongActions.moveToPlaylist(activity, source, samples.get(2), () -> {}));
        UiObject2 destination = device.wait(Until.findObject(By.text(name)), 10000);
        assertNotNull(destination);
        device.takeScreenshot(new java.io.File(activity.getFilesDir(), "playlist-move-picker.png"));
        destination.click();
        waitFor(() -> manager.getSongPaths(source).isEmpty());
        assertEquals(1, manager.getSongPaths(name).size());
    }

    @Test public void importerFiltersUpdateWhenChoosingAndReportCanReturnToPendingSongs() throws Exception {
        ImporterActivity activity = (ImporterActivity) launch(ImporterActivity.class);
        action(() -> ((EditText) activity.findViewById(R.id.inputList)).setText("Elegida de verificación\nRevisión de verificación\nSin resultado de verificación\nEsperando de verificación"));
        action(() -> invoke(activity, "buildRows", new Class<?>[]{}));
        Field rowsField = ImporterActivity.class.getDeclaredField("rows");
        rowsField.setAccessible(true);
        List<?> rows = (List<?>) rowsField.get(activity);
        String[] states = {"auto", "review", "none", "idle"};
        for (int index = 0; index < 4; index++) {
            Object row = rows.get(index);
            field(row, "state", states[index]);
            if (index < 2) field(row, "found", Collections.singletonList(new SearchResult("verification-" + index,
                    "Alternativa de verificación", "Artista de prueba", 100, "", "https://example.invalid/verification-" + index)));
            if (index == 0) field(row, "chosen", 0);
        }
        action(() -> invoke(activity, "showStep", new Class<?>[]{int.class, boolean.class}, 2, false));
        action(() -> activity.findViewById(R.id.matchFilters).findViewById(R.id.filterReview).performClick());
        assertEquals(1, main(() -> ((RecyclerView) activity.findViewById(R.id.recyclerMatches)).getAdapter().getItemCount()).intValue());
        view("txtCandidateTitle").click();
        waitFor(() -> main(() -> ((RecyclerView) activity.findViewById(R.id.recyclerMatches)).getAdapter().getItemCount() == 0));
        view("txtMatchesEmpty");
        action(() -> activity.findViewById(R.id.matchFilters).findViewById(R.id.filterReady).performClick());
        assertEquals(2, main(() -> ((RecyclerView) activity.findViewById(R.id.recyclerMatches)).getAdapter().getItemCount()).intValue());
        action(() -> invoke(activity, "showStep", new Class<?>[]{int.class, boolean.class}, 3, false));
        action(() -> activity.findViewById(R.id.reportFilters).findViewById(R.id.filterPending).performClick());
        assertFalse(view("txtReport").getText().contains("Elegida de verificación"));
        view("btnReportReview").click();
        waitFor(() -> main(() -> activity.findViewById(R.id.matchFilters).findViewById(R.id.filterPending).isSelected()));
        assertEquals(2, main(() -> ((RecyclerView) activity.findViewById(R.id.recyclerMatches)).getAdapter().getItemCount()).intValue());
    }

    private void field(Object target, String name, Object value) throws Exception {
        Field field = target.getClass().getDeclaredField(name);
        field.setAccessible(true);
        field.set(target, value);
    }

    private Object invoke(Object target, String name, Class<?>[] types, Object... arguments) {
        try {
            Method method = target.getClass().getDeclaredMethod(name, types);
            method.setAccessible(true);
            return method.invoke(target, arguments);
        } catch (Exception exception) { throw new AssertionError(exception); }
    }
}
