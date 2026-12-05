"""El cliente de YouTube Music entiende las respuestas reales (recortadas) y separa canciones de videos."""

import json
import unittest
from pathlib import Path

import ytmusic

FIXTURES = Path(__file__).parent / "fixtures"


def load(name):
    return json.loads((FIXTURES / f"ytmusic_{name}.json").read_text(encoding="utf-8"))


def fake_api(**responses):
    calls = []

    def api(endpoint, body):
        calls.append((endpoint, body))
        key = body.get("browseId") or ("continuation" if "continuation" in body else endpoint)
        return responses[key] if key in responses else responses[endpoint]

    api.calls = calls
    return api


class RelatedTest(unittest.TestCase):
    @staticmethod
    def panel(video_id, kind="ATV"):
        return {"playlistPanelVideoRenderer": {
            "videoId": video_id, "title": {"runs": [{"text": "Thunder"}]},
            "longBylineText": {"runs": [{"text": "Imagine Dragons"}]},
            "lengthText": {"simpleText": "3:00"},
            "musicVideoType": "MUSIC_VIDEO_TYPE_" + kind}}

    def test_video_radio_uses_audio_counterpart_without_duplicates_or_seed(self):
        calls = []
        def api(endpoint, body):
            calls.append((endpoint, body))
            if endpoint == "search":
                data = load("search_songs")
                # Reuse the actual search renderer shape, with our controlled identity.
                row = next(ytmusic.walk(data, "musicResponsiveListItemRenderer"))
                row["playlistItemData"]["videoId"] = "audio"
                row["flexColumns"][0]["musicResponsiveListItemFlexColumnRenderer"]["text"]["runs"] = [{"text": "Thunder"}]
                row["flexColumns"][1]["musicResponsiveListItemFlexColumnRenderer"]["text"]["runs"] = [{"text": "Imagine Dragons"}]
                return {"musicResponsiveListItemRenderer": row}
            if body["videoId"] == "audio":
                return {"contents": [self.panel("audio"), self.panel("video"), self.panel("related"),
                                     self.panel("related"), self.panel("clip", "OMV")]}
            return {"contents": [self.panel("video", "OMV")]}
        tracks = ytmusic.related("video", api=api)
        self.assertEqual([t["id"] for t in tracks], ["related"])
        self.assertEqual([c[0] for c in calls], ["next", "search", "next"])
        self.assertEqual(calls[-1][1]["videoId"], "audio")

    def test_a_long_video_title_finds_the_song_it_names(self):
        seed = {"id": "video", "title": "Cyberpunk: Edgerunners | “I Really Want to Stay At Your House” by Rosa Walton | Music Video",
                "artist": "Netflix"}
        song = {"id": "audio", "title": "I Really Want to Stay at Your House", "artist": "Rosa Walton y Hallie Coggins"}
        cover = {"id": "cover", "title": "I Really Want to Stay at Your House", "artist": "Samuel Kim y Lorien"}
        self.assertTrue(ytmusic._named_in(seed, song))
        self.assertFalse(ytmusic._named_in(seed, cover))
        self.assertEqual(ytmusic._artist_names("Taylor Swift feat. Ed Sheeran & Future"), ["taylor swift", "ed sheeran", "future"])

    def test_without_any_audio_track_the_radio_videos_keep_the_queue_going(self):
        api = fake_api(next={"contents": [self.panel("video", "UGC"), self.panel("clip1", "OMV"), self.panel("clip2", "UGC")]},
                       search={})
        self.assertEqual([t["id"] for t in ytmusic.related("video", api=api)], ["clip1", "clip2"])
        self.assertLessEqual(sum(1 for endpoint, _ in api.calls if endpoint == "search"), 2)

    def test_fallback_rejects_wrong_artist_or_remix(self):
        seed = {"title": "Imagine Dragons - Thunder", "artist": "Imagine Dragons"}
        self.assertTrue(ytmusic._same_recording(seed, {"title": "Thunder", "artist": "Imagine Dragons"}))
        self.assertFalse(ytmusic._same_recording(seed, {"title": "Thunder", "artist": "Other"}))
        self.assertFalse(ytmusic._same_recording(seed, {"title": "Thunder Remix", "artist": "Imagine Dragons"}))

    def test_empty_radio_does_not_search_without_seed_identity(self):
        api = fake_api(next={})
        self.assertEqual(ytmusic.related("missing", api=api), [])
        self.assertEqual(len(api.calls), 1)

    def test_zero_count_makes_no_requests(self):
        api = fake_api()
        self.assertEqual(ytmusic.related("seed", 0, api), [])
        self.assertEqual(api.calls, [])

    def test_radio_returns_only_songs_with_artist_and_album(self):
        api = fake_api(next=load("next"))
        tracks = ytmusic.related("NgEJ9gMxP90", api=api)
        self.assertEqual(api.calls[0][1]["playlistId"], "RDAMVMNgEJ9gMxP90")
        self.assertTrue(tracks)
        self.assertTrue(all(t["kind"] == "song" for t in tracks))
        self.assertNotIn("NgEJ9gMxP90", [t["id"] for t in tracks])
        first = tracks[0]
        self.assertTrue(first["artist"] and first["duration"] > 0)
        self.assertTrue(first["url"].endswith(first["id"]))

    def test_the_radio_response_is_all_audio_tracks(self):
        types = {ytmusic.kind_of(item) for item in ytmusic.walk(load("next"), "playlistPanelVideoRenderer")}
        self.assertEqual(types, {"song"})


class SearchTest(unittest.TestCase):
    def test_search_pages_follow_the_continuation_token_until_it_runs_out(self):
        def without_tokens(node):
            if isinstance(node, dict):
                return {k: without_tokens(v) for k, v in node.items() if k not in ("nextContinuationData", "continuations", "continuationCommand")}
            return [without_tokens(v) for v in node] if isinstance(node, list) else node

        first = load("search_songs")  # la respuesta real trae su token de continuación
        token = ytmusic._search_token(first)
        self.assertTrue(token, "El fixture real trae un token")
        last = without_tokens(load("search_songs"))  # la segunda página ya no trae más: es la última
        calls = []

        def api(endpoint, body):
            calls.append((endpoint, body))
            return last if body.get("continuation") == token else first

        page = ytmusic.search_page("queen", "songs", api=api)
        self.assertTrue(page["items"], "La primera página trae canciones")
        self.assertEqual(page["continuation"], token)
        self.assertEqual(calls[0][1]["params"], ytmusic.FILTER_SONGS)
        more = ytmusic.search_page("queen", "songs", page["continuation"], api=api)
        self.assertEqual(calls[1], ("search", {"continuation": token}), "La página siguiente pide solo el token")
        self.assertTrue(more["items"])
        self.assertEqual(more["continuation"], "", "Sin token no hay más páginas")

    def test_unfiltered_search_alternates_categories_before_resuming_songs(self):
        def without_tokens(node):
            if isinstance(node, dict):
                return {k: without_tokens(v) for k, v in node.items() if k not in ("nextContinuationData", "continuations", "continuationCommand")}
            return [without_tokens(v) for v in node] if isinstance(node, list) else node

        songs_page = load("search_songs")
        token = ytmusic._search_token(songs_page)
        everything = without_tokens(load("search_songs"))
        calls = []

        def api(endpoint, body):
            calls.append((endpoint, body))
            if body.get("continuation") == token:
                return without_tokens(songs_page)
            return {
                ytmusic.FILTER_SONGS: songs_page,
                ytmusic.FILTER_ARTISTS: load("search_artists"),
                None: everything,
            }.get(body.get("params"), {})

        first = ytmusic.search_page("queen", "all", api=api)
        self.assertTrue(first["items"])
        self.assertNotIn("params", calls[0][1], "La primera página es la búsqueda sin filtro")
        self.assertTrue(first["continuation"])
        second = ytmusic.search_page("queen", "all", first["continuation"], api=api)
        self.assertEqual(calls[1][1]["params"], ytmusic.FILTER_SONGS, "Después se pide la primera página de canciones")
        third = ytmusic.search_page("queen", "all", second["continuation"], api=api)
        self.assertEqual({item["kind"] for item in third["items"]}, {"artist"})
        fourth = ytmusic.search_page("queen", "all", third["continuation"], api=api)
        self.assertEqual(calls[-1], ("search", {"continuation": token}))
        self.assertEqual(fourth["continuation"], "")

    def test_search_page_filters_songs_from_videos_and_reads_the_command_token(self):
        def row(video_id, video_type):
            return {"musicResponsiveListItemRenderer": {
                "playlistItemData": {"videoId": video_id},
                "overlay": {"musicItemThumbnailOverlayRenderer": {"content": {"musicPlayButtonRenderer": {
                    "playNavigationEndpoint": {"watchEndpoint": {"videoId": video_id, "watchEndpointMusicSupportedConfigs": {
                        "watchEndpointMusicConfig": {"musicVideoType": "MUSIC_VIDEO_TYPE_" + video_type}}}}}}}},
                "flexColumns": [
                    {"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": "Título " + video_id}]}}},
                    {"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": "Artista"}, {"text": " • "}, {"text": "3:00"}]}}}]}}
        data = {"contents": [row("song0000001", "ATV"), row("clip0000001", "OMV")],
                "continuationItem": {"continuationEndpoint": {"continuationCommand": {"token": "CMD-TOKEN"}}}}
        songs = ytmusic.search_page("q", "songs", api=lambda endpoint, body: data)
        videos = ytmusic.search_page("q", "videos", api=lambda endpoint, body: data)
        self.assertEqual([t["id"] for t in songs["items"]], ["song0000001"])
        self.assertEqual([t["id"] for t in videos["items"]], ["clip0000001"])
        self.assertEqual(songs["continuation"], "CMD-TOKEN")

    def test_song_search_returns_audio_tracks_with_album_and_duration(self):
        tracks = ytmusic.search_songs("tren al sur", api=fake_api(search=load("search_songs")))
        self.assertTrue(tracks)
        top = tracks[0]
        self.assertEqual((top["title"], top["artist"], top["album"]), ("Tren Al Sur", "Los Prisioneros", "Corazones"))
        self.assertEqual(top["duration"], 337)
        self.assertEqual(top["kind"], "song")

    def test_artist_search_gives_a_photo_and_an_id(self):
        artists = ytmusic.search_artists("Los Prisioneros", api=fake_api(search=load("search_artists")))
        self.assertTrue(all(a["browse_id"].startswith("UC") and a["name"] for a in artists))
        self.assertTrue(artists[0]["photo"].startswith("https://"))
        best = ytmusic.best_artist("los prisioneros", artists)
        self.assertEqual(best["name"], "Los Prisioneros")

    def test_best_artist_falls_back_to_the_first_result(self):
        candidates = [{"name": "Otro", "browse_id": "UC1", "photo": ""}, {"name": "Otro dos", "browse_id": "UC2", "photo": ""}]
        self.assertEqual(ytmusic.best_artist("nadie", candidates)["browse_id"], "UC1")
        self.assertIsNone(ytmusic.best_artist("x", []))


class ArtistPageTest(unittest.TestCase):
    def setUp(self):
        self.page = ytmusic.artist_page("UCTDZPojhkqe4pfN9X-9ZnBw", api=fake_api(**{"UCTDZPojhkqe4pfN9X-9ZnBw": load("artist")}))

    def test_header(self):
        self.assertEqual(self.page["name"], "Los Prisioneros")
        self.assertTrue(self.page["photo"].startswith("https://"))
        self.assertTrue(self.page["subscribers"])

    def test_top_songs_and_the_playlist_with_all_of_them(self):
        self.assertEqual(self.page["top_songs"][0]["title"], "Tren Al Sur")
        self.assertTrue(all(t["kind"] == "song" and t["artist"] for t in self.page["top_songs"]))
        self.assertTrue(self.page["songs_playlist"].startswith("VL"))

    def test_albums_and_singles_are_separated(self):
        self.assertTrue(self.page["albums"] and self.page["singles"])
        self.assertTrue(all(a["browse_id"].startswith("MPRE") and a["kind"] == "album" for a in self.page["albums"]))
        self.assertTrue(all(a["kind"] == "single" for a in self.page["singles"]))
        self.assertRegex(self.page["albums"][0]["year"], r"^(19|20)\d{2}$")
        self.assertTrue(self.page["albums"][0]["thumbnail"].startswith("https://"))


class PlaylistAndAlbumTest(unittest.TestCase):
    def test_playlist_rows_become_tracks(self):
        tracks = ytmusic.playlist_tracks("VLX", api=fake_api(VLX=load("playlist")))
        self.assertEqual(tracks[0]["title"], "Tren Al Sur")
        self.assertEqual(tracks[0]["album"], "Corazones")
        self.assertEqual(tracks[0]["duration"], 337)

    def test_pagination_follows_continuations_without_repeating(self):
        row = lambda vid, title: {"musicResponsiveListItemRenderer": {
            "playlistItemData": {"videoId": vid},
            "flexColumns": [{"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": title}]}}}],
            "fixedColumns": [{"musicResponsiveListItemFixedColumnRenderer": {"text": {"runs": [{"text": "3:00"}]}}}]}}
        more = lambda token: {"continuationItemRenderer": {"continuationEndpoint": {"continuationCommand": {"token": token}}}}
        pages = {"VLP": {"contents": {"musicPlaylistShelfRenderer": {"contents": [row("a", "A"), row("b", "B"), more("t1")]}}},
                 "continuation": {"onResponseReceivedActions": [{"appendContinuationItemsAction": {"continuationItems": [row("b", "B"), row("c", "C")]}}]}}
        api = fake_api(**pages)
        tracks = ytmusic.playlist_tracks("VLP", api=api)
        self.assertEqual([t["id"] for t in tracks], ["a", "b", "c"])
        self.assertEqual([call[0] for call in api.calls], ["browse", "browse"])
        self.assertEqual(api.calls[1][1], {"continuation": "t1"})

    def test_limit_stops_pagination(self):
        row = lambda vid: {"musicResponsiveListItemRenderer": {"playlistItemData": {"videoId": vid},
            "flexColumns": [{"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": vid}]}}}]}}
        more = {"continuationItemRenderer": {"continuationEndpoint": {"continuationCommand": {"token": "t"}}}}
        api = fake_api(VLP={"contents": {"musicPlaylistShelfRenderer": {"contents": [row("a"), row("b"), more]}}})
        self.assertEqual(len(ytmusic.playlist_tracks("VLP", limit=2, api=api)), 2)
        self.assertEqual(len(api.calls), 1)

    def test_album_tracks_inherit_the_album_artist_and_cover(self):
        album = ytmusic.album_page("MPREb_x", api=fake_api(MPREb_x=load("album")))
        self.assertTrue(album["title"].startswith("La Voz de los"))
        self.assertEqual(album["year"], "2014")
        self.assertTrue(album["tracks"])
        track = album["tracks"][0]
        self.assertEqual(track["album"], album["title"])
        self.assertEqual(track["thumbnail"], album["thumbnail"])
        self.assertTrue(track["duration"] > 0 and track["artist"])


class ParsingHelpersTest(unittest.TestCase):
    def test_durations(self):
        self.assertEqual((ytmusic.seconds("3:45"), ytmusic.seconds("1:02:03"), ytmusic.seconds("abc"), ytmusic.seconds(None)), (225, 3723, 0, 0))

    def test_kinds_distinguish_songs_from_videos(self):
        node = lambda t: {"watchEndpoint": {"watchEndpointMusicSupportedConfigs": {"watchEndpointMusicConfig": {"musicVideoType": t}}}}
        self.assertEqual(ytmusic.kind_of(node("MUSIC_VIDEO_TYPE_ATV")), "song")
        self.assertEqual(ytmusic.kind_of(node("MUSIC_VIDEO_TYPE_OMV")), "video")
        self.assertEqual(ytmusic.kind_of(node("MUSIC_VIDEO_TYPE_UGC")), "video")
        self.assertEqual(ytmusic.kind_of({}), "")

    def test_artist_photos_are_requested_square(self):
        banner = "https://yt3.ggpht.com/abc=w1200-h500-l90-rj-dcX"
        self.assertEqual(ytmusic.resize_photo(banner, 544), "https://yt3.ggpht.com/abc=w544-h544-l90-rj-dcX")
        self.assertEqual(ytmusic.resize_photo("", 544), "")
        self.assertEqual(ytmusic.resize_photo("https://x/y", 544), "https://x/y")

    def test_a_row_without_id_or_title_is_ignored(self):
        self.assertIsNone(ytmusic.track_from_row({"flexColumns": []}))

    def test_song_and_video_searches_never_mix_gameplays_with_songs(self):
        def row(vid, vtype):
            return {"musicResponsiveListItemRenderer": {
                "playlistItemData": {"videoId": vid},
                "flexColumns": [{"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": vid}]}}}],
                "overlay": {"watchEndpoint": {"watchEndpointMusicSupportedConfigs": {
                    "watchEndpointMusicConfig": {"musicVideoType": vtype}}}}}}
        data = {"contents": [row("song", "MUSIC_VIDEO_TYPE_ATV"), row("clip", "MUSIC_VIDEO_TYPE_OMV"),
                             row("gameplay", "MUSIC_VIDEO_TYPE_UGC")]}
        api = fake_api(search=data)
        self.assertEqual([t["id"] for t in ytmusic.search_songs("vegetta777", api=api)], ["song"])
        self.assertEqual([t["id"] for t in ytmusic.search_videos("vegetta777", api=api)], ["clip", "gameplay"])
        self.assertEqual([body["params"] for _endpoint, body in api.calls], [ytmusic.FILTER_SONGS, ytmusic.FILTER_VIDEOS])

    def test_unfiltered_search_ignores_the_type_label_and_view_counts(self):
        def row(vid, vtype, detail):
            return {"musicResponsiveListItemRenderer": {"playlistItemData": {"videoId": vid},
                "flexColumns": [{"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": vid}]}}},
                                {"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [
                                    run for piece in detail.split(" • ") for run in ({"text": piece}, {"text": " • "})][:-1]}}}],
                "overlay": {"watchEndpoint": {"watchEndpointMusicSupportedConfigs": {"watchEndpointMusicConfig": {"musicVideoType": vtype}}}}}}
        data = {"contents": [row("song", "MUSIC_VIDEO_TYPE_ATV", "Canción • Christian Relikia"),
                             row("clip", "MUSIC_VIDEO_TYPE_UGC", "Vídeo • Zyronex • 59 visualizaciones")]}
        found = {t["id"]: t for t in ytmusic.search_all("vegetta", api=fake_api(search=data))}
        self.assertEqual(found["song"]["artist"], "Christian Relikia")
        self.assertEqual(found["clip"]["artist"], "Zyronex")
        self.assertEqual({t["kind"] for t in found.values()}, {"song", "video"})

    def test_related_ignores_videos_mixed_into_the_radio(self):
        def item(vid, vtype):
            return {"playlistPanelVideoRenderer": {"videoId": vid, "title": {"runs": [{"text": vid}]},
                    "longBylineText": {"runs": [{"text": "Artista"}]}, "navigationEndpoint": {"watchEndpoint": {
                        "watchEndpointMusicSupportedConfigs": {"watchEndpointMusicConfig": {"musicVideoType": vtype}}}}}}
        data = {"contents": [item("song1", "MUSIC_VIDEO_TYPE_ATV"), item("clip", "MUSIC_VIDEO_TYPE_UGC"), item("song2", "MUSIC_VIDEO_TYPE_ATV")]}
        tracks = ytmusic.related("seed", api=fake_api(next=data))
        self.assertEqual([t["id"] for t in tracks], ["song1", "song2"])


class LyricsTest(unittest.TestCase):
    def test_extracts_lyrics_browse_id_from_next_fixture_and_fetches_shelf(self):
        next_data = load("next")
        self.assertEqual(ytmusic.lyrics_browse_id(next_data), "MPLYt_AABpmJ0ptEp-1")
        shelf = {"contents": {"sectionListRenderer": {"contents": [{"musicDescriptionShelfRenderer": {
            "description": {"runs": [{"text": "Sube a nacer conmigo hermano\nDame la mano"}]},
            "footer": {"runs": [{"text": "Fuente: LyricFind"}]}}}]}}}
        api = fake_api(next=next_data, **{"MPLYt_AABpmJ0ptEp-1": shelf})
        result = ytmusic.lyrics("NgEJ9gMxP90", api=api)
        self.assertEqual(result, {"text": "Sube a nacer conmigo hermano\nDame la mano", "source": "Fuente: LyricFind"})
        self.assertEqual([call[0] for call in api.calls], ["next", "browse"])

    def test_videoclip_without_direct_lyrics_tab_resolves_audio_counterpart(self):
        def api(endpoint, body):
            if endpoint == "next" and body["videoId"] == "clip":
                return {"contents": [{"playlistPanelVideoRenderer": {
                    "videoId": "clip", "title": {"runs": [{"text": "Tren Al Sur (Video Oficial)"}]},
                    "longBylineText": {"runs": [{"text": "Los Prisioneros"}]},
                    "lengthText": {"simpleText": "5:37"}, "musicVideoType": "MUSIC_VIDEO_TYPE_OMV"}}],
                    "tabs": [{"tabRenderer": {"unselectable": True, "endpoint": {"browseEndpoint": {"browseId": "MPLYt_disabled"}}}}]}
            if endpoint == "search":
                return load("search_songs")
            if endpoint == "next" and body["videoId"] == "NgEJ9gMxP90":
                return load("next")
            if endpoint == "browse":
                return {"musicDescriptionShelfRenderer": {
                    "description": {"runs": [{"text": "Siete y media en la mañana"}]},
                    "footer": {"runs": [{"text": "LyricFind"}]}}}
            return {}

        result = ytmusic.lyrics("clip", api=api)
        self.assertEqual(result["text"], "Siete y media en la mañana")
        self.assertEqual(result["source"], "LyricFind")


class MixedSearchAndFiltersTest(unittest.TestCase):
    def test_search_all_includes_top_artist_albums_playlists_songs_and_videos(self):
        mixed = {
            "contents": [
                {"musicCardShelfRenderer": {
                    "title": {"runs": [{"text": "Bad Bunny"}]},
                    "subtitle": {"runs": [{"text": "Artista • 142 M usuarios mensuales"}]},
                    "onTap": {"browseEndpoint": {"browseId": "UCiY3z8HAGD6BlSNKVn2kSvQ",
                                                 "browseEndpointContextSupportedConfigs": {"browseEndpointContextMusicConfig": {"pageType": "MUSIC_PAGE_TYPE_ARTIST"}}}}}},
                {"musicResponsiveListItemRenderer": {
                    "navigationEndpoint": {"browseEndpoint": {"browseId": "MPREb_NMmY1n1NJFS",
                                                              "browseEndpointContextSupportedConfigs": {"browseEndpointContextMusicConfig": {"pageType": "MUSIC_PAGE_TYPE_ALBUM"}}}},
                    "flexColumns": [
                        {"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": "Un Verano Sin Ti"}]}}},
                        {"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": "Álbum"}, {"text": " • "}, {"text": "Bad Bunny"}, {"text": " • "}, {"text": "2022"}]}}}]}},
                {"musicResponsiveListItemRenderer": {
                    "navigationEndpoint": {"browseEndpoint": {"browseId": "VLPL1234567890",
                                                              "browseEndpointContextSupportedConfigs": {"browseEndpointContextMusicConfig": {"pageType": "MUSIC_PAGE_TYPE_PLAYLIST"}}}},
                    "flexColumns": [
                        {"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": "Bad bunny exitos"}]}}},
                        {"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": "Lista de reproducción"}, {"text": " • "}, {"text": "CubaMex"}]}}}]}},
            ]
        }
        page = ytmusic.search_page("Bad Bunny", "all", api=lambda ep, body: mixed)
        self.assertEqual([it["kind"] for it in page["items"]], ["artist", "album", "playlist"])
        self.assertEqual(page["items"][0]["browse_id"], "UCiY3z8HAGD6BlSNKVn2kSvQ")
        self.assertEqual(page["items"][1]["browse_id"], "MPREb_NMmY1n1NJFS")
        self.assertEqual(page["items"][2]["browse_id"], "VLPL1234567890")
        self.assertTrue(page["continuation"])

        albums = ytmusic.search_page("Bad Bunny", "albums", api=lambda ep, body: mixed)
        self.assertEqual([it["browse_id"] for it in albums["items"]], ["MPREb_NMmY1n1NJFS"])
        playlists = ytmusic.search_page("Bad Bunny", "playlists", api=lambda ep, body: mixed)
        self.assertEqual([it["browse_id"] for it in playlists["items"]], ["VLPL1234567890"])


if __name__ == "__main__":
    unittest.main()
