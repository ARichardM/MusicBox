package cl.arichard.descargador.adapter;

import cl.arichard.descargador.util.Tr;
import cl.arichard.descargador.util.AccentColors;

import android.content.Context;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ImageView;
import android.widget.TextView;
import androidx.annotation.NonNull;
import androidx.core.content.ContextCompat;
import androidx.recyclerview.widget.RecyclerView;
import cl.arichard.descargador.R;
import cl.arichard.descargador.data.PlaylistManager;
import cl.arichard.descargador.model.Song;
import cl.arichard.descargador.player.PlayerManager;
import cl.arichard.descargador.util.CoverArtLoader;
import java.io.File;
import java.util.ArrayList;
import java.util.List;

public class SongAdapter extends RecyclerView.Adapter<SongAdapter.SongViewHolder> {

    public interface OnSongClickListener {
        void onSongClick(Song song, List<Song> queue, int position);
        void onFavoriteClick(Song song, int position);
        void onMenuClick(Song song, View anchor, int position);
        /** Llamado cuando el modo de selección cambia (se activa/desactiva o cambia el conteo). */
        default void onSelectionChanged(int count) {}
    }

    private final Context context;
    private final List<Song> originalList = new ArrayList<>();
    private final List<Song> displayedList = new ArrayList<>();
    private final OnSongClickListener listener;
    private final java.util.Set<String> selectedPaths = new java.util.LinkedHashSet<>();
    private final java.util.Set<String> downloadingVideoIds = new java.util.HashSet<>();
    private final java.util.Set<String> justCompletedVideoIds = new java.util.HashSet<>();
    private boolean selectionMode = false;

    private String currentQuery = "";
    private String artistFilter = "";

    public String getArtistFilter() { return artistFilter; }

    private static String artistName(Song song) {
        String artist = song.getArtist();
        // Las playlists antiguas de Windows guardaban «artista · álbum» como canal.
        return (song.isOnline() ? artist.split(" · ", 2)[0] : artist).trim();
    }

    public List<String> getArtists() {
        java.util.Set<String> artists = new java.util.TreeSet<>(String.CASE_INSENSITIVE_ORDER);
        for (Song song : originalList) artists.add(artistName(song));
        return new ArrayList<>(artists);
    }

    public void setArtistFilter(String artist) {
        artistFilter = artist == null ? "" : artist.trim();
        applyFiltersAndSort();
    }

    /** Cómo se ordena la lista. DEFAULT respeta el orden recibido (el de la playlist o el del escáner). */
    public enum Sort { DEFAULT, TITLE, ARTIST, RECENT, PLAYS, DURATION }
    private Sort sort = Sort.DEFAULT;
    private boolean playlistOrder;
    private String playlistName = "";
    private static final java.util.regex.Pattern SORT_MARKS = java.util.regex.Pattern.compile("\\p{M}+");
    public void setPlaylistName(String name) { playlistName = name == null ? "" : name; }
    /** Sentido natural de cada orden: A→Z, de menor a mayor duración, lo más reciente o lo más escuchado primero. */
    private boolean ascending = true;

    public Sort getSort() { return sort; }
    public boolean isAscending() { return ascending; }

    public void setSort(Sort newSort, boolean newAscending) {
        if (sort == newSort && ascending == newAscending) return;
        sort = newSort; ascending = newAscending;
        applyFiltersAndSort();
    }

    public SongAdapter(Context context, List<Song> songs, OnSongClickListener listener) {
        this.context = context;
        this.listener = listener;
        setHasStableIds(true);
        updateSongs(songs);
    }

    private final java.util.Map<String, Boolean> fileExists = new java.util.HashMap<>();

    /** Cached: hitting the disk for every row bound while flinging is what made fast scrolling stutter. */
    private boolean fileExists(String path) {
        if (path == null) return false;
        Boolean cached = fileExists.get(path);
        if (cached == null) { cached = new File(path).exists(); fileExists.put(path, cached); }
        return cached;
    }

    public void updateSongs(List<Song> songs) {
        updateSongs(songs, false);
    }

    /** Las playlists reciben sus entradas en orden de incorporación, incluidas las canciones online. */
    public void updateSongs(List<Song> songs, boolean playlistOrder) {
        this.playlistOrder = playlistOrder;
        fileExists.clear();
        originalList.clear();
        if (songs != null) {
            originalList.addAll(songs);
        }
        applyFiltersAndSort();
    }

    private void sortDisplayed() {
        if (sort == Sort.DEFAULT) { if (!ascending) java.util.Collections.reverse(displayedList); return; }
        cl.arichard.descargador.data.PlaylistManager manager = cl.arichard.descargador.data.PlaylistManager.getInstance(context);
        java.util.Comparator<Song> byTitle = java.util.Comparator.comparing(song -> sortText(song.getTitle()));
        java.util.Comparator<Song> order;
        switch (sort) {
            case ARTIST: order = java.util.Comparator.comparing((Song song) -> sortText(artistName(song))).thenComparing(byTitle); break;
            case DURATION: order = ((java.util.Comparator<Song>) (a, b) -> Long.compare(a.getDuration(), b.getDuration())).thenComparing(byTitle); break;
            case RECENT: {
                java.util.Map<String, Long> dates = playlistOrder ? manager.membershipDates(playlistName) : manager.libraryDates();
                java.util.Map<String, Long> stamps = new java.util.HashMap<>();
                if (playlistOrder) {
                    for (int i = 0; i < originalList.size(); i++) {
                        Song song = originalList.get(i);
                        stamps.put(song.getPath(), dates.getOrDefault(manager.songIdentity(song), i + 1L));
                    }
                } else {
                    for (Song song : displayedList) {
                        stamps.put(song.getPath(), dates.getOrDefault(manager.songIdentity(song), song.getDateAdded()));
                    }
                }
                order = (a, b) -> Long.compare(stamps.get(b.getPath()), stamps.get(a.getPath()));
                break;
            }
            case PLAYS: {
                // Se cuentan una sola vez: contar dentro del comparador tomaría el candado de los clics muchas veces.
                java.util.Map<String, Integer> plays = new java.util.HashMap<>();
                cl.arichard.descargador.data.ClickStats stats = cl.arichard.descargador.data.ClickStats.getInstance(context);
                for (Song song : displayedList) {
                    String key = manager.songIdentity(song);
                    int count = key.startsWith("youtube:") ? stats.count("yt:" + key.substring(8)) : stats.count(song);
                    plays.put(song.getPath(), count);
                }
                order = ((java.util.Comparator<Song>) (a, b) -> Integer.compare(plays.get(b.getPath()), plays.get(a.getPath()))).thenComparing(byTitle);
                break;
            }
            default: order = byTitle;
        }
        if (playlistOrder || displayedList.stream().anyMatch(song -> manager.songIdentity(song).startsWith("youtube:"))) {
            order = order.thenComparing(manager::songIdentity);
        }
        java.util.Collections.sort(displayedList, ascending ? order : order.reversed());
    }

    private static String sortText(String text) {
        String normalized = java.text.Normalizer.normalize(text.trim().toLowerCase(java.util.Locale.ROOT),
                java.text.Normalizer.Form.NFD);
        return SORT_MARKS.matcher(normalized).replaceAll("");
    }

    public void filter(String query) {
        this.currentQuery = query != null ? query.trim().toLowerCase(java.util.Locale.ROOT) : "";
        applyFiltersAndSort();
    }

    private void applyFiltersAndSort() {
        List<Song> before = new ArrayList<>(displayedList);
        displayedList.clear();
        for (Song s : originalList) {
            if (!artistFilter.isEmpty() && !artistFilter.equalsIgnoreCase(artistName(s))) continue;
            // Check text query filter
            if (!currentQuery.isEmpty()) {
                boolean matchTitle = s.getTitle().toLowerCase(java.util.Locale.ROOT).contains(currentQuery);
                boolean matchArtist = s.getArtist().toLowerCase(java.util.Locale.ROOT).contains(currentQuery);
                boolean matchAlbum = s.getAlbum() != null && s.getAlbum().toLowerCase(java.util.Locale.ROOT).contains(currentQuery);
                if (!matchTitle && !matchArtist && !matchAlbum) {
                    continue;
                }
            }

            displayedList.add(s);
        }

        sortDisplayed();
        List<Song> after = new ArrayList<>(displayedList);
        androidx.recyclerview.widget.DiffUtil.calculateDiff(new androidx.recyclerview.widget.DiffUtil.Callback() {
            @Override public int getOldListSize() { return before.size(); }
            @Override public int getNewListSize() { return after.size(); }
            @Override public boolean areItemsTheSame(int a, int b) { return before.get(a).getPath().equals(after.get(b).getPath()); }
            @Override public boolean areContentsTheSame(int a, int b) {
                Song old = before.get(a), next = after.get(b);
                return old.getTitle().equals(next.getTitle()) && old.getArtist().equals(next.getArtist()) && old.getDuration() == next.getDuration();
            }
        }).dispatchUpdatesTo(this);
    }
    @Override public long getItemId(int position) {
        long id = 0xcbf29ce484222325L;
        for (char value : displayedList.get(position).getPath().toCharArray()) id = (id ^ value) * 0x100000001b3L;
        return id;
    }

    public List<Song> getSelectedSongs() {
        List<Song> result = new ArrayList<>();
        for (Song s : displayedList) if (selectedPaths.contains(s.getPath())) result.add(s);
        return result;
    }
    public int getSelectionCount() { return selectedPaths.size(); }
    public boolean isSelectionMode() { return selectionMode; }
    public boolean areAllSelected() { return !displayedList.isEmpty() && selectedPaths.size() >= displayedList.size() && allDisplayedSelected(); }

    private boolean allDisplayedSelected() {
        for (Song s : displayedList) if (!selectedPaths.contains(s.getPath())) return false;
        return true;
    }

    private int indexOfPath(String path) {
        for (int i = 0; i < displayedList.size(); i++) if (displayedList.get(i).getPath().equals(path)) return i;
        return -1;
    }

    /** Solo se repintan las filas que cambian, con una pequeña animación en la marca. */
    public void clearSelection() {
        boolean wasActive = selectionMode;
        selectedPaths.clear();
        selectionMode = false;
        if (wasActive) notifyItemRangeChanged(0, displayedList.size(), SELECTION);
        if (listener != null) listener.onSelectionChanged(0);
    }
    public void selectAll() {
        for (Song s : displayedList) selectedPaths.add(s.getPath());
        if (!displayedList.isEmpty()) {
            selectionMode = true;
            notifyItemRangeChanged(0, displayedList.size(), SELECTION);
            if (listener != null) listener.onSelectionChanged(selectedPaths.size());
        }
    }
    /** Marca todas si falta alguna; si ya están todas, las desmarca (y sale del modo selección). */
    public void toggleSelectAll() {
        if (areAllSelected()) clearSelection(); else selectAll();
    }
    private void toggleSelection(Song song) {
        if (selectedPaths.contains(song.getPath())) selectedPaths.remove(song.getPath());
        else selectedPaths.add(song.getPath());
        boolean ended = selectedPaths.isEmpty();
        if (ended) selectionMode = false;
        int index = indexOfPath(song.getPath());
        if (ended) notifyItemRangeChanged(0, displayedList.size(), SELECTION);
        else if (index >= 0) notifyItemChanged(index, SELECTION);
        if (listener != null) listener.onSelectionChanged(selectedPaths.size());
    }
    public void activateSelectionMode(Song firstSong) {
        selectionMode = true;
        selectedPaths.clear();
        if (firstSong != null) selectedPaths.add(firstSong.getPath());
        notifyItemRangeChanged(0, displayedList.size(), SELECTION);
        if (listener != null) listener.onSelectionChanged(selectedPaths.size());
    }

    public List<Song> getDisplayedList() { return displayedList; }

    private static final String PROGRESS = "progress";
    private static final String SELECTION = "selection";
    private final java.util.Map<String, Float> downloadProgress = new java.util.HashMap<>();

    /** Real progress (0 to 1) of the download of [videoId]; a negative value means "still connecting". */
    public void setDownloadProgress(String videoId, float fraction) {
        if (videoId == null || videoId.isEmpty()) return;
        downloadProgress.put(videoId, fraction);
        for (int i = 0; i < displayedList.size(); i++) {
            if (videoId.equals(displayedList.get(i).getVideoId())) notifyItemChanged(i, PROGRESS);
        }
    }

    public void setDownloadStarted(String videoId) {
        if (videoId == null || videoId.isEmpty()) return;
        downloadingVideoIds.add(videoId);
        notifyDataSetChanged();
    }

    public void setDownloadFinished(String videoId, boolean success) {
        if (videoId == null || videoId.isEmpty()) return;
        downloadingVideoIds.remove(videoId);
        downloadProgress.remove(videoId);
        if (success) justCompletedVideoIds.add(videoId);
        notifyDataSetChanged();
    }

    @NonNull @Override
    public SongViewHolder onCreateViewHolder(@NonNull ViewGroup parent, int viewType) {
        View v = LayoutInflater.from(context).inflate(R.layout.item_song, parent, false);
        return new SongViewHolder(v);
    }

    @Override
    public void onBindViewHolder(@NonNull SongViewHolder holder, int position, @NonNull java.util.List<Object> payloads) {
        if (payloads.contains(SELECTION)) {
            bindSelection(holder, displayedList.get(position), true);
            return;
        }
        if (payloads.contains(PROGRESS)) {
            String id = displayedList.get(position).getVideoId();
            Float fraction = id == null ? null : downloadProgress.get(id);
            holder.progressDownload.setProgress(fraction == null ? -1f : fraction);
            return;
        }
        super.onBindViewHolder(holder, position, payloads);
    }

    /** Rutas de canciones recién agregadas que entran con realce la próxima vez que se dibujan. */
    private final java.util.Set<String> arriving = new java.util.LinkedHashSet<>();

    /** Marca canciones recién agregadas a la playlist para que aparezcan con su animación de llegada. */
    public void highlightArrivals(java.util.Collection<String> paths) {
        arriving.clear();
        if (paths != null) arriving.addAll(paths);
        for (int i = 0; i < displayedList.size(); i++)
            if (arriving.contains(displayedList.get(i).getPath())) notifyItemChanged(i);
    }

    /** Realza la canción sin competir con las transformaciones del animador de RecyclerView. */
    private void playArrival(SongViewHolder holder, int order) {
        View row = holder.itemView;
        float density = row.getResources().getDisplayMetrics().density;
        android.graphics.drawable.GradientDrawable glow = new android.graphics.drawable.GradientDrawable();
        glow.setColor(AccentColors.getColor(row.getContext(), R.color.accent));
        glow.setCornerRadius(16 * density);
        glow.setAlpha(0);
        row.setForeground(glow);
        long delay = Math.min(order, 6) * 70L;
        android.animation.ValueAnimator pulse = android.animation.ValueAnimator.ofFloat(0f, 1f);
        holder.arrivalPulse = pulse;
        pulse.setStartDelay(delay);
        pulse.setDuration(1600);
        pulse.addUpdateListener(animation -> {
            float t = (float) animation.getAnimatedValue();
            // Dos destellos suaves que se apagan: se nota la canción nueva sin molestar.
            double wave = Math.abs(Math.sin(t * Math.PI * 2)) * (1f - t);
            glow.setAlpha((int) Math.round(70 * wave));
        });
        pulse.addListener(new android.animation.AnimatorListenerAdapter() {
            @Override public void onAnimationEnd(android.animation.Animator animation) {
                if (holder.arrivalPulse == animation) {
                    holder.arrivalPulse = null;
                    row.setForeground(null);
                }
            }
        });
        pulse.start();
    }

    private void clearArrival(SongViewHolder holder) {
        if (holder.arrivalPulse != null) holder.arrivalPulse.cancel();
        holder.arrivalPulse = null;
        holder.itemView.setForeground(null);
    }

    @Override public void onViewDetachedFromWindow(@NonNull SongViewHolder holder) {
        clearArrival(holder);
        super.onViewDetachedFromWindow(holder);
    }

    @Override
    public void onViewRecycled(@NonNull SongViewHolder holder) {
        clearArrival(holder);
        holder.itemView.animate().cancel();
        holder.itemView.setAlpha(1f);
        holder.itemView.setTranslationX(0f);
        holder.itemView.setForeground(null);
        super.onViewRecycled(holder);
    }

    @Override
    public void onBindViewHolder(@NonNull SongViewHolder holder, int position) {
        clearArrival(holder);
        Song song = displayedList.get(position);
        if (!arriving.isEmpty() && arriving.remove(song.getPath())) {
            int order = 0;
            for (int i = 0; i < position; i++) if (arriving.contains(displayedList.get(i).getPath())) order++;
            playArrival(holder, order);
        }
        holder.txtTitle.setText(song.getTitle());
        holder.txtSubtitle.setText(song.getArtist() + " • " + song.getFormattedDuration());
        int clicks = cl.arichard.descargador.util.Clicks.of(holder.itemView.getContext(), song);
        holder.txtClicks.setVisibility(clicks > 0 ? View.VISIBLE : View.GONE);
        holder.txtClicks.setText(cl.arichard.descargador.util.Clicks.format(clicks));

        CoverArtLoader.getInstance().loadSongCover(song.getCoverPath(), holder.imgCover);

        String videoId = song.getVideoId();
        boolean downloading = videoId != null && downloadingVideoIds.contains(videoId);
        boolean savedOnline = videoId != null && context.getSharedPreferences("downloaded_videos", Context.MODE_PRIVATE)
                .getBoolean(videoId, false);
        boolean isLocalFile = fileExists(song.getPath());
        holder.imgDownloadedBadge.animate().cancel();
        if (downloading && !selectionMode) {
            Float fraction = downloadProgress.get(videoId);
            holder.progressDownload.setProgress(fraction == null ? -1f : fraction);
        }
        holder.progressDownload.setActive(downloading && !selectionMode);
        if (holder.imgDownloadedBadge != null) {
            // Files MusicBox downloaded get the download mark; files that come from a music folder get a folder mark.
            boolean fromFolder = isLocalFile && !savedOnline && !isMusicBoxFile(song.getPath());
            holder.imgDownloadedBadge.setImageResource(fromFolder ? R.drawable.ic_folder_badge : R.drawable.ic_downloaded_badge);
            // El acento puro se pierde sobre el fondo oscuro: se aclara para que la marca de descarga se lea con claridad.
            int markColor = AccentColors.getColor(context, fromFolder ? R.color.text_secondary : R.color.accent);
            if (!fromFolder) markColor = androidx.core.graphics.ColorUtils.blendARGB(markColor, 0xFFFFFFFF, .18f);
            holder.imgDownloadedBadge.setImageTintList(android.content.res.ColorStateList.valueOf(markColor));
            holder.imgDownloadedBadge.setContentDescription(Tr.t(fromFolder ? "De una carpeta" : "Descargada en el dispositivo"));
            holder.imgDownloadedBadge.setVisibility((isLocalFile || savedOnline) && !downloading && !selectionMode
                    ? View.VISIBLE : View.GONE);
            holder.imgDownloadedBadge.setScaleX(1f);
            holder.imgDownloadedBadge.setScaleY(1f);
            holder.imgDownloadedBadge.setRotation(0f);
            holder.imgDownloadedBadge.setAlpha(1f);
            if (savedOnline && justCompletedVideoIds.remove(videoId))
                cl.arichard.descargador.util.DownloadMark.reveal(holder.imgDownloadedBadge);
        }
        // El lugar de la marca solo ocupa espacio si hay algo que mostrar en él.
        if (holder.downloadMarkSlot != null) holder.downloadMarkSlot.setVisibility(
                (downloading && !selectionMode) || holder.imgDownloadedBadge.getVisibility() == View.VISIBLE
                        ? View.VISIBLE : View.GONE);

        bindSelection(holder, song, false);

        boolean fav = PlaylistManager.getInstance(context).isFavorite(song.getPath());
        holder.btnFavorite.setImageResource(fav ? R.drawable.ic_favorite_filled : R.drawable.ic_favorite);
        holder.btnFavorite.setContentDescription(cl.arichard.descargador.util.Tr.t(fav ? "Quitar de favoritos" : "Agregar a favoritos"));

        holder.itemView.setOnClickListener(v -> {
            if (selectionMode) {
                toggleSelection(song);
            } else {
                if (listener != null) listener.onSongClick(song, displayedList, position);
            }
        });

        holder.itemView.setOnLongClickListener(v -> {
            if (!selectionMode) {
                activateSelectionMode(song);
                return true;
            }
            return false;
        });

        holder.btnFavorite.setOnClickListener(v -> {
            boolean nowFav = PlaylistManager.getInstance(context).toggleFavoriteSong(song);
            holder.btnFavorite.setImageResource(nowFav ? R.drawable.ic_favorite_filled : R.drawable.ic_favorite);
            holder.btnFavorite.setContentDescription(cl.arichard.descargador.util.Tr.t(nowFav ? "Quitar de favoritos" : "Agregar a favoritos"));
            cl.arichard.descargador.util.SafeTap.pop(holder.btnFavorite, nowFav);
            if (listener != null) listener.onFavoriteClick(song, position);
        });

        holder.btnMenu.setOnClickListener(v -> {
            if (listener != null) listener.onMenuClick(song, holder.btnMenu, position);
        });
        cl.arichard.descargador.util.SafeTap.install(holder.btnMenu);
        cl.arichard.descargador.util.SafeTap.install(holder.btnFavorite);
        cl.arichard.descargador.util.SafeTap.installRowTap(holder.itemView);
    }

    public void refreshPlayingIndicator() {
        if (getItemCount() > 0) notifyItemRangeChanged(0, getItemCount(), SELECTION);
    }

    /** Todo lo que cambia al seleccionar: resalte, marca, botones y el sello de descargada. Se repite sin tocar la portada. */
    private void bindSelection(SongViewHolder holder, Song song, boolean animate) {
        boolean isSelected = selectedPaths.contains(song.getPath());
        cl.arichard.descargador.data.DeviceConnectManager connect =
                cl.arichard.descargador.data.DeviceConnectManager.getInstance(context);
        Song current = connect.getDisplaySong();
        boolean samePath = current != null && current.getPath() != null && current.getPath().equals(song.getPath());
        String curVid = current != null ? current.getVideoId() : null;
        String songVid = song.getVideoId();
        boolean sameVid = curVid != null && !curVid.isEmpty() && curVid.equals(songVid);
        boolean isPlayingThis = !selectionMode && (samePath || sameVid);

        int accentColor = AccentColors.getColor(holder.itemView.getContext(), R.color.accent);
        int primaryTextColor = AccentColors.getColor(holder.itemView.getContext(), R.color.text_primary);

        if (selectionMode) {
            // Selection mode UI
            holder.itemView.setBackgroundResource(isSelected ? R.drawable.bg_song_playing : 0);
            holder.txtTitle.setTextColor(isSelected ? accentColor : primaryTextColor);
            holder.viewPlayingOverlay.setVisibility(isSelected ? View.VISIBLE : View.GONE);
            holder.imgIndicator.setVisibility(isSelected ? View.VISIBLE : View.GONE);
            if (isSelected) holder.imgIndicator.setImageResource(R.drawable.ic_check);
            holder.btnFavorite.setVisibility(View.GONE);
            holder.btnMenu.setVisibility(View.GONE);
        } else {
            holder.itemView.setBackgroundResource(isPlayingThis ? R.drawable.bg_song_playing : 0);
            holder.imgIndicator.setImageResource(connect.isDisplayPlaying() ? R.drawable.ic_pause : R.drawable.ic_play_arrow);
            holder.itemView.setContentDescription(song.getTitle() + (isPlayingThis ? cl.arichard.descargador.util.Tr.t(" · Canción actual") : ""));
            if (isPlayingThis) {
                holder.txtTitle.setTextColor(accentColor);
                holder.viewPlayingOverlay.setVisibility(View.VISIBLE);
                holder.imgIndicator.setVisibility(View.VISIBLE);
            } else {
                holder.txtTitle.setTextColor(primaryTextColor);
                holder.viewPlayingOverlay.setVisibility(View.GONE);
                holder.imgIndicator.setVisibility(View.GONE);
            }
            holder.btnFavorite.setVisibility(View.VISIBLE);
            holder.btnMenu.setVisibility(View.VISIBLE);
        }
        if (holder.imgDownloadedBadge != null) {
            String id = song.getVideoId();
            boolean busy = id != null && downloadingVideoIds.contains(id);
            boolean saved = id != null && context.getSharedPreferences("downloaded_videos", Context.MODE_PRIVATE).getBoolean(id, false);
            holder.imgDownloadedBadge.setVisibility((fileExists(song.getPath()) || saved) && !busy && !selectionMode ? View.VISIBLE : View.GONE);
        }
        if (animate && selectionMode && isSelected) cl.arichard.descargador.util.SafeTap.pop(holder.imgIndicator, true);
    }

    @Override public int getItemCount() { return displayedList.size(); }

    private boolean isMusicBoxFile(String path) {
        return path != null && (path.contains("/Android/data/" + context.getPackageName() + "/") || path.contains("/Download/Descargador/"));
    }

    static class SongViewHolder extends RecyclerView.ViewHolder {
        TextView txtTitle, txtSubtitle, txtClicks;
        ImageView imgCover, imgIndicator, btnFavorite, btnMenu, imgDownloadedBadge;
        cl.arichard.descargador.util.LoadingRingView progressDownload;
        View downloadMarkSlot;
        View viewPlayingOverlay;
        android.animation.ValueAnimator arrivalPulse;

        public SongViewHolder(@NonNull View itemView) {
            super(itemView);
            txtTitle = itemView.findViewById(R.id.txtSongTitle);
            txtSubtitle = itemView.findViewById(R.id.txtSongSubtitle);
            txtClicks = itemView.findViewById(R.id.txtSongClicks);
            imgCover = itemView.findViewById(R.id.imgSongCover);
            imgIndicator = itemView.findViewById(R.id.imgPlayingIndicator);
            viewPlayingOverlay = itemView.findViewById(R.id.viewPlayingOverlay);
            btnFavorite = itemView.findViewById(R.id.btnFavorite);
            btnMenu = itemView.findViewById(R.id.btnSongMenu);
            imgDownloadedBadge = itemView.findViewById(R.id.imgDownloadedBadge);
            progressDownload = itemView.findViewById(R.id.progressSongDownload);
            downloadMarkSlot = itemView.findViewById(R.id.downloadMarkSlot);
        }
    }
}
