package cl.arichard.descargador.util;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.graphics.drawable.Drawable;
import android.view.MenuItem;
import android.view.View;
import android.widget.Toast;
import androidx.appcompat.widget.PopupMenu;
import androidx.core.content.ContextCompat;

import java.util.ArrayList;
import java.util.List;

import cl.arichard.descargador.NowPlayingActivity;
import cl.arichard.descargador.R;
import cl.arichard.descargador.data.DeviceConnectManager;
import cl.arichard.descargador.data.PlaylistManager;
import cl.arichard.descargador.model.SearchResult;
import cl.arichard.descargador.model.Song;
import cl.arichard.descargador.player.PlayerManager;

/** Acciones comunes de una canción de YouTube: reproducir una lista como cola y el menú "+". */
public final class OnlineTrackMenu {
    private OnlineTrackMenu() {}

    public static Song songOf(SearchResult result) {
        return new Song(0, result.getTitle(), result.getChannel(), "YouTube", result.getDurationSeconds() * 1000L,
                "youtube:" + result.getId(), "YouTube", 0);
    }

    /** Reproduce {@code list} desde {@code index}; lo que sigue queda en la cola del reproductor. */
    public static void playList(Activity activity, String sourceName, List<SearchResult> list, int index) {
        if (list == null || index < 0 || index >= list.size()) return;
        List<Song> queue = new ArrayList<>();
        for (SearchResult item : list) queue.add(songOf(item));
        DeviceConnectManager connect = DeviceConnectManager.getInstance(activity);
        if (connect.isControllingRemote()) {
            connect.playSong(queue.get(index), queue, "artist", sourceName == null ? "" : sourceName);
        } else {
            PlayerManager player = PlayerManager.getInstance();
            player.setPlaybackSource("artist", sourceName == null ? "" : sourceName);
            player.playSong(queue.get(index), queue);
        }
        SearchResult chosen = list.get(index);
        activity.startActivity(new Intent(activity, NowPlayingActivity.class)
                .putExtra(NowPlayingActivity.EXTRA_VIDEO_ID, chosen.getId()).putExtra(NowPlayingActivity.EXTRA_URL, chosen.getUrl())
                .putExtra(NowPlayingActivity.EXTRA_TITLE, chosen.getTitle()).putExtra(NowPlayingActivity.EXTRA_CHANNEL, chosen.getChannel())
                .putExtra(NowPlayingActivity.EXTRA_THUMBNAIL, chosen.getThumbnailUrl()));
    }

    /** Añade una opción al {@link PopupMenu} con el mismo estilo e ícono que el menú de Mi música. */
    public static MenuItem addAction(Context context, PopupMenu menu, String title, int iconRes) {
        menu.setForceShowIcon(true);
        MenuItem item = menu.getMenu().add(title);
        Drawable drawable = ContextCompat.getDrawable(context, iconRes);
        if (drawable != null) {
            drawable = drawable.mutate();
            drawable.setTint(AccentColors.getColor(context, R.color.text_secondary));
            item.setIcon(drawable);
        }
        return item;
    }

    /** Menú "+": agregar a una playlist, reproducir a continuación o agregar a la cola. */
    public static void show(Activity activity, SearchResult result, View anchor) {
        PopupMenu menu = new PopupMenu(activity, anchor);
        Song song = songOf(result);
        addAction(activity, menu, Tr.t("Reproducir a continuación"), R.drawable.ic_skip_next).setOnMenuItemClickListener(item -> {
            DeviceConnectManager.getInstance(activity).enqueueSong(song, true);
            Toast.makeText(activity, Tr.t("Agregada a continuación"), Toast.LENGTH_SHORT).show();
            return true;
        });
        addAction(activity, menu, Tr.t("Agregar a la cola"), R.drawable.ic_queue).setOnMenuItemClickListener(item -> {
            DeviceConnectManager.getInstance(activity).enqueueSong(song, false);
            Toast.makeText(activity, Tr.t("Agregada a la cola"), Toast.LENGTH_SHORT).show();
            return true;
        });
        addAction(activity, menu, Tr.t("Agregar a playlist"), R.drawable.ic_playlist).setOnMenuItemClickListener(item -> {
            addToPlaylist(activity, result);
            return true;
        });
        addAction(activity, menu, Tr.t("Canciones similares"), R.drawable.ic_music_note).setOnMenuItemClickListener(item -> {
            RelatedSongsSheet.show(activity, song);
            return true;
        });
        addAction(activity, menu, Tr.t("Ver alternativas"), R.drawable.ic_sparkle).setOnMenuItemClickListener(item -> {
            SongAlternativesSheet.show(activity, song);
            return true;
        });
        addAction(activity, menu, Tr.t("Información de la canción"), R.drawable.ic_info).setOnMenuItemClickListener(item -> {
            SongInfo.show(activity, song);
            return true;
        });
        menu.show();
    }

    public static void addToPlaylist(Activity activity, SearchResult result) {
        PlaylistManager manager = PlaylistManager.getInstance(activity);
        PlaylistPicker.show(activity, Tr.t("Agregar a playlist"), false, name -> {
            boolean added = manager.addOnlineTrack(name, result);
            Toast.makeText(activity, (added ? Tr.t("Agregada a ") : Tr.t("Ya estaba en ")) + Tr.name(name), Toast.LENGTH_SHORT).show();
        });
    }
}
