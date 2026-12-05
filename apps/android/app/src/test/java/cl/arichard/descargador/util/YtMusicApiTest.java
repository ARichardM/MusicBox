package cl.arichard.descargador.util;

import android.app.Application;

import cl.arichard.descargador.model.SearchResult;
import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.io.InputStream;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Scanner;

import static org.junit.Assert.*;

/** El cliente de YouTube Music entiende respuestas reales (recortadas) y separa canciones de videos. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28, application = Application.class, qualifiers = "es")
public class YtMusicApiTest {
    private final Map<String, JSONObject> responses = new HashMap<>();
    private final List<String> calls = new ArrayList<>();

    private static JSONObject fixture(String name) throws Exception {
        try (InputStream in = YtMusicApiTest.class.getClassLoader().getResourceAsStream("ytmusic/" + name + ".json");
             Scanner scanner = new Scanner(in, "UTF-8").useDelimiter("\\A")) {
            return new JSONObject(scanner.next());
        }
    }

    @Before public void setUp() {
        YtMusicApi.transport = (endpoint, body) -> {
            String key = body.has("browseId") ? body.optString("browseId") : body.has("continuation") ? "continuation" : endpoint;
            calls.add(endpoint + ":" + key);
            JSONObject response = responses.containsKey(key) ? responses.get(key) : responses.get(endpoint);
            if (response == null) throw new java.io.IOException("sin respuesta para " + key);
            return response;
        };
    }

    private static JSONObject row(String id, String title) throws Exception {
        return new JSONObject().put("musicResponsiveListItemRenderer", new JSONObject()
                .put("playlistItemData", new JSONObject().put("videoId", id))
                .put("flexColumns", new JSONArray().put(new JSONObject().put("musicResponsiveListItemFlexColumnRenderer",
                        new JSONObject().put("text", new JSONObject().put("runs", new JSONArray().put(new JSONObject().put("text", title))))))));
    }

    private static JSONObject more(String token) throws Exception {
        return new JSONObject().put("continuationItemRenderer", new JSONObject().put("continuationEndpoint",
                new JSONObject().put("continuationCommand", new JSONObject().put("token", token))));
    }

    private static JSONObject panelVideo(String id, String type) throws Exception {
        return new JSONObject().put("videoId", id)
                .put("title", new JSONObject().put("runs", new JSONArray().put(new JSONObject().put("text", "Canción"))))
                .put("navigationEndpoint", new JSONObject().put("watchEndpoint", new JSONObject()
                        .put("watchEndpointMusicSupportedConfigs", new JSONObject().put("watchEndpointMusicConfig",
                                new JSONObject().put("musicVideoType", type)))));
    }

    private static JSONObject panel(JSONObject seed) throws Exception {
        return new JSONObject().put("contents", new JSONObject().put("playlistPanelRenderer", new JSONObject()
                .put("contents", new JSONArray().put(new JSONObject().put("playlistPanelVideoRenderer", seed)))));
    }

    @Test public void songTrackFindsItsMusicVideoThroughTheCounterpart() throws Exception {
        JSONObject seed = panelVideo("AUDIO1", "MUSIC_VIDEO_TYPE_ATV").put("counterpart", new JSONArray().put(new JSONObject()
                .put("counterpartRenderer", new JSONObject().put("playlistPanelVideoRenderer", panelVideo("CLIP1", "MUSIC_VIDEO_TYPE_OMV")))));
        responses.put("next", panel(seed));
        assertEquals("CLIP1", YtMusicApi.videoCounterpart("AUDIO1"));
    }

    @Test public void aMusicVideoNeedsNoCounterpart() throws Exception {
        responses.put("next", panel(panelVideo("CLIP1", "MUSIC_VIDEO_TYPE_OMV")));
        assertNull(YtMusicApi.videoCounterpart("CLIP1"));
        assertEquals("CLIP1", YtMusicApi.playableVideoSource("CLIP1"));
    }

    @Test public void aSongWithoutACounterpartHasNoPlayableVideo() throws Exception {
        responses.put("next", panel(panelVideo("AUDIO1", "MUSIC_VIDEO_TYPE_ATV")));
        responses.put("search", new JSONObject());
        assertNull(YtMusicApi.playableVideoSource("AUDIO1"));
    }

    @Test public void radioReturnsOnlySongsWithArtistAndAlbum() throws Exception {
        responses.put("next", fixture("next"));
        List<SearchResult> songs = YtMusicApi.related("NgEJ9gMxP90", 25);
        assertFalse(songs.isEmpty());
        for (SearchResult song : songs) {
            assertNotEquals("NgEJ9gMxP90", song.getId());
            assertFalse(song.getChannel().isEmpty());
            assertTrue(song.getDurationSeconds() > 0);
        }
        assertTrue(calls.get(0).startsWith("next:"));
    }

    @Test public void radioDropsVideosMixedIntoTheList() throws Exception {
        JSONObject data = new JSONObject().put("contents", new JSONArray()
                .put(panel("song1", "MUSIC_VIDEO_TYPE_ATV")).put(panel("clip", "MUSIC_VIDEO_TYPE_UGC")).put(panel("song2", "MUSIC_VIDEO_TYPE_ATV")));
        responses.put("next", data);
        List<SearchResult> songs = YtMusicApi.related("seed", 25);
        assertEquals(2, songs.size());
        assertEquals("song1", songs.get(0).getId());
        assertEquals("song2", songs.get(1).getId());
    }

    private static JSONObject panel(String id, String type) throws Exception {
        return new JSONObject().put("playlistPanelVideoRenderer", new JSONObject().put("videoId", id)
                .put("title", new JSONObject().put("runs", new JSONArray().put(new JSONObject().put("text", id))))
                .put("longBylineText", new JSONObject().put("runs", new JSONArray().put(new JSONObject().put("text", "Artista"))))
                .put("lengthText", new JSONObject().put("runs", new JSONArray().put(new JSONObject().put("text", "3:00"))))
                .put("navigationEndpoint", new JSONObject().put("watchEndpoint", new JSONObject().put("watchEndpointMusicSupportedConfigs",
                        new JSONObject().put("watchEndpointMusicConfig", new JSONObject().put("musicVideoType", type))))));
    }

    private JSONObject audioSearch(String title, String artist) throws Exception {
        JSONObject song = row("audio-seed", title).getJSONObject("musicResponsiveListItemRenderer");
        song.getJSONArray("flexColumns").put(new JSONObject().put("musicResponsiveListItemFlexColumnRenderer",
                new JSONObject().put("text", new JSONObject().put("runs", new JSONArray().put(new JSONObject().put("text", artist))))));
        return new JSONObject().put("contents", new JSONArray().put(new JSONObject().put("musicResponsiveListItemRenderer", song)));
    }

    @Test public void videoOnlyRadioResolvesTheSameSongsAudioRadio() throws Exception {
        List<String> requests = new ArrayList<>();
        YtMusicApi.transport = (endpoint, body) -> {
            requests.add(endpoint + ":" + body.optString("videoId"));
            if (endpoint.equals("search")) return audioSearch("Thunder", "Artista");
            if (body.optString("videoId").equals("audio-seed")) return new JSONObject().put("contents", new JSONArray()
                    .put(panel("audio-seed", "MUSIC_VIDEO_TYPE_ATV"))
                    .put(panel("Thunder", "MUSIC_VIDEO_TYPE_ATV"))
                    .put(panel("related", "MUSIC_VIDEO_TYPE_ATV"))
                    .put(panel("related", "MUSIC_VIDEO_TYPE_ATV"))
                    .put(panel("clip", "MUSIC_VIDEO_TYPE_OMV")));
            return new JSONObject().put("contents", new JSONArray().put(panel("Thunder", "MUSIC_VIDEO_TYPE_OMV")));
        };
        List<SearchResult> songs = YtMusicApi.related("Thunder", 25);
        assertEquals(1, songs.size());
        assertEquals("related", songs.get(0).getId());
        assertEquals(java.util.Arrays.asList("next:Thunder", "search:", "next:audio-seed"), requests);
    }

    @Test public void videoFallbackDoesNotUseAnUnrelatedCover() throws Exception {
        responses.put("next", new JSONObject().put("contents", new JSONArray().put(panel("Thunder", "MUSIC_VIDEO_TYPE_OMV"))));
        responses.put("search", audioSearch("Thunder", "Otro artista"));
        assertTrue(YtMusicApi.related("Thunder", 25).isEmpty());
        assertEquals("Una radio y como máximo dos búsquedas acotadas", 3, calls.size());
    }

    @Test public void emptyRadioWithoutSeedMetadataDoesNotSearchRandomMusic() throws Exception {
        responses.put("next", new JSONObject());
        assertTrue(YtMusicApi.related("missing", 25).isEmpty());
        assertEquals(1, calls.size());
    }

    @Test public void zeroLimitMakesNoRequests() throws Exception {
        assertTrue(YtMusicApi.related("seed", 0).isEmpty());
        assertTrue(calls.isEmpty());
    }

    @Test public void artistSearchGivesAPhotoAndAnId() throws Exception {
        responses.put("search", fixture("search_artists"));
        List<YtMusicApi.Artist> artists = YtMusicApi.searchArtists("Los Prisioneros");
        assertFalse(artists.isEmpty());
        assertTrue(artists.get(0).browseId.startsWith("UC"));
        assertTrue(artists.get(0).photo.startsWith("https://"));
        assertEquals("Los Prisioneros", YtMusicApi.findArtist("los prisioneros").name);
    }

    @Test public void artistPageHasPhotoTopSongsAlbumsAndSingles() throws Exception {
        responses.put("UCTDZPojhkqe4pfN9X-9ZnBw", fixture("artist"));
        YtMusicApi.ArtistPage page = YtMusicApi.artistPage("UCTDZPojhkqe4pfN9X-9ZnBw");
        assertEquals("Los Prisioneros", page.name);
        assertTrue(page.photo.startsWith("https://"));
        assertFalse(page.subscribers.isEmpty());
        assertEquals("Tren Al Sur", page.topSongs.get(0).getTitle());
        assertTrue(page.songsPlaylist.startsWith("VL"));
        assertFalse(page.albums.isEmpty());
        assertFalse(page.singles.isEmpty());
        assertTrue(page.albums.get(0).browseId.startsWith("MPRE"));
        assertTrue(page.albums.get(0).year.matches("(19|20)\\d{2}"));
        for (YtMusicApi.Album single : page.singles) assertEquals("single", single.kind);
        for (YtMusicApi.Album album : page.albums) assertEquals("album", album.kind);
    }

    @Test public void playlistFollowsContinuationsWithoutRepeating() throws Exception {
        responses.put("VLP", new JSONObject().put("contents", new JSONObject().put("musicPlaylistShelfRenderer",
                new JSONObject().put("contents", new JSONArray().put(row("a", "A")).put(row("b", "B")).put(more("t1"))))));
        responses.put("continuation", new JSONObject().put("onResponseReceivedActions", new JSONArray().put(new JSONObject()
                .put("appendContinuationItemsAction", new JSONObject().put("continuationItems", new JSONArray().put(row("b", "B")).put(row("c", "C")))))));
        List<SearchResult> songs = YtMusicApi.playlist("VLP", "Artista");
        assertEquals(3, songs.size());
        assertEquals("c", songs.get(2).getId());
        assertEquals(2, calls.size());
    }

    @Test public void playlistFixtureRowsBecomeSongs() throws Exception {
        responses.put("VLX", fixture("playlist"));
        List<SearchResult> songs = YtMusicApi.playlist("VLX", "Los Prisioneros");
        assertEquals("Tren Al Sur", songs.get(0).getTitle());
        assertEquals(337, songs.get(0).getDurationSeconds());
    }

    @Test public void albumPageHasTitleYearCoverAndTracks() throws Exception {
        responses.put("MPREb_x", fixture("album"));
        YtMusicApi.AlbumPage album = YtMusicApi.albumPage("MPREb_x");
        assertTrue(album.title.startsWith("La Voz de los"));
        assertEquals("2014", album.year);
        assertEquals("Los Prisioneros", album.artist);
        assertTrue(album.thumbnail.startsWith("https://"));
        assertFalse(album.tracks.isEmpty());
        assertTrue(album.tracks.get(0).getDurationSeconds() > 0);
        assertFalse(album.tracks.get(0).getChannel().isEmpty());
    }

    @Test public void photosAreRequestedSquare() {
        assertEquals("https://yt3.ggpht.com/abc=w544-h544-l90-rj", YtMusicApi.square("https://yt3.ggpht.com/abc=w1200-h500-l90-rj", 544));
        assertEquals("", YtMusicApi.square(null, 544));
    }

    @Test public void aLongVideoTitleFindsTheSongItNamesButNotACover() {
        String video = "Cyberpunk: Edgerunners | “I Really Want to Stay At Your House” by Rosa Walton | Music Video";
        SearchResult song = new SearchResult("audio", "I Really Want to Stay at Your House", "Rosa Walton y Hallie Coggins", 240, "", "");
        SearchResult cover = new SearchResult("cover", "I Really Want to Stay at Your House", "Samuel Kim y Lorien", 240, "", "");
        assertTrue(YtMusicApi.namedIn(video, "Netflix", song));
        assertFalse(YtMusicApi.namedIn(video, "Netflix", cover));
        assertEquals(java.util.Arrays.asList("taylor swift", "ed sheeran", "future"),
                YtMusicApi.artistNames("Taylor Swift feat. Ed Sheeran & Future"));
    }

    @Test public void lyricsExtractsBrowseIdFromNextFixtureAndFetchesShelf() throws Exception {
        JSONObject nextData = fixture("next");
        String browseId = YtMusicApi.lyricsBrowseId(nextData);
        assertEquals("MPLYt_AABpmJ0ptEp-1", browseId);
        responses.put("next", nextData);
        responses.put(browseId, new JSONObject().put("contents", new JSONObject()
                .put("sectionListRenderer", new JSONObject().put("contents", new JSONArray()
                        .put(new JSONObject().put("musicDescriptionShelfRenderer", new JSONObject()
                                .put("description", new JSONObject().put("runs", new JSONArray()
                                        .put(new JSONObject().put("text", "Siete y media en la mañana\nMi asiento toca la ventana"))))
                                .put("footer", new JSONObject().put("runs", new JSONArray()
                                        .put(new JSONObject().put("text", "Fuente: LyricFind"))))))))));
        YtMusicApi.Lyrics res = YtMusicApi.lyrics("NgEJ9gMxP90");
        assertNotNull(res);
        assertEquals("Siete y media en la mañana\nMi asiento toca la ventana", res.text);
        assertEquals("Fuente: LyricFind", res.source);
    }

    @Test public void searchAllReturnsMixedEntitiesAndPaginatesIntoSongs() throws Exception {
        JSONObject mixed = new JSONObject().put("contents", new JSONArray()
                .put(new JSONObject().put("musicCardShelfRenderer", new JSONObject()
                        .put("title", new JSONObject().put("runs", new JSONArray().put(new JSONObject().put("text", "Bad Bunny"))))
                        .put("subtitle", new JSONObject().put("runs", new JSONArray().put(new JSONObject().put("text", "Artista"))))
                        .put("onTap", new JSONObject().put("browseEndpoint", new JSONObject()
                                .put("browseId", "UCiY3z8HAGD6BlSNKVn2kSvQ")
                                .put("browseEndpointContextSupportedConfigs", new JSONObject()
                                        .put("browseEndpointContextMusicConfig", new JSONObject().put("pageType", "MUSIC_PAGE_TYPE_ARTIST")))))))
                .put(new JSONObject().put("musicResponsiveListItemRenderer", new JSONObject()
                        .put("navigationEndpoint", new JSONObject().put("browseEndpoint", new JSONObject()
                                .put("browseId", "MPREb_NMmY1n1NJFS")
                                .put("browseEndpointContextSupportedConfigs", new JSONObject()
                                        .put("browseEndpointContextMusicConfig", new JSONObject().put("pageType", "MUSIC_PAGE_TYPE_ALBUM")))))
                        .put("flexColumns", new JSONArray()
                                .put(new JSONObject().put("musicResponsiveListItemFlexColumnRenderer", new JSONObject()
                                        .put("text", new JSONObject().put("runs", new JSONArray().put(new JSONObject().put("text", "Un Verano Sin Ti"))))))
                                .put(new JSONObject().put("musicResponsiveListItemFlexColumnRenderer", new JSONObject()
                                        .put("text", new JSONObject().put("runs", new JSONArray().put(new JSONObject().put("text", "Álbum • Bad Bunny • 2022")))))))))
                .put(new JSONObject().put("musicResponsiveListItemRenderer", new JSONObject()
                        .put("navigationEndpoint", new JSONObject().put("browseEndpoint", new JSONObject()
                                .put("browseId", "VLPL1234567890")
                                .put("browseEndpointContextSupportedConfigs", new JSONObject()
                                        .put("browseEndpointContextMusicConfig", new JSONObject().put("pageType", "MUSIC_PAGE_TYPE_PLAYLIST")))))
                        .put("flexColumns", new JSONArray()
                                .put(new JSONObject().put("musicResponsiveListItemFlexColumnRenderer", new JSONObject()
                                        .put("text", new JSONObject().put("runs", new JSONArray().put(new JSONObject().put("text", "Exitos Bad Bunny"))))))
                                .put(new JSONObject().put("musicResponsiveListItemFlexColumnRenderer", new JSONObject()
                                        .put("text", new JSONObject().put("runs", new JSONArray().put(new JSONObject().put("text", "Lista de reproducción • CubaMex")))))))))
                .put(row("song0000001", "Ojitos Lindos")));

        JSONObject songsPage = new JSONObject()
                .put("contents", new JSONArray().put(row("song0000002", "Tití Me Preguntó")))
                .put("continuation", new JSONObject().put("nextContinuationData", new JSONObject().put("continuation", "TOK_2")));

        YtMusicApi.transport = (endpoint, body) -> {
            if (body.has("continuation")) {
                assertEquals("TOK_2", body.getString("continuation"));
                return new JSONObject();
            }
            String params = body.optString("params");
            if (params.startsWith("EgWKAQII")) return songsPage;
            if (params.startsWith("EgWKAQIY") || params.startsWith("EgeKAQQo")) return mixed;
            if (!params.isEmpty()) return new JSONObject();
            return mixed;
        };

        YtMusicApi.SearchPage p1 = YtMusicApi.searchPage("bad bunny", "all", "", 20);
        assertEquals(4, p1.songs.size());
        assertEquals("artist", p1.songs.get(0).getKind());
        assertEquals("UCiY3z8HAGD6BlSNKVn2kSvQ", p1.songs.get(0).getBrowseId());
        assertEquals("album", p1.songs.get(1).getKind());
        assertEquals("MPREb_NMmY1n1NJFS", p1.songs.get(1).getBrowseId());
        assertEquals("playlist", p1.songs.get(2).getKind());
        assertEquals("VLPL1234567890", p1.songs.get(2).getBrowseId());
        assertEquals("song", p1.songs.get(3).getKind());
        assertFalse(p1.continuation.isEmpty());

        YtMusicApi.SearchPage p2 = YtMusicApi.searchPage("bad bunny", "all", p1.continuation, 20);
        assertEquals(1, p2.songs.size());
        assertEquals("song0000002", p2.songs.get(0).getId());
        YtMusicApi.SearchPage p3 = YtMusicApi.searchPage("bad bunny", "all", p2.continuation, 20);
        assertEquals("album", p3.songs.get(0).getKind());
        YtMusicApi.SearchPage p4 = YtMusicApi.searchPage("bad bunny", "all", p3.continuation, 20);
        assertEquals("playlist", p4.songs.get(0).getKind());
        YtMusicApi.SearchPage p5 = YtMusicApi.searchPage("bad bunny", "all", p4.continuation, 20);
        assertTrue(p5.continuation.isEmpty());
    }
}
