package cl.arichard.descargador;

import android.app.Application;
import android.content.Context;
import cl.arichard.descargador.data.PlaylistManager;
import cl.arichard.descargador.data.PlaylistSync;
import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28, application = Application.class)
public class PlaylistSyncTest {
    private JSONObject section(String songs) throws Exception {
        return new JSONObject("{\"playlists\":{\"driving\":" + songs + "}}");
    }

    @Test public void staleEmptyCopyKeepsSongsAddedOnAnotherDevice() throws Exception {
        JSONObject remote = section("['a','b']");
        assertTrue(PlaylistSync.same(remote, PlaylistSync.merge(section("[]"), section("[]"), remote)));
    }

    @Test public void simultaneousAdditionsSurviveWithoutDuplicates() throws Exception {
        assertTrue(PlaylistSync.same(section("['a','b','c']"),
                PlaylistSync.merge(section("['a']"), section("['a','b']"), section("['a','c']"))));
    }

    @Test public void explicitClearDoesNotDeleteUnseenRemoteAdditions() throws Exception {
        assertTrue(PlaylistSync.same(section("['c']"),
                PlaylistSync.merge(section("['a','b']"), section("[]"), section("['a','b','c']"))));
    }

    @Test public void playbackStatsUploadDoesNotResurrectRemoteRemovals() throws Exception {
        JSONObject base = section("['a']");
        assertTrue(PlaylistSync.same(section("[]"), PlaylistSync.merge(base, base, section("[]"))));
        assertTrue(PlaylistSync.same(new JSONObject("{playlists:{}}"),
                PlaylistSync.merge(base, base, new JSONObject("{playlists:{}}"))));
    }

    @Test public void concurrentEditWinsOverAConflictingPlaylistDeletion() throws Exception {
        JSONObject remote = section("['a','b']");
        assertTrue(PlaylistSync.same(remote, PlaylistSync.merge(section("['a']"), new JSONObject("{playlists:{}}"), remote)));
    }

    @Test public void unchangedMetadataAdoptsRemoteEditsAndInputsRemainUntouched() throws Exception {
        JSONObject base = new JSONObject("{playlists:{driving:['a','b']},onlineTracks:{a:{title:'A'}}}");
        JSONObject local = new JSONObject("{playlists:{driving:['b','a']},onlineTracks:{a:{title:'A'}}}");
        JSONObject remote = new JSONObject("{playlists:{driving:['a','b']},onlineTracks:{a:{title:'New A'},c:{title:'C'}}}");
        JSONObject result = PlaylistSync.merge(base, local, remote);
        assertEquals("b", result.getJSONObject("playlists").getJSONArray("driving").getString(0));
        assertTrue(PlaylistSync.same(remote.getJSONObject("onlineTracks"), result.getJSONObject("onlineTracks")));
        result.getJSONObject("playlists").getJSONArray("driving").put("extra");
        assertEquals(2, local.getJSONObject("playlists").getJSONArray("driving").length());
    }

    @Test public void auditRecordsDeviceAndBoundsHistory() throws Exception {
        JSONObject root = new JSONObject();
        for (int i = 0; i < 40; i++) PlaylistSync.appendAudit(root, section("['a']"), section("[]"), "test-device", i);
        JSONArray rows = root.getJSONArray("playlistAudit");
        assertEquals(30, rows.length());
        assertEquals("test-device", rows.getJSONObject(0).getString("device"));
        JSONObject change = rows.getJSONObject(0).getJSONArray("changes").getJSONObject(0);
        assertEquals(1, change.getInt("before")); assertEquals(0, change.getInt("after"));
        PlaylistSync.appendAudit(root, section("[]"), section("[]"), "other", 41);
        assertEquals(30, root.getJSONArray("playlistAudit").length());
    }

    @Test public void replacingAPlaylistPreservesThePreviousLocalSnapshot() throws Exception {
        Context context = RuntimeEnvironment.getApplication();
        java.lang.reflect.Constructor<PlaylistManager> constructor = PlaylistManager.class.getDeclaredConstructor(Context.class);
        constructor.setAccessible(true);
        PlaylistManager manager = constructor.newInstance(context);
        manager.importJson(section("['a','b']"));
        manager.importJson(section("[]"));
        assertTrue(manager.getSongPaths("driving").isEmpty());
        JSONArray snapshots = new JSONArray(context.getSharedPreferences("playlist_backups", 0).getString("snapshots", "[]"));
        boolean found = false;
        for (int i = 0; i < snapshots.length(); i++) {
            JSONArray before = snapshots.getJSONObject(i).getJSONObject("state").optJSONObject("playlists").optJSONArray("driving");
            if (before != null && before.length() == 2) found = true;
        }
        assertTrue("The old membership is recoverable", found);
        context.getSharedPreferences("playlist_backups", 0).edit().putString("snapshots", "invalid history").commit();
        manager.importJson(section("['c']"));
        assertEquals("c", manager.getSongPaths("driving").get(0));
    }
    @Test public void conflictingOrdersConvergeFromBothDevices() throws Exception {
        JSONObject base=section("['a']"),phone=section("['a','c']"),pc=section("['a','b']");
        assertTrue(PlaylistSync.same(PlaylistSync.merge(base,phone,pc),PlaylistSync.merge(base,pc,phone)));
    }
    @Test public void accountActivityKeepsBothDevicesAndHonorsClearMarks() throws Exception {
        JSONObject phone=new JSONObject("{queries:{old:10,new:50},played:{a:{id:'a',at:30}}}");
        JSONObject pc=new JSONObject("{queries:{other:40},queriesClearedAt:20,played:{b:{id:'b',at:60}}}");
        JSONObject result=cl.arichard.descargador.data.AccountActivity.merge(phone,pc);
        assertFalse(result.getJSONObject("queries").has("old"));
        assertTrue(result.getJSONObject("played").has("a"));assertTrue(result.getJSONObject("played").has("b"));
        assertTrue(PlaylistSync.same(result,cl.arichard.descargador.data.AccountActivity.merge(pc,phone)));
    }
    @Test public void membershipDatesConvergeForTheSameConcurrentAddition() throws Exception {
        JSONObject base=section("[]"),phone=section("['a']"),pc=section("['a']");
        phone.put("entryAddedAt",new JSONObject("{driving:{a:100}}"));pc.put("entryAddedAt",new JSONObject("{driving:{a:200}}"));
        JSONObject merged=PlaylistSync.merge(base,phone,pc);
        assertEquals(200,merged.getJSONObject("entryAddedAt").getJSONObject("driving").getLong("a"));
        assertTrue(PlaylistSync.same(merged,PlaylistSync.merge(base,pc,phone)));
    }

    @Test public void moveSurvivesLegacyAliasesAndAnUnrelatedConcurrentAddition() throws Exception {
        JSONObject base = new JSONObject("{playlists:{source:['/music/fixture.mp3'],target:[]},"
                + "onlineTracks:{abcDEF12345:{title:'Fixture'}}}");
        JSONObject phone = new JSONObject("{playlists:{source:[],target:['youtube:abcDEF12345']}}");
        JSONObject desktop = new JSONObject("{playlists:{source:['abcDEF12345','C:/Music/other.mp3'],target:[]}}");
        java.util.Map<String, String> aliases = java.util.Collections.singletonMap("/music/fixture.mp3", "abcDEF12345");

        JSONObject merged = PlaylistSync.merge(base, phone, desktop, aliases);

        JSONObject lists = merged.getJSONObject("playlists");
        assertTrue(PlaylistSync.same(new JSONArray("['C:/Music/other.mp3']"), lists.getJSONArray("source")));
        assertTrue(PlaylistSync.same(new JSONArray("['youtube:abcDEF12345']"), lists.getJSONArray("target")));
        assertTrue(PlaylistSync.same(merged, PlaylistSync.merge(phone, phone, merged, aliases)));
    }

    @Test public void transactionResultCanBeRebasedWithEditsMadeAfterSending() throws Exception {
        JSONObject sent = new JSONObject("{playlists:{source:[],target:['youtube:abcDEF12345']}}");
        JSONObject current = new JSONObject("{playlists:{source:[],target:[],next:['youtube:abcDEF12345']}}");
        JSONObject confirmed = new JSONObject("{playlists:{source:['youtube:concurrent2'],target:['abcDEF12345']},"
                + "onlineTracks:{abcDEF12345:{title:'Fixture'}}}");

        JSONObject reconciled = PlaylistSync.merge(sent, current, confirmed).getJSONObject("playlists");

        assertEquals("youtube:concurrent2", reconciled.getJSONArray("source").getString(0));
        assertEquals(0, reconciled.getJSONArray("target").length());
        assertEquals("youtube:abcDEF12345", reconciled.getJSONArray("next").getString(0));
    }

}
