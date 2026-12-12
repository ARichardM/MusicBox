package cl.arichard.descargador.util;

import android.app.Activity;
import android.graphics.Outline;
import android.graphics.Typeface;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewOutlineProvider;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;

import androidx.annotation.NonNull;
import androidx.recyclerview.widget.LinearLayoutManager;
import androidx.recyclerview.widget.RecyclerView;

import com.google.android.material.bottomsheet.BottomSheetBehavior;
import com.google.android.material.bottomsheet.BottomSheetDialog;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;

import cl.arichard.descargador.R;
import cl.arichard.descargador.VideoSearchSheet;
import cl.arichard.descargador.data.RecommendationEngine;
import cl.arichard.descargador.model.SearchResult;
import cl.arichard.descargador.model.Song;
import cl.arichard.descargador.player.PlayerManager;

/**
 * «Canciones similares»: la radio de YouTube Music a partir de una canción. Cada una se escucha de inmediato
 * (dejando el resto como cola) o se suma a la cola actual.
 */
public final class RelatedSongsSheet {
    private final Activity activity;
    private final Song song;
    private final PlayerManager player = PlayerManager.getInstance();
    private final List<SearchResult> results = new ArrayList<>();
    private BottomSheetDialog dialog;
    private RecyclerView list;
    private ProgressBar loading;
    private TextView status;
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

        TextView heading = new TextView(activity);
        heading.setText(Tr.t("Canciones similares"));
        heading.setTextSize(18f);
        heading.setTypeface(null, Typeface.BOLD);
        heading.setTextColor(color(R.color.text_primary));
        heading.setPadding(dp(4), 0, dp(4), dp(2));
        root.addView(heading);

        TextView subtitle = new TextView(activity);
        subtitle.setText(song.getTitle() == null ? "" : Tr.f("Basadas en «%s»", song.getTitle()));
        subtitle.setTextSize(12f);
        subtitle.setTextColor(color(R.color.text_secondary));
        subtitle.setPadding(dp(4), 0, dp(4), dp(8));
        root.addView(subtitle);

        FrameLayout body = new FrameLayout(activity);
        list = new RecyclerView(activity);
        list.setLayoutManager(new LinearLayoutManager(activity));
        list.setAdapter(adapter);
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
        root.getLayoutParams().height = Math.round(activity.getResources().getDisplayMetrics().heightPixels * .72f);
        BottomSheetBehavior<?> behavior = dialog.getBehavior();
        behavior.setState(BottomSheetBehavior.STATE_EXPANDED);
        behavior.setSkipCollapsed(true);
        dialog.setOnDismissListener(d -> generation++);
        dialog.show();
        load();
    }

    private void load() {
        final int mine = ++generation;
        final String videoId = song.getVideoId();
        status.setVisibility(View.GONE);
        loading.setVisibility(View.VISIBLE);
        if (videoId == null || videoId.isEmpty()) {
            render(new ArrayList<>(), true);
            return;
        }
        new Thread(() -> {
            List<SearchResult> found = new ArrayList<>();
            boolean failed = false;
            try { found.addAll(YtMusicApi.related(videoId, RecommendationEngine.PER_SEED)); } catch (Exception ignored) { failed = true; }
            if (found.isEmpty()) { try { found.addAll(YoutubeApi.related(videoId, RecommendationEngine.PER_SEED)); failed = false; } catch (Exception ignored) { /* se conserva el error */ } }
            List<SearchResult> usable = new ArrayList<>();
            Set<String> seen = new HashSet<>();
            seen.add(videoId);
            for (SearchResult item : VideoSearchSheet.usable(found)) if (seen.add(item.getId())) usable.add(item);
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
            status.setVisibility(View.VISIBLE);
        }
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
            LinearLayout row = new LinearLayout(activity);
            row.setGravity(Gravity.CENTER_VERTICAL);
            row.setPadding(dp(4), dp(6), dp(4), dp(6));

            ImageView cover = rounded(dp(44), dp(8));
            row.addView(cover, new LinearLayout.LayoutParams(dp(44), dp(44)));

            LinearLayout texts = new LinearLayout(activity);
            texts.setOrientation(LinearLayout.VERTICAL);
            texts.setPadding(dp(10), 0, dp(8), 0);
            TextView title = line("", 13f, R.color.text_primary, true);
            TextView meta = line("", 11f, R.color.text_secondary, false);
            texts.addView(title);
            texts.addView(meta);
            row.addView(texts, new LinearLayout.LayoutParams(0, -2, 1));

            TextView play = new TextView(activity);
            play.setText(Tr.t("Reproducir"));
            play.setTextSize(12f);
            play.setTextColor(color(R.color.accent));
            play.setPadding(dp(10), dp(8), dp(10), dp(8));
            row.addView(play);

            TextView queue = new TextView(activity);
            queue.setText(Tr.t("Cola"));
            queue.setTextSize(12f);
            queue.setTextColor(color(R.color.text_secondary));
            queue.setPadding(dp(10), dp(8), dp(4), dp(8));
            row.addView(queue);

            return new Holder(row, cover, title, meta, play, queue);
        }

        @Override public void onBindViewHolder(@NonNull Holder holder, int position) {
            SearchResult item = results.get(position);
            holder.title.setText(item.getTitle() == null ? "" : item.getTitle());
            holder.meta.setText(meta(item));
            ImageLoader.getInstance().load(item.getThumbnailUrl(), holder.cover);
            holder.play.setOnClickListener(v -> OnlineTrackMenu.playList(activity, Tr.t("Canciones similares"), results, position));
            holder.queue.setOnClickListener(v -> {
                PlayerManager.getInstance().enqueue(OnlineTrackMenu.songOf(item), false);
                android.widget.Toast.makeText(activity, Tr.t("Agregada a la cola"), android.widget.Toast.LENGTH_SHORT).show();
            });
        }

        @Override public int getItemCount() { return results.size(); }

        final class Holder extends RecyclerView.ViewHolder {
            final ImageView cover;
            final TextView title, meta, play, queue;
            Holder(View itemView, ImageView cover, TextView title, TextView meta, TextView play, TextView queue) {
                super(itemView);
                this.cover = cover; this.title = title; this.meta = meta; this.play = play; this.queue = queue;
            }
        }
    }
}
