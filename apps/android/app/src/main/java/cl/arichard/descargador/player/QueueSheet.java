package cl.arichard.descargador.player;

import cl.arichard.descargador.util.AccentColors;

import android.app.Activity;
import android.graphics.Typeface;
import android.text.Editable;
import android.text.TextWatcher;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ArrayAdapter;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.TextView;
import com.google.android.material.dialog.MaterialAlertDialogBuilder;
import androidx.core.content.ContextCompat;
import androidx.recyclerview.widget.ItemTouchHelper;
import androidx.recyclerview.widget.LinearLayoutManager;
import androidx.recyclerview.widget.RecyclerView;
import cl.arichard.descargador.DescargadorApp;
import cl.arichard.descargador.R;
import cl.arichard.descargador.data.DeviceConnectManager;
import cl.arichard.descargador.data.MusicScanner;
import cl.arichard.descargador.data.PlaylistManager;
import cl.arichard.descargador.model.Song;
import cl.arichard.descargador.util.CoverArtLoader;
import cl.arichard.descargador.util.Tr;
import com.google.android.material.bottomsheet.BottomSheetBehavior;
import com.google.android.material.bottomsheet.BottomSheetDialog;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.HashSet;
import java.util.Set;

/**
 * One editable queue shared by local music, online tracks and both players. It lives in a dialog (mini player
 * button) or inline, inside the full player's own bottom sheet that the user can pull up.
 */
public final class QueueSheet implements PlayerManager.PlaybackListener, DeviceConnectManager.Listener {
    private final Activity activity;
    private final PlayerManager player = PlayerManager.getInstance();
    private final DeviceConnectManager connect;
    private final boolean inline;
    private final QueueAdapter adapter = new QueueAdapter();
    private List<Song> displayedQueue = new ArrayList<>();
    private int displayedIndex = -1;
    private BottomSheetDialog dialog;
    private BottomSheetBehavior<?> behavior;
    private TextView heading, subheading, empty, autoplayStatus, hint;
    private View autoplayView;
    private com.google.android.material.switchmaterial.SwitchMaterial autoplayToggle;
    private ImageView nextCover;
    private TextView nextMeta;
    private RecyclerView recycler;
    private ItemTouchHelper touchHelper;
    private boolean dragging;

    public static void show(Activity activity) { new QueueSheet(activity, false).openDialog(); }

    /** Builds the queue inside [container]; the caller owns [behavior] and its expand/collapse states. */
    public static QueueSheet embed(Activity activity, ViewGroup container, BottomSheetBehavior<?> behavior) {
        QueueSheet sheet = new QueueSheet(activity, true);
        sheet.behavior = behavior;
        container.addView(sheet.build(null), new ViewGroup.LayoutParams(-1, -1));
        // La pista de reordenar solo aparece con la hoja abierta: en la vista compacta estorba.
        int state = behavior.getState();
        sheet.revealNow(state == BottomSheetBehavior.STATE_EXPANDED || state == BottomSheetBehavior.STATE_HALF_EXPANDED);
        behavior.addBottomSheetCallback(new BottomSheetBehavior.BottomSheetCallback() {
            private float lastOffset=state==BottomSheetBehavior.STATE_EXPANDED?1f:0f;
            private boolean dragging,downward;
            @Override public void onStateChanged(android.view.View view, int newState) {
                if (newState==BottomSheetBehavior.STATE_DRAGGING) dragging=true;
                else if (dragging && newState==BottomSheetBehavior.STATE_SETTLING) {
                    dragging=false;
                    // Modest reduction: release after 42% of the travel rather than halfway.
                    if(downward && lastOffset<.58f) view.post(()->behavior.setState(BottomSheetBehavior.STATE_COLLAPSED));
                }
                if (newState == BottomSheetBehavior.STATE_EXPANDED || newState == BottomSheetBehavior.STATE_HALF_EXPANDED) sheet.reveal(true);
                else if (newState == BottomSheetBehavior.STATE_COLLAPSED) sheet.reveal(false);
            }
            @Override public void onSlide(android.view.View view, float offset) {
                // Aparecen completas en cuanto la hoja empieza a abrirse: sin quedar apagadas a medio camino.
                if(dragging && Math.abs(offset-lastOffset)>.001f)downward=offset<lastOffset;
                lastOffset=offset;
                sheet.reveal(offset > .12f);
            }
        });
        return sheet;
    }

    private QueueSheet(Activity activity, boolean inline) {
        this.activity = activity;
        this.connect = DeviceConnectManager.getInstance(activity);
        this.inline = inline;
    }
    private boolean revealed;

    private View[] revealable() { return new View[]{hint, autoplayView, autoplayStatus}; }

    /** La pista de arrastre y la reproducción automática solo importan con la hoja abierta: entran y salen con un fundido corto. */
    private void reveal(boolean show) {
        if (revealed == show) return;
        revealed = show;
        for (View view : revealable()) {
            if (view == null) continue;
            view.animate().cancel();
            view.animate().alpha(show ? 1f : 0f).setDuration(show ? 180 : 120).start();
        }
    }

    private void revealNow(boolean show) {
        revealed = show;
        for (View view : revealable()) if (view != null) { view.animate().cancel(); view.setAlpha(show ? 1f : 0f); }
    }
    public void detach() {
        player.removeListener(this);
        connect.removeListener(this);
    }
    public void scrollToCurrent() {
        if (recycler != null) recycler.scrollToPosition(Math.max(0, connect.getDisplayQueueIndex()));
    }

    private int dp(int value) { return Math.round(value * activity.getResources().getDisplayMetrics().density); }
    private TextView text(String value, int size) {
        TextView text = new TextView(activity); text.setText(value); text.setTextSize(size);
        text.setTextColor(AccentColors.getColor(activity, R.color.text_primary));
        text.setGravity(Gravity.CENTER_VERTICAL); return text;
    }
    private TextView button(String label, Runnable action) {
        TextView button = text(label, 14); button.setGravity(Gravity.CENTER);
        button.setMinHeight(dp(48)); button.setPadding(dp(12), 0, dp(12), 0);
        button.setTextColor(AccentColors.getColor(activity, R.color.accent));
        button.setBackgroundResource(R.drawable.bg_text_button);
        button.setOnClickListener(v -> action.run());
        cl.arichard.descargador.util.SafeTap.install(button); return button;
    }

    private void openDialog() {
        dialog = new BottomSheetDialog(activity);
        LinearLayout root = build(dialog::dismiss);
        dialog.setContentView(root);
        behavior = dialog.getBehavior();
        root.getLayoutParams().height = Math.round(activity.getResources().getDisplayMetrics().heightPixels * .78f);
        behavior.setState(BottomSheetBehavior.STATE_EXPANDED);
        dialog.setOnDismissListener(v -> detach());
        attach();
        dialog.show();
        scrollToCurrent();
    }

    /** Interruptor de reproducción automática: al acabar la cola sigue con canciones parecidas. */
    private View autoplayRow() {
        LinearLayout row = new LinearLayout(activity); row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(dp(4), dp(4), dp(4), dp(4));
        LinearLayout labels = new LinearLayout(activity); labels.setOrientation(LinearLayout.VERTICAL);
        TextView title = text(Tr.t("Reproducción automática"), 15); title.setTypeface(null, Typeface.BOLD);
        TextView detail = text(Tr.t("Agrega canciones similares al final de la cola"), 12);
        detail.setTextColor(AccentColors.getColor(activity, R.color.text_secondary));
        labels.addView(title); labels.addView(detail);
        row.addView(labels, new LinearLayout.LayoutParams(0, -2, 1));
        autoplayToggle = new com.google.android.material.switchmaterial.SwitchMaterial(activity);
        autoplayToggle.setChecked(connect.isDisplayAutoplay());
        autoplayToggle.setContentDescription(Tr.t("Reproducción automática"));
        autoplayToggle.setOnClickListener(view -> connect.setAutoplay(autoplayToggle.isChecked()));
        row.setMinimumHeight(dp(48));
        row.setOnClickListener(view -> autoplayToggle.performClick());
        row.addView(autoplayToggle);
        return row;
    }

    public void attach() {
        player.addListener(this);
        connect.addListener(this);
        refresh();
    }

    /** The queue UI: header, list and footer actions. [close] adds a "Cerrar" button when it is not null. */
    private LinearLayout build(Runnable close) {
        LinearLayout root = new LinearLayout(activity); root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(12), dp(8), dp(12), dp(inline ? 12 : 20));
        root.setBackgroundColor(inline ? 0 : AccentColors.getColor(activity, R.color.bg_primary));
        View handle = new View(activity); handle.setBackgroundResource(R.drawable.bg_sheet_handle);
        LinearLayout.LayoutParams handleParams = new LinearLayout.LayoutParams(dp(40), dp(4));
        handleParams.gravity = Gravity.CENTER_HORIZONTAL; handleParams.topMargin = dp(2); root.addView(handle, handleParams);

        LinearLayout header = new LinearLayout(activity); header.setGravity(Gravity.CENTER_VERTICAL);
        if (inline) {
            View.OnClickListener expand = v -> { if (behavior != null) behavior.setState(BottomSheetBehavior.STATE_EXPANDED); };
            header.setOnClickListener(expand);handle.setOnClickListener(expand);
            header.setContentDescription(Tr.t("Abrir cola"));header.setFocusable(true);
        }
        LinearLayout titles = new LinearLayout(activity); titles.setOrientation(LinearLayout.VERTICAL);
        heading = text(Tr.t("Cola de reproducción"), inline ? 17 : 20); heading.setTypeface(null, Typeface.BOLD);
        titles.addView(heading);
        // Fila de la siguiente canción: miniatura redondeada y su título, visible en la vista compacta.
        LinearLayout nextRow = new LinearLayout(activity); nextRow.setGravity(Gravity.CENTER_VERTICAL);
        nextCover = new ImageView(activity); nextCover.setScaleType(ImageView.ScaleType.CENTER_CROP);
        nextCover.setBackgroundResource(R.drawable.bg_cover_fallback);
        nextCover.setOutlineProvider(new android.view.ViewOutlineProvider() {
            @Override public void getOutline(View view, android.graphics.Outline outline) {
                outline.setRoundRect(0, 0, view.getWidth(), view.getHeight(), dp(8));
            }
        });
        nextCover.setClipToOutline(true);
        nextRow.addView(nextCover, new LinearLayout.LayoutParams(dp(40), dp(40)));
        LinearLayout nextTexts = new LinearLayout(activity); nextTexts.setOrientation(LinearLayout.VERTICAL);
        nextTexts.setPadding(dp(12), 0, 0, 0);
        subheading = text("", 14); subheading.setSingleLine(true); subheading.setEllipsize(android.text.TextUtils.TruncateAt.END);
        subheading.setTextColor(AccentColors.getColor(activity, R.color.text_primary));
        nextMeta = text("", 12); nextMeta.setSingleLine(true); nextMeta.setEllipsize(android.text.TextUtils.TruncateAt.END);
        nextMeta.setTextColor(AccentColors.getColor(activity, R.color.text_secondary));
        nextTexts.addView(subheading); nextTexts.addView(nextMeta);
        nextRow.addView(nextTexts, new LinearLayout.LayoutParams(0, -2, 1));
        nextRow.setVisibility(inline ? View.VISIBLE : View.GONE);
        LinearLayout.LayoutParams nextParams = new LinearLayout.LayoutParams(-1, -2);
        nextParams.topMargin = dp(inline ? 10 : 0);
        titles.addView(nextRow, nextParams);
        header.addView(titles, new LinearLayout.LayoutParams(0, dp(inline ? 76 : 56), 1));
        if (close != null) header.addView(button(Tr.t("Cerrar"), close));
        root.addView(header);

        hint = text(Tr.t("Mantén pulsado y arrastra para cambiar el orden"), 12);
        hint.setTextColor(AccentColors.getColor(activity, R.color.text_secondary)); root.addView(hint);
        autoplayView = autoplayRow();
        root.addView(autoplayView);
        autoplayStatus = text("", 12);
        autoplayStatus.setPadding(dp(4), dp(4), dp(4), dp(8));
        autoplayStatus.setTextColor(AccentColors.getColor(activity, R.color.accent));
        autoplayStatus.setOnClickListener(v -> player.retryAutoplay());
        root.addView(autoplayStatus);
        empty = text(Tr.t("Tu cola está vacía. Agrega tus canciones favoritas."), 15);
        empty.setPadding(0, dp(24), 0, dp(24)); root.addView(empty);
        recycler = new RecyclerView(activity); recycler.setLayoutManager(new LinearLayoutManager(activity));
        recycler.setClipToPadding(false);
        recycler.setPadding(0, 0, 0, dp(24));
        recycler.setAdapter(adapter); root.addView(recycler, new LinearLayout.LayoutParams(-1, 0, 1));
        touchHelper = new ItemTouchHelper(new ItemTouchHelper.SimpleCallback(ItemTouchHelper.UP | ItemTouchHelper.DOWN, 0) {
            @Override public RecyclerView.ViewHolder chooseDropTarget(RecyclerView.ViewHolder selected,
                    List<RecyclerView.ViewHolder> targets, int x, int y) {
                // Swap as the row crosses its neighbour's centre, rather than requiring
                // the finger to travel beyond the neighbour's entire height.
                float center = y + selected.itemView.getHeight() / 2f;
                RecyclerView.ViewHolder closest = null; float distance = Float.MAX_VALUE;
                for (RecyclerView.ViewHolder target : targets) {
                    float delta = Math.abs(center - (target.itemView.getTop() + target.itemView.getHeight() / 2f));
                    if (delta < distance) { distance = delta; closest = target; }
                }
                return closest;
            }
            @Override public boolean onMove(RecyclerView view, RecyclerView.ViewHolder from, RecyclerView.ViewHolder to) {
                int a = from.getBindingAdapterPosition(), b = to.getBindingAdapterPosition();
                if (a < 0 || b < 0 || a >= displayedQueue.size() || b >= displayedQueue.size()) return false;
                Song moved = displayedQueue.remove(a);
                displayedQueue.add(b, moved);
                if (displayedIndex == a) displayedIndex = b;
                else if (a < displayedIndex && b >= displayedIndex) displayedIndex--;
                else if (b <= displayedIndex && displayedIndex < a) displayedIndex++;
                connect.moveQueueItem(a, b);
                adapter.notifyItemMoved(a, b);
                return true;
            }
            @Override public void onSwiped(RecyclerView.ViewHolder holder, int direction) {}
            @Override public void onSelectedChanged(RecyclerView.ViewHolder holder, int state) {
                dragging = state != ItemTouchHelper.ACTION_STATE_IDLE;
                if (behavior != null) behavior.setDraggable(!dragging);
                super.onSelectedChanged(holder, state);
            }
            @Override public void clearView(RecyclerView view, RecyclerView.ViewHolder holder) {
                super.clearView(view, holder); dragging = false;
                if (behavior != null) behavior.setDraggable(true);
                view.getParent().requestDisallowInterceptTouchEvent(false); refresh();
            }
        });
        touchHelper.attachToRecyclerView(recycler);
        recycler.setNestedScrollingEnabled(true);

        LinearLayout footer = new LinearLayout(activity);
        LinearLayout.LayoutParams addParams = new LinearLayout.LayoutParams(0, dp(52), 1); addParams.setMargins(0, dp(8), dp(3), 0);
        LinearLayout.LayoutParams clearParams = new LinearLayout.LayoutParams(0, dp(52), 1); clearParams.setMargins(dp(3), dp(8), 0, 0);
        footer.addView(button(Tr.t("＋ Agregar"), this::chooseSongs), addParams);
        footer.addView(button(Tr.t("Limpiar cola"), connect::clearQueue), clearParams);
        root.addView(footer);
        return root;
    }

    private void refresh() {
        if (dragging || recycler == null) return;
        recycler.post(() -> {
            if (dragging) return;
            boolean remoteMode = connect.isControllingRemote();
            displayedQueue = new ArrayList<>(connect.getDisplayQueue());
            displayedIndex = connect.getDisplayQueueIndex();
            adapter.notifyDataSetChanged();
            int count = displayedQueue.size();
            boolean autoplay = connect.isDisplayAutoplay();
            autoplayToggle.setChecked(autoplay);
            boolean searching = !remoteMode && autoplay && player.isAutoplayLoading();
            String error = (!remoteMode && autoplay) ? player.getAutoplayError() : "";
            autoplayStatus.setVisibility(searching || !error.isEmpty() ? View.VISIBLE : View.GONE);
            autoplayStatus.setText(searching ? Tr.t("Buscando canciones similares…") : error);
            autoplayStatus.setEnabled(!searching);
            int displayTotal = Math.max(count, connect.getDisplayQueueTotal());
            heading.setText(Tr.t("Cola · ") + displayTotal);
            empty.setVisibility(count == 0 ? View.VISIBLE : View.GONE);
            int next = displayedIndex + 1;
            boolean hasNext = next > 0 && next < count;
            if (!hasNext && connect.getDisplayRepeat() == 1 && count > 1) {
                next = 0;
                hasNext = true;
            }
            subheading.setText(hasNext
                    ? Tr.t("Siguiente: ") + displayedQueue.get(next).getTitle() : Tr.t("No hay más canciones en la cola"));
            nextMeta.setText(hasNext ? nextDetail(displayedQueue.get(next)) : "");
            nextMeta.setVisibility(hasNext ? View.VISIBLE : View.GONE);
            if (hasNext) CoverArtLoader.getInstance().loadSongCover(displayedQueue.get(next).getCoverPath(), nextCover);
            else { nextCover.setTag(null); nextCover.setImageResource(R.drawable.bg_cover_fallback); }
        });
    }
    /** «Artista · 3:45»; sin la parte que no se conoce. */
    private static String nextDetail(Song song) {
        String artist = song.getArtist() == null ? "" : song.getArtist().trim();
        if (artist.equalsIgnoreCase("<unknown>")) artist = "";
        String duration = song.getDuration() > 0 ? song.getFormattedDuration() : "";
        return artist.isEmpty() ? duration : duration.isEmpty() ? artist : artist + " · " + duration;
    }
    @Override public void onConnectStateChanged() { refresh(); }
    @Override public void onQueueChanged() { refresh(); }
    @Override public void onTrackChanged(Song song) { refresh(); }
    @Override public void onPlaybackStateChanged(boolean playing) { refresh(); }
    @Override public void onProgressUpdate(int position, int duration) {}

    private boolean alive() {
        return !activity.isFinishing() && !activity.isDestroyed() && (dialog == null || dialog.isShowing());
    }

    private void chooseSongs() {
        DescargadorApp.IO.execute(() -> {
            List<Song> library = MusicScanner.scanAllMusic(activity);
            Map<String, Song> choices = new LinkedHashMap<>();
            for (Song song : library) choices.put(song.getPath(), song);
            PlaylistManager manager = PlaylistManager.getInstance(activity);
            for (String name : manager.getPlaylistNames()) for (Song song : manager.resolveSongs(name, library))
                choices.put(song.getPath(), song);
            activity.runOnUiThread(() -> {
                if (!alive()) return;
                showPicker(new ArrayList<>(choices.values()));
            });
        });
    }
    private void showPicker(List<Song> choices) {
        LinearLayout content = new LinearLayout(activity); content.setOrientation(LinearLayout.VERTICAL);
        EditText search = new EditText(activity); search.setHint(Tr.t("Buscar en tu música y playlists")); search.setSingleLine(true);
        content.addView(search);
        ListView list = new ListView(activity); list.setChoiceMode(ListView.CHOICE_MODE_MULTIPLE);
        content.addView(list, new LinearLayout.LayoutParams(-1, dp(300)));
        Set<String> selected = new HashSet<>(); List<Song> visible = new ArrayList<>();
        ArrayAdapter<String> labels = new ArrayAdapter<>(activity, android.R.layout.simple_list_item_multiple_choice);
        list.setAdapter(labels);
        Runnable filter = () -> {
            visible.clear(); labels.clear();
            String query = search.getText().toString().toLowerCase(Locale.ROOT);
            for (Song song : choices) if ((song.getTitle() + " " + song.getArtist()).toLowerCase(Locale.ROOT).contains(query)) {
                visible.add(song); labels.add(song.getTitle() + " · " + song.getArtist());
            }
            list.clearChoices();
            for (int i = 0; i < visible.size(); i++) list.setItemChecked(i, selected.contains(visible.get(i).getPath()));
        };
        list.setOnItemClickListener((parent, view, position, id) -> {
            String key = visible.get(position).getPath();
            if (list.isItemChecked(position)) selected.add(key); else selected.remove(key);
        });
        search.addTextChangedListener(new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence s, int start, int count, int after) {}
            @Override public void onTextChanged(CharSequence s, int start, int before, int count) { filter.run(); }
            @Override public void afterTextChanged(Editable s) {}
        });
        filter.run();
        new MaterialAlertDialogBuilder(activity).setTitle(choices.isEmpty() ? Tr.t("Agrega música o guarda canciones en una playlist") : Tr.t("Agregar a la cola"))
                .setView(content).setNegativeButton(Tr.t("Cancelar"), null).setPositiveButton(Tr.t("Agregar"), (d, which) -> {
                    for (Song song : choices) if (selected.contains(song.getPath())) connect.enqueueSong(song, false);
                }).show();
    }

    private class QueueAdapter extends RecyclerView.Adapter<QueueHolder> {
        @Override public QueueHolder onCreateViewHolder(ViewGroup parent, int type) {
            LinearLayout row = new LinearLayout(activity); row.setGravity(Gravity.CENTER_VERTICAL);
            row.setLayoutParams(new RecyclerView.LayoutParams(-1, -2));
            row.setPadding(dp(10), dp(6), dp(6), dp(6));
            ImageView cover = new ImageView(activity); cover.setScaleType(ImageView.ScaleType.CENTER_CROP);
            cover.setBackgroundResource(R.drawable.bg_cover_fallback);
            cover.setOutlineProvider(new android.view.ViewOutlineProvider() {
                @Override public void getOutline(View view, android.graphics.Outline outline) {
                    outline.setRoundRect(0, 0, view.getWidth(), view.getHeight(), dp(6));
                }
            });
            cover.setClipToOutline(true);
            row.addView(cover, new LinearLayout.LayoutParams(dp(44), dp(44)));
            TextView title = text("", 14); title.setMaxLines(2); title.setPadding(dp(10), 0, dp(4), 0);
            row.addView(title, new LinearLayout.LayoutParams(0, dp(54), 1));
            TextView remove = button("×", () -> {}); remove.setTextSize(24); remove.setContentDescription(Tr.t("Quitar de la cola"));
            row.addView(remove, new LinearLayout.LayoutParams(dp(44), dp(48)));
            TextView drag = text("≡", 24); drag.setGravity(Gravity.CENTER); drag.setContentDescription(Tr.t("Arrastrar para reordenar"));
            row.addView(drag, new LinearLayout.LayoutParams(dp(44), dp(48)));
            return new QueueHolder(row, cover, title, remove, drag);
        }
        @Override public void onBindViewHolder(QueueHolder holder, int position) {
            if (position < 0 || position >= displayedQueue.size()) return;
            Song song = displayedQueue.get(position);
            boolean active = position == displayedIndex;
            holder.title.setText((active ? Tr.t("Ahora · ") : "") + song.getTitle() + "\n" + song.getArtist());
            holder.title.setTextColor(AccentColors.getColor(activity, active ? R.color.accent : R.color.text_primary));
            holder.itemView.setBackgroundResource(active ? R.drawable.bg_song_playing : 0);
            CoverArtLoader.getInstance().loadSongCover(song.getCoverPath(), holder.cover);
            holder.itemView.setOnClickListener(v -> {
                int pos = holder.getBindingAdapterPosition();
                if (pos >= 0) connect.playQueueIndex(pos);
            });
            cl.arichard.descargador.util.SafeTap.installRowTap(holder.itemView);
            holder.remove.setOnClickListener(v -> {
                int pos = holder.getBindingAdapterPosition();
                if (pos >= 0) connect.removeQueueItem(pos);
            });
            holder.drag.setOnTouchListener((v, event) -> {
                if (event.getActionMasked() == MotionEvent.ACTION_DOWN) {
                    recycler.getParent().requestDisallowInterceptTouchEvent(true);
                    touchHelper.startDrag(holder);
                }
                return true;
            });
        }
        @Override public int getItemCount() { return displayedQueue.size(); }
    }
    private static class QueueHolder extends RecyclerView.ViewHolder {
        final ImageView cover; final TextView title, remove, drag;
        QueueHolder(View view, ImageView cover, TextView title, TextView remove, TextView drag) {
            super(view); this.cover = cover; this.title = title; this.remove = remove; this.drag = drag;
        }
    }
}
