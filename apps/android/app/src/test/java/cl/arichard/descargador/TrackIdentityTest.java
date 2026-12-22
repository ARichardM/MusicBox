package cl.arichard.descargador;

import android.app.Application;

import cl.arichard.descargador.data.PlaylistManager;
import cl.arichard.descargador.model.SearchResult;
import cl.arichard.descargador.model.Song;
import org.junit.Rule;
import org.junit.Test;
import org.junit.rules.TemporaryFolder;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.util.Arrays;
import java.util.List;

import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28, application = Application.class, qualifiers = "es")
public class TrackIdentityTest {
    @Rule public TemporaryFolder files = new TemporaryFolder();

    private static Song local(String title) {
        return new Song(1, title, "Artista", "Album", 1000, "/music/" + title.replace(' ', '_') + ".mp3", "/music", 0);
    }

    private PlaylistManager fresh() {
        PlaylistManager manager = PlaylistManager.getInstance(RuntimeEnvironment.getApplication());
        manager.resetForAccount();
        return manager;
    }

    @Test public void filenameIdAndYoutubeEntryBecomeOneSongPlayedFromTheFile() throws Exception {
        PlaylistManager manager = fresh();
        String id = "recording01";
        manager.addOnlineTrack("Favoritos", new SearchResult(id, "No sabía", "Luis Jara", 200, "t", "u"));
        Song file = new Song(1, "No sabía", "Luis Jara", "", 200000,
                files.newFile("No sabía [recording01].mp3").getPath(), "", 0);
        manager.addSongToPlaylist("Favoritos", file.getPath());

        manager.linkLocalSongs(Arrays.asList(file));

        assertEquals(Arrays.asList("youtube:" + id), manager.getSongPaths("Favoritos"));
        List<Song> shown = manager.resolveSongs("Favoritos", Arrays.asList(file));
        assertEquals(1, shown.size());
        assertEquals(file.getPath(), shown.get(0).getPath());
        assertEquals(java.util.Collections.singleton(id), manager.downloadedVideoIds());
        assertTrue(manager.hasLocalCopy(id));
        assertTrue(new java.io.File(file.getPath()).delete());
        assertFalse(manager.hasLocalCopy(id));
        assertTrue(manager.downloadedVideoIds().isEmpty());
        assertTrue(manager.isFavoriteSong(file));
    }

    @Test public void hearthOffRemovesEveryCopyAndTogglingAgainAddsOne() {
        PlaylistManager manager = fresh();
        manager.addOnlineTrack("Favoritos", new SearchResult("xyz", "Supermode - Tell Me Why (OFFICIAL VIDEO)", "Ultra", 170, "t", "u"));
        Song file = local("Supermode - Tell Me Why OFFICIAL VIDEO");
        manager.linkLocalFile(file.getPath(), "xyz");
        assertTrue(manager.isFavoriteSong(file));
        assertFalse(manager.toggleFavoriteSong(file));
        assertTrue(manager.getSongPaths("Favoritos").isEmpty());
        assertTrue(manager.toggleFavoriteSong(file));
        assertEquals(Arrays.asList("youtube:xyz"), manager.getSongPaths("Favoritos"));
    }

    @Test public void songsWithoutKnownIdKeepTheirPath() {
        PlaylistManager manager = fresh();
        Song file = local("Cancion propia");
        manager.linkLocalSongs(Arrays.asList(file));
        assertEquals(file.getPath(), manager.canonicalKey(file));
        assertTrue(manager.toggleFavoriteSong(file));
        assertEquals(Arrays.asList(file.getPath()), manager.getSongPaths("Favoritos"));
    }

    @Test public void titlesAndStaleLegacyAliasesDoNotLinkDifferentRecordings() throws Exception {
        Song otherArtist = new Song(1, "Fiesta", "Artista 2", "", 180000,
                files.newFile("Fiesta.mp3").getPath(), "", 0);
        Song otherVersion = new Song(2, "Fiesta (en vivo)", "Artista 1", "", 180000,
                files.newFile("Fiesta en vivo.mp3").getPath(), "", 0);
        Song noPreviousLink = new Song(3, "Fiesta", "Artista 1", "", 180000,
                files.newFile("Copia de Fiesta.mp3").getPath(), "", 0);
        String id = "fiesta00001";
        RuntimeEnvironment.getApplication().getSharedPreferences("local_video_ids", 0).edit()
                .putString(otherArtist.getPath(), id).putString(otherVersion.getPath(), id).commit();
        PlaylistManager manager = fresh();
        manager.addOnlineTrack("Favoritos", new SearchResult(id, "Fiesta", "Artista 1", 180, "", ""));

        manager.linkLocalSongs(Arrays.asList(otherArtist, otherVersion, noPreviousLink));

        for (Song song : Arrays.asList(otherArtist, otherVersion, noPreviousLink)) {
            assertNull(manager.videoIdFor(song.getPath()));
            assertFalse(manager.isFavoriteSong(song));
        }
        assertTrue(manager.downloadedVideoIds().isEmpty());
    }

    @Test public void legacyLinkNeedsUniqueMatchingMetadata() throws Exception {
        Song file = new Song(1, "Fiesta", "Artista 1", "", 180400,
                files.newFile("Fiesta.mp3").getPath(), "", 0);
        String id = "fiesta00001";
        RuntimeEnvironment.getApplication().getSharedPreferences("local_video_ids", 0).edit()
                .putString(file.getPath(), id).commit();
        PlaylistManager manager = fresh();
        manager.addOnlineTrack("Favoritos", new SearchResult(id, "Fiesta", "Artista 1 - Topic", 180, "", ""));
        manager.addOnlineTrack("Alternativas", new SearchResult("fiesta00002", "Fiesta", "Artista 1", 180, "", ""));
        manager.linkLocalSongs(Arrays.asList(file));
        assertFalse(manager.hasLocalCopy(id));
        manager.removeSongEverywhere("youtube:fiesta00002");

        manager.linkLocalSongs(Arrays.asList(file));

        assertTrue(manager.hasLocalCopy(id));
    }
}
