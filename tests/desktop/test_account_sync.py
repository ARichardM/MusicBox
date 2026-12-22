"""Account changes received while Windows is open, without Firebase or personal settings."""
import os
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication
import musicbox_desktop as module

APP = QApplication.instance() or QApplication([])

class AccountSyncTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.settings = QSettings(str(Path(self.directory.name) / "account.ini"), QSettings.IniFormat)
        with patch.object(module, "FirebaseDesktopClient", return_value=SimpleNamespace(refresh_token="", configured=False)):
            self.bridge = module.MusicBoxBridge(settings=self.settings, load_startup=False)
        self.bridge._schedule_cloud_save = Mock()
        self.bridge._user = {"uid": "isolated-test"}

    def tearDown(self):
        self.bridge._listening_timer.stop(); self.bridge._device_timer.stop()
        self.settings.sync(); self.directory.cleanup()

    def test_poll_receives_membership_dates_and_portable_history(self):
        bridge = self.bridge
        section = {"playlists": {"Mix": ["youtube:aaaaaaa0001", "youtube:bbbbbbb0002"], "Favoritos": []},
                   "onlineTracks": {"aaaaaaa0001": {"title": "A"}, "bbbbbbb0002": {"title": "B"}},
                   "entryAddedAt": {"Mix": {"youtube:aaaaaaa0001": 100, "youtube:bbbbbbb0002": 50}}}
        bridge._apply_polled_devices({"uid": "isolated-test", "generation": bridge._cloud_sync_generation,
                                      "state": {"playlists": section, "activity": {"queries": {"Banda": 200}}}}, False)
        self.assertEqual(bridge._playlists, section["playlists"])
        self.assertEqual(bridge._entry_added_at["Mix"], section["entryAddedAt"]["Mix"])
        self.assertEqual(bridge.recentQueries, ["Banda"])
        bridge._library_playlist = "Mix"; bridge.setLibrarySort("recent", True)
        self.assertEqual([row["id"] for row in bridge.library], ["aaaaaaa0001", "bbbbbbb0002"])

    def test_remote_preferences_apply_without_uploading_them_as_local_edits(self):
        bridge = self.bridge
        bridge._apply_preferences({"preferences": {"autoplay": False, "crossfadeSeconds": 7, "crossfadeBar": False,
                                  "lyricsShown": False, "zoomMp3": True, "librarySort": "recent:1"}})
        self.assertFalse(bridge.autoplay); self.assertEqual(bridge.crossfadeSeconds, 7)
        self.assertFalse(bridge.crossfadeBar); self.assertFalse(bridge.lyricsShown); self.assertTrue(bridge.zoomMp3)
        self.assertEqual(bridge.librarySort, "recent")
        self.assertEqual(bridge._pending_prefs(), {})
        bridge._schedule_cloud_save.assert_not_called()

    def test_identical_remote_sort_does_not_rebuild_the_visible_library(self):
        bridge=self.bridge
        bridge._library_sort,bridge._library_sort_ascending="recent",True
        with patch.object(bridge,"_apply_library_view") as render:
            bridge._apply_preferences({"preferences":{"librarySort":"recent:1"}})
        render.assert_not_called()

    def test_device_paths_are_not_exported_as_account_preferences(self):
        prefs = self.bridge._all_preferences()
        self.assertNotIn("windowsFolders", prefs)
        self.assertNotIn("androidFolders", prefs)

    def test_renaming_a_playlist_keeps_dates(self):
        bridge = self.bridge
        bridge._playlists = {"Mix": ["youtube:aaaaaaa0001"], "Favoritos": []}
        bridge._entry_added_at = {"Mix": {"youtube:aaaaaaa0001": 123}}
        bridge._save_playlists()
        self.assertTrue(bridge.updatePlaylistDetails("Mix", "Renamed", ""))
        self.assertEqual(bridge._entry_added_at["Renamed"], {"youtube:aaaaaaa0001": 123})

    def test_mp4_duration_update_does_not_clear_visible_lyrics(self):
        controller = self.bridge.lyrics
        track = {"id": "aaaaaaa0001", "title": "A", "artist": "B", "duration": 180}
        identity = controller._identity_of(track)
        controller._identity = identity
        controller._track = track
        controller._request_signature = (identity, "A", "B", None, 180)
        controller._lines = [{"timeMs": 0, "text": "Letra disponible"}]
        controller._open = True
        generation = controller._generation
        controller.load(dict(track, duration=181))
        self.assertTrue(controller.available); self.assertTrue(controller.open)
        self.assertEqual(controller._generation, generation)

    def test_poll_retries_when_local_playlists_are_dirty(self):
        bridge = self.bridge
        section = {"playlists": {"Mix": ["youtube:aaaaaaa0001"], "Favoritos": []},
                   "onlineTracks": {"aaaaaaa0001": {"title": "A"}}}
        bridge._sync_base_section = dict(section)
        bridge._cloud_dirty = True
        bridge._apply_polled_devices({"uid": "isolated-test", "generation": bridge._cloud_sync_generation,
                                      "state": {"playlists": section}}, False)
        bridge._schedule_cloud_save.assert_called_once()

    def test_cloud_reads_started_before_a_move_or_during_its_save_do_not_undo_it(self):
        bridge = self.bridge
        entry = "youtube:aaaaaaa0001"
        bridge._playlists.update(Origen=[entry], Destino=[])
        bridge._remember_online({"id": "aaaaaaa0001", "title": "Una canción"})
        bridge._save_playlists()
        old = deepcopy(bridge._cloud_state()["playlists"])
        bridge._sync_base_section = old
        first = bridge._cloud_read_ticket()
        self.assertTrue(bridge.moveTrackToPlaylist("Origen", "Destino", {"playlistKey": entry}))
        bridge._cloud_sync_generation += 1
        bridge._apply_polled_devices(dict(first, state={"playlists": old, "activity": {"queries": {"Remoto": 100}}}), False)
        self.assertEqual(bridge._playlists["Origen"], [])
        self.assertEqual(bridge.recentQueries, ["Remoto"])

        bridge._cloud_save_request = {"generation": bridge._cloud_sync_generation}
        overlap = bridge._cloud_read_ticket()
        bridge._cloud_save_request = None
        bridge._library_scan_generation = 4
        bridge._apply_library_scan({"generation": 4, "remote": {"playlists": old}, "files": [], "request": overlap})
        self.assertEqual(bridge._playlists["Origen"], [])
        self.assertEqual(bridge._playlists["Destino"], [entry])

    def test_a_newer_cloud_read_and_same_uid_relogin_invalidate_older_results(self):
        bridge = self.bridge
        before = bridge._cloud_read_ticket()
        after = bridge._cloud_read_ticket()
        newest = {"playlists": {"Newest": [], "Favoritos": []}}
        bridge._apply_polled_devices(dict(after, state={"playlists": newest}), False)
        bridge._apply_polled_devices(dict(before, state={"playlists": {"playlists": {"Obsolete": []}}}), False)
        self.assertEqual(bridge._playlists, newest["playlists"])

        old_session = bridge._cloud_read_ticket()
        bridge._cloud_session += 1
        bridge._apply_polled_devices(dict(old_session, state={}), True)
        self.assertTrue(bridge.authenticated)

    def test_queued_move_keeps_remote_additions_aliases_and_cart(self):
        bridge = self.bridge
        bridge._schedule_cloud_save = module.MusicBoxBridge._schedule_cloud_save.__get__(bridge)
        entry, alias = "youtube:aaaaaaa0001", "aaaaaaa0001"
        bridge._playlists.update(Origen=[entry], Destino=[])
        bridge._remember_online({"id": alias, "title": "Una canción"})
        bridge._save_playlists()
        bridge._sync_base_section = deepcopy(bridge._cloud_state()["playlists"])
        remote = {"playlists": deepcopy(bridge._sync_base_section), "cart": {"shared": ["saved"]}}
        remote["playlists"]["playlists"]["Origen"] = [alias, "youtube:bbbbbbb0002"]

        def update(transform):
            remote.update(transform(deepcopy(remote)))
            return deepcopy(remote)

        bridge._cloud.update_state = Mock(side_effect=update)
        workers = []
        with patch.object(module.threading, "Thread", side_effect=lambda **kwargs: workers.append(kwargs["target"]) or Mock()):
            bridge._schedule_cloud_save()
            self.assertTrue(bridge.moveTrackToPlaylist("Origen", "Destino", {"playlistKey": entry}))
            self.assertEqual(len(workers), 1)
            workers.pop(0)()
            self.assertEqual(len(workers), 1)
            workers.pop(0)()
        self.assertEqual(bridge._cloud.update_state.call_count, 2)
        self.assertEqual(bridge._playlists["Origen"], ["youtube:bbbbbbb0002"])
        self.assertEqual(remote["playlists"]["playlists"]["Origen"], ["youtube:bbbbbbb0002"])
        self.assertEqual(remote["playlists"]["playlists"]["Destino"], [entry])
        self.assertEqual(remote["cart"], {"shared": ["saved"]})

    def test_match_local_ids_extracts_bracket_youtube_id(self):
        import track_identity as identity
        rows = [{"path": r"C:\Music\180 - Beach Bunny - Prom Queen (Lyrics) [FOXIF36YPTM].mp3", "title": "Prom Queen"}]
        matched = identity.match_local_ids(rows, {})
        self.assertEqual(matched[rows[0]["path"]], "FOXIF36YPTM")

if __name__ == "__main__": unittest.main()
