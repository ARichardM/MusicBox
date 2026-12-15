package cl.arichard.descargador.util;

import android.app.Activity;
import android.graphics.Outline;
import android.graphics.Typeface;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewOutlineProvider;
import android.view.animation.DecelerateInterpolator;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;
import androidx.annotation.NonNull;
import androidx.appcompat.widget.PopupMenu;
import androidx.recyclerview.widget.LinearLayoutManager;
import androidx.recyclerview.widget.RecyclerView;
import cl.arichard.descargador.R;
import cl.arichard.descargador.VideoSearchSheet;
import cl.arichard.descargador.data.DeviceConnectManager;
import cl.arichard.descargador.data.PlaylistManager;
import cl.arichard.descargador.data.RecommendationEngine;
import cl.arichard.descargador.model.SearchResult;
import cl.arichard.descargador.model.Song;
import cl.arichard.descargador.player.PlayerManager;
import com.google.android.material.bottomsheet.BottomSheetBehavior;
import com.google.android.material.bottomsheet.BottomSheetDialog;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;

/**
 * «Canciones similares»: la radio de YouTube Music a partir de una canción.
 * Cada resultado se puede escuchar directamente dentro del sheet sin tocar la cola
 * (igual que «Ver alternativas»), o reproducirse en el reproductor, sumarse a la cola
 * o guardarse en una playlist.
 */
public final class RelatedSongsSheet {
    private static final String PROGRESS = "progress";

    private final Activity activity;
    private final Song song;
    private final PlayerManager player = PlayerManager.getInstance();
    private final List<SearchResult> results = new ArrayList<>();
    private BottomSheetDialog dialog;
    private RecyclerView list;
    private ProgressBar loading;
    private TextView status;
    private PlayerManager.Preview preview;
    private boolean switchedMain;
    private String activeId = "";
    private int activeState = PlayerManager.PREVIEW_ENDED, activePosition, activeDuration;
    private int generation;
    private final Adapter adapter = new Adapter();

    public static void show(Activity activity, Song song) {
        if (activity == null || activity.isFinishing() || song == null) return;
        new RelatedSongsSheet(activity, song).open();
    }

    private RelatedSongsSheet(Activity activity, Song song) {
        this.activity = activity;
        this.song = song;
    }

    private int dp(float value) { return Math.round(value * activity.getResources().getDisplayMetrics().density); }
    private int color(int id) { return AccentColors.getColor(activity, id); }

    private void open() {
        preview = player.newPreview(this::onPreview);
        dialog = new BottomSheetDialog(activity);
        LinearLayout root = new LinearLayout(activity);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(12), dp(8), dp(12), dp(8));
        root.setBackgroundColor(color(R.color.bg_primary));

        View handle = new View(activity);
        handle.setBackgroundResource(R.drawable.bg_sheet_handle);
        LinearLayout.LayoutParams handleParams = new LinearLayout.LayoutParams(dp(40), dp(4));
        handleParams.gravity = Gravity.CENTER_HORIZONTAL;
        handleParams.bottomMargin = dp(8);
        root.addView(handle, handleParams);

        root.addView(originalRow());

        FrameLayout body = new FrameLayout(activity);
        list = new RecyclerView(activity);
        list.setLayoutManager(new LinearLayoutManager(activity));
        list.setAdapter(adapter);
        list.setAlpha(0f);
        if (list.getItemAnimator() != null) list.getItemAnimator().setChangeDuration(0);
        body.addView(list, new FrameLayout.LayoutParams(-1, -1));
        loading = new ProgressBar(activity);
        body.addView(loading, new FrameLayout.LayoutParams(dp(32), dp(32), Gravity.CENTER));
        status = new TextView(activity);
        status.setTextSize(14f);
        status.setGravity(Gravity.CENTER);
        status.setPadding(dp(24), 0, dp(24), 0);
        status.setTextColor(color(R.color.text_secondary));
        status.setVisibility(View.GONE);
        status.setOnClickListener(v -> load());
        body.addView(status, new FrameLayout.LayoutParams(-1, -1, Gravity.CENTER));
        root.addView(body, new LinearLayout.LayoutParams(-1, 0, 1));

        dialog.setContentView(root);
        root.getLayoutParams().height = Math.round(activity.getResources().getDisplayMetrics().heightPixels * .76f);
        BottomSheetBehavior<?> behavior = dialog.getBehavior();
        behavior.setState(BottomSheetBehavior.STATE_EXPANDED);
        behavior.setSkipCollapsed(true);
        dialog.setOnDismissListener(d -> {
            generation++;
            if (preview != null) preview.release(!switchedMain);
        });
        dialog.show();
        load();
    }

    /** Cabecera fija con la canción base, igual que «Ver alternativas». */
    private View originalRow() {
        LinearLayout column = new LinearLayout(activity);
        column.setOrientation(LinearLayout.VERTICAL);

        TextView heading = new TextView(activity);
        heading.setText(Tr.t("Canciones similares"));
        heading.setTextSize(18f);
        heading.setTypeface(null, Typeface.BOLD);
        heading.setTextColor(color(R.color.text_primary));
        heading.setPadding(dp(4), 0, dp(4), dp(6));
        column.addView(heading);

        LinearLayout row = new LinearLayout(activity);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(dp(8), dp(6), dp(10), dp(6));
        row.setBackgroundResource(R.drawable.bg_card);
        ImageView cover = rounded(dp(36), dp(6));
        CoverArtLoader.getInstance().loadSongCover(song.getCoverPath(), cover);
        row.addView(cover, new LinearLayout.LayoutParams(dp(36), dp(36)));
        LinearLayout texts = new LinearLayout(activity);
        texts.setOrientation(LinearLayout.VERTICAL);
        texts.setPadding(dp(10), 0, dp(8), 0);
        TextView title = line(song.getTitle() == null ? "" : song.getTitle(), 13f, R.color.text_primary, true);
        TextView artist = line(song.getArtist() == null ? "" : song.getArtist(), 11f, R.color.text_secondary, false);
        texts.addView(title);
        texts.addView(artist);
        row.addView(texts, new LinearLayout.LayoutParams(0, -2, 1));
        TextView badge = new TextView(activity);
        badge.setText(Tr.t("Actual"));
        badge.setTextSize(11f);
        badge.setTextColor(color(R.color.accent));
        row.addView(badge);
        column.addView(row, new LinearLayout.LayoutParams(-1, -2));

        View gap = new View(activity);
        column.addView(gap, new LinearLayout.LayoutParams(-1, dp(6)));
        return column;
    }

    private String resolveInitialVideoId() {
        String id = song.getVideoId();
        if (id != null && !id.isEmpty()) return id;
        if (song.getPath() != null && !song.getPath().isEmpty()) {
            String mapped = PlaylistManager.getInstance(activity).videoIdFor(song.getPath());
            if (mapped != null && !mapped.isEmpty()) return mapped;
        }
        return "";
    }

    private void load() {
        final int mine = ++generation;
        final String initialId = resolveInitialVideoId();
        final String fallbackQuery = SongAlternativesSheet.queryFor(song);
        status.setVisibility(View.GONE);
        loading.setVisibility(View.VISIBLE);
        new Thread(() -> {
            String videoId = initialId;
            boolean failed = false;
            if (videoId.isEmpty() && !fallbackQuery.isEmpty()) {
                try {
                    List<SearchResult> seedHits = YtMusicApi.searchPage(fallbackQuery, "songs", null, 3).songs;
                    if (!seedHits.isEmpty() && seedHits.get(0).getId() != null) videoId = seedHits.get(0).getId();
                } catch (Exception ignored) { failed = true; }
                if (videoId.isEmpty()) {
                    try {
                        List<SearchResult> ytHits = YoutubeApi.search(fallbackQuery, 3);
                        if (!ytHits.isEmpty() && ytHits.get(0).getId() != null) {
                            videoId = ytHits.get(0).getId();
                            failed = false;
                        }
                    } catch (Exception ignored) {}
                }
            }
            List<SearchResult> found = new ArrayList<>();
            if (!videoId.isEmpty()) {
                try { found.addAll(YtMusicApi.related(videoId, RecommendationEngine.PER_SEED)); failed = false; }
                catch (Exception ignored) { failed = true; }
                if (found.isEmpty()) {
                    try { found.addAll(YoutubeApi.related(videoId, RecommendationEngine.PER_SEED)); failed = false; }
                    catch (Exception ignored) {}
                }
            }
            List<SearchResult> usable = new ArrayList<>();
            Set<String> seen = new HashSet<>();
            if (!videoId.isEmpty()) seen.add(videoId);
            for (SearchResult item : VideoSearchSheet.usable(found)) {
                if (seen.add(item.getId())) usable.add(item);
            }
            final List<SearchResult> shown = usable;
            final boolean error = failed && shown.isEmpty();
            activity.runOnUiThread(() -> {
                if (mine != generation || activity.isFinishing() || activity.isDestroyed()) return;
                render(shown, error);
            });
        }).start();
    }

    private void render(List<SearchResult> found, boolean error) {
        loading.setVisibility(View.GONE);
        results.clear();
        results.addAll(found);
        adapter.notifyDataSetChanged();
        list.setVisibility(found.isEmpty() ? View.GONE : View.VISIBLE);
        if (found.isEmpty()) {
            status.setText(Tr.t(error ? "No se pudieron cargar las canciones similares. Toca para reintentar."
                    : "No encontramos canciones similares a esta."));
            status.setAlpha(0f);
            status.setVisibility(View.VISIBLE);
            status.animate().alpha(1f).setDuration(220).start();
            return;
        }
        list.setTranslationY(dp(12));
        list.animate().alpha(1f).translationY(0f).setDuration(280).setInterpolator(new DecelerateInterpolator()).start();
    }

    private void onPreview(String videoId, int state, int position, int duration) {
        if (activity.isFinishing() || activity.isDestroyed()) return;
        String previous = activeId;
        int previousState = activeState;
        boolean sameRow = videoId.equals(previous);
        if (state == PlayerManager.PREVIEW_ENDED || state == PlayerManager.PREVIEW_ERROR) {
            if (videoId.equals(activeId)) { activeId = ""; activeState = state; activePosition = 0; activeDuration = 0; }
        } else {
            activeId = videoId; activeState = state; activePosition = position; activeDuration = duration;
        }
        int index = indexOf(videoId);
        boolean onlyProgress = sameRow && state == PlayerManager.PREVIEW_PLAYING && previousState == PlayerManager.PREVIEW_PLAYING;
        if (index >= 0) adapter.notifyItemChanged(index, onlyProgress ? PROGRESS : null);
        if (!previous.isEmpty() && !sameRow && indexOf(previous) >= 0) adapter.notifyItemChanged(indexOf(previous));
        if (state == PlayerManager.PREVIEW_ERROR) {
            Toast.makeText(activity, Tr.t("No se pudo reproducir esta canción"), Toast.LENGTH_SHORT).show();
        }
    }

    private int indexOf(String id) {
        for (int i = 0; i < results.size(); i++) if (results.get(i).getId().equals(id)) return i;
        return -1;
    }

    private void playInMainPlayer(int position) {
        if (position < 0 || position >= results.size()) return;
        switchedMain = true;
        if (preview != null) preview.release(false);
        DeviceConnectManager connect = DeviceConnectManager.getInstance(activity);
        if (connect.isControllingRemote()) {
            List<Song> queue = new ArrayList<>();
            for (SearchResult r : results) queue.add(OnlineTrackMenu.songOf(r));
            connect.playSong(queue.get(position), queue, "search", Tr.t("Canciones similares"));
            dialog.dismiss();
        } else {
            dialog.dismiss();
            OnlineTrackMenu.playList(activity, Tr.t("Canciones similares"), results, position);
        }
    }

    private void showRowMenu(SearchResult item, int position, View anchor) {
        PopupMenu menu = new PopupMenu(activity, anchor);
        Song itemSong = OnlineTrackMenu.songOf(item);
        OnlineTrackMenu.addAction(activity, menu, Tr.t("Reproducir"), R.drawable.ic_play_arrow).setOnMenuItemClickListener(m -> {
            playInMainPlayer(position);
            return true;
        });
        OnlineTrackMenu.addAction(activity, menu, Tr.t("Reproducir a continuación"), R.drawable.ic_skip_next).setOnMenuItemClickListener(m -> {
            DeviceConnectManager.getInstance(activity).enqueueSong(itemSong, true);
            Toast.makeText(activity, Tr.t("Agregada a continuación"), Toast.LENGTH_SHORT).show();
            return true;
        });
        OnlineTrackMenu.addAction(activity, menu, Tr.t("Agregar a la cola"), R.drawable.ic_queue).setOnMenuItemClickListener(m -> {
            DeviceConnectManager.getInstance(activity).enqueueSong(itemSong, false);
            Toast.makeText(activity, Tr.t("Agregada a la cola"), Toast.LENGTH_SHORT).show();
            return true;
        });
        OnlineTrackMenu.addAction(activity, menu, Tr.t("Agregar a playlist"), R.drawable.ic_playlist).setOnMenuItemClickListener(m -> {
            OnlineTrackMenu.addToPlaylist(activity, item);
            return true;
        });
        OnlineTrackMenu.addAction(activity, menu, Tr.t("Descargar"), R.drawable.ic_download).setOnMenuItemClickListener(m -> {
            SongActions.download(activity, itemSong, () -> {});
            return true;
        });
        OnlineTrackMenu.addAction(activity, menu, Tr.t("Información de la canción"), R.drawable.ic_info).setOnMenuItemClickListener(m -> {
            SongInfo.show(activity, itemSong);
            return true;
        });
        menu.show();
    }

    private TextView line(String value, float size, int colorRes, boolean bold) {
        TextView view = new TextView(activity);
        view.setText(value);
        view.setTextSize(size);
        view.setSingleLine(true);
        view.setEllipsize(android.text.TextUtils.TruncateAt.END);
        view.setTextColor(color(colorRes));
        if (bold) view.setTypeface(null, Typeface.BOLD);
        return view;
    }

    private ImageView rounded(int size, int radius) {
        ImageView image = new ImageView(activity);
        image.setScaleType(ImageView.ScaleType.CENTER_CROP);
        image.setBackgroundResource(R.drawable.bg_cover_fallback);
        image.setOutlineProvider(new ViewOutlineProvider() {
            @Override public void getOutline(View view, Outline outline) { outline.setRoundRect(0, 0, view.getWidth(), view.getHeight(), radius); }
        });
        image.setClipToOutline(true);
        return image;
    }

    private String meta(SearchResult item) {
        long seconds = item.getDurationSeconds();
        String clock = seconds > 0 ? String.format(Locale.ROOT, "%d:%02d", seconds / 60, seconds % 60) : "";
        return (item.getChannel() == null ? "" : item.getChannel()) + (clock.isEmpty() ? "" : " · " + clock);
    }

    private final class Adapter extends RecyclerView.Adapter<Adapter.Holder> {
        @NonNull @Override public Holder onCreateViewHolder(@NonNull ViewGroup parent, int viewType) {
            FrameLayout frame = new FrameLayout(activity);
            frame.setLayoutParams(new RecyclerView.LayoutParams(-1, dp(58)));

            LinearLayout row = new LinearLayout(activity);
            row.setGravity(Gravity.CENTER_VERTICAL);
            row.setPadding(dp(6), dp(5), dp(4), dp(5));

            ImageView cover = rounded(dp(44), dp(8));
            row.addView(cover, new LinearLayout.LayoutParams(dp(44), dp(44)));

            LinearLayout texts = new LinearLayout(activity);
            texts.setOrientation(LinearLayout.VERTICAL);
            texts.setPadding(dp(10), 0, dp(6), 0);
            TextView title = line("", 14f, R.color.text_primary, false);
            TextView meta = line("", 11f, R.color.text_secondary, false);
            texts.addView(title);
            texts.addView(meta);
            row.addView(texts, new LinearLayout.LayoutParams(0, -2, 1));

            FrameLayout play = new FrameLayout(activity);
            play.setBackgroundResource(R.drawable.bg_play_circle);
            ImageView icon = new ImageView(activity);
            icon.setColorFilter(0xFF111111);
            play.addView(icon, new FrameLayout.LayoutParams(dp(18), dp(18), Gravity.CENTER));
            ProgressBar spinner = new ProgressBar(activity);
            spinner.setVisibility(View.GONE);
            play.addView(spinner, new FrameLayout.LayoutParams(dp(20), dp(20), Gravity.CENTER));
            LinearLayout.LayoutParams playParams = new LinearLayout.LayoutParams(dp(34), dp(34));
            playParams.rightMargin = dp(4);
            row.addView(play, playParams);

            ImageView favBtn = new ImageView(activity);
            favBtn.setImageResource(R.drawable.ic_favorite);
            favBtn.setColorFilter(color(R.color.text_secondary));
            favBtn.setPadding(dp(6), dp(6), dp(6), dp(6));
            favBtn.setContentDescription(Tr.t("Favorito"));
            LinearLayout.LayoutParams favParams = new LinearLayout.LayoutParams(dp(34), dp(34));
            favParams.rightMargin = dp(2);
            row.addView(favBtn, favParams);

            ImageView moreBtn = new ImageView(activity);
            moreBtn.setImageResource(R.drawable.ic_more_vert);
            moreBtn.setColorFilter(color(R.color.text_secondary));
            moreBtn.setPadding(dp(6), dp(6), dp(6), dp(6));
            moreBtn.setContentDescription(Tr.t("Más opciones"));
            row.addView(moreBtn, new LinearLayout.LayoutParams(dp(34), dp(34)));

            frame.addView(row, new FrameLayout.LayoutParams(-1, -1));

            View bar = new View(activity);
            bar.setBackgroundColor(color(R.color.accent));
            bar.setPivotX(0f);
            bar.setScaleX(0f);
            frame.addView(bar, new FrameLayout.LayoutParams(-1, dp(2), Gravity.BOTTOM));

            return new Holder(frame, cover, title, meta, play, icon, spinner, favBtn, moreBtn, bar);
        }

        @Override public void onBindViewHolder(@NonNull Holder h, int position) { bind(h, position, true); }

        @Override public void onBindViewHolder(@NonNull Holder h, int position, @NonNull List<Object> payloads) {
            if (payloads.contains(PROGRESS)) { bar(h, results.get(position)); return; }
            bind(h, position, payloads.isEmpty());
        }

        private void bar(Holder h, SearchResult item) {
            boolean active = item.getId().equals(activeId);
            float fraction = active && activeDuration > 0 ? Math.min(1f, activePosition / (float) activeDuration) : 0f;
            h.bar.animate().cancel();
            h.bar.setScaleX(fraction);
        }

        private void paintFav(ImageView favBtn, boolean fav) {
            favBtn.setImageResource(fav ? R.drawable.ic_favorite_filled : R.drawable.ic_favorite);
            favBtn.setColorFilter(color(fav ? R.color.accent : R.color.text_secondary));
        }

        private void bind(Holder h, int position, boolean full) {
            SearchResult item = results.get(position);
            boolean active = item.getId().equals(activeId);
            if (full) {
                h.title.setText(item.getTitle() == null ? "" : item.getTitle());
                h.meta.setText(meta(item));
                CoverArtLoader.getInstance().loadSongCover(item.getThumbnailUrl(), h.cover);
            }
            Song itemSong = OnlineTrackMenu.songOf(item);
            PlaylistManager plm = PlaylistManager.getInstance(activity);
            paintFav(h.favBtn, plm.isFavoriteSong(itemSong));

            h.itemView.setBackgroundResource(active ? R.drawable.bg_song_playing : 0);
            boolean busy = active && activeState == PlayerManager.PREVIEW_LOADING;
            h.spinner.setVisibility(busy ? View.VISIBLE : View.GONE);
            h.icon.setVisibility(busy ? View.GONE : View.VISIBLE);
            h.icon.setImageResource(active && activeState == PlayerManager.PREVIEW_PLAYING ? R.drawable.ic_pause : R.drawable.ic_play_arrow);
            h.play.setContentDescription(Tr.t(active && activeState == PlayerManager.PREVIEW_PLAYING ? "Pausar" : "Escuchar"));
            bar(h, item);

            View.OnClickListener toggle = v -> { if (preview != null) preview.toggle(item.getId()); };
            h.itemView.setOnClickListener(toggle);
            h.play.setOnClickListener(toggle);
            h.favBtn.setOnClickListener(v -> {
                boolean nowFav = plm.toggleFavoriteSong(itemSong);
                paintFav(h.favBtn, nowFav);
                Toast.makeText(activity, Tr.t(nowFav ? "Agregada a favoritas" : "Quitada de favoritas"), Toast.LENGTH_SHORT).show();
            });
            h.moreBtn.setOnClickListener(v -> showRowMenu(item, position, v));
            SafeTap.installRowTap(h.itemView);
        }

        @Override public int getItemCount() { return results.size(); }

        final class Holder extends RecyclerView.ViewHolder {
            final ImageView cover, icon, favBtn, moreBtn;
            final TextView title, meta;
            final View play, bar;
            final ProgressBar spinner;
            Holder(View itemView, ImageView cover, TextView title, TextView meta,
                   View play, ImageView icon, ProgressBar spinner, ImageView favBtn, ImageView moreBtn, View bar) {
                super(itemView);
                this.cover = cover; this.title = title; this.meta = meta;
                this.play = play; this.icon = icon; this.spinner = spinner;
                this.favBtn = favBtn; this.moreBtn = moreBtn; this.bar = bar;
            }
        }
    }
}
