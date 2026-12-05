package cl.arichard.descargador.adapter;

import android.content.Context;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ImageView;
import android.widget.TextView;
import androidx.annotation.NonNull;
import androidx.recyclerview.widget.RecyclerView;
import cl.arichard.descargador.R;
import cl.arichard.descargador.model.SearchResult;
import cl.arichard.descargador.util.ImageLoader;
import cl.arichard.descargador.data.PlaylistManager;
import java.util.HashSet;
import java.util.Set;
import java.util.ArrayList;
import java.util.List;

public class SearchResultAdapter extends RecyclerView.Adapter<RecyclerView.ViewHolder> {

    public interface OnResultClickListener {
        void onMoreClick(SearchResult result, View anchor);
        void onPlayClick(SearchResult result);
        void onFavoriteChanged(SearchResult result, boolean favorite);
        void onItemClick(SearchResult result);
    }

    private final Context context;
    private final List<SearchResult> results = new ArrayList<>();
    private final OnResultClickListener listener;
    private final Set<String> downloadedIds = new HashSet<>();
    private final Set<String> downloadedTitles = new HashSet<>();
    private static final String PROGRESS = "progress";
    private final Set<String> downloadingIds = new HashSet<>();
    private final java.util.Map<String, Float> downloadProgress = new java.util.HashMap<>();
    private final Set<String> justCompletedIds = new HashSet<>();
    private static final int TYPE_RESULT = 0, TYPE_LOADING_MORE = 1;
    /** Spinner al final de la lista mientras llega la página siguiente. */
    private boolean loadingMore;
    /** Desde esta posición, las filas recién agregadas entran con una animación; -1 si no hay ninguna. */
    private int appearFrom = -1;

    public SearchResultAdapter(Context context, OnResultClickListener listener) {
        this.context = context;
        this.listener = listener;
    }

    /** Pestaña de la búsqueda ("songs", "videos" o "all"): decide la forma del marco de la imagen. */
    private String filter = "songs";

    public void setFilter(String value) {
        String next = value == null ? "songs" : value;
        if (next.equals(filter)) return;
        filter = next;
        notifyDataSetChanged();
    }

    public void setDownloadedIds(Set<String> ids) {
        if (downloadedIds.equals(ids == null ? java.util.Collections.emptySet() : ids)) return;
        downloadedIds.clear();
        if (ids != null) downloadedIds.addAll(ids);
        notifyDataSetChanged();
    }

    public void setDownloadedTitles(Set<String> titles) {
        Set<String> clean = new HashSet<>();
        if (titles != null) for (String t : titles) if (t != null && !t.isEmpty()) clean.add(t);
        if (downloadedTitles.equals(clean)) return;
        downloadedTitles.clear();
        downloadedTitles.addAll(clean);
        notifyDataSetChanged();
    }

    public void setDownloadingIds(Set<String> ids) {
        downloadingIds.clear();
        if (ids != null) downloadingIds.addAll(ids);
        notifyDataSetChanged();
    }

    public void addDownloadingId(String id) {
        if (id != null) {
            downloadingIds.add(id);
            notifyDataSetChanged();
        }
    }

    /** Real progress (0 to 1) of the download of [id]; a negative value means "still connecting". */
    public void setDownloadProgress(String id, float fraction) {
        if (id == null) return;
        downloadProgress.put(id, fraction);
        for (int i = 0; i < results.size(); i++) {
            if (id.equals(results.get(i).getId())) { notifyItemChanged(i, PROGRESS); break; }
        }
    }

    public void removeDownloadingId(String id) {
        if (id != null) {
            downloadProgress.remove(id);
            downloadingIds.remove(id);
            notifyDataSetChanged();
        }
    }

    public void markDownloadCompleted(String id) {
        if (id != null) {
            downloadProgress.remove(id);
            downloadingIds.remove(id);
            downloadedIds.add(id);
            justCompletedIds.add(id);
            notifyDataSetChanged();
        }
    }

    private String normalize(String value) {
        if (value == null) return "";
        return java.text.Normalizer.normalize(value, java.text.Normalizer.Form.NFD)
                .replaceAll("\\p{InCombiningDiacriticalMarks}+", "")
                .replaceAll("[^\\p{L}\\p{N}]", "")
                .toLowerCase(java.util.Locale.ROOT);
    }

    public void setResults(List<SearchResult> newResults) {
        List<SearchResult> next = newResults == null ? new ArrayList<>() : new ArrayList<>(newResults);
        int before = results.size();
        if (before > 0 && next.size() > before && startsWithCurrent(next)) {
            // Página siguiente: solo se insertan las filas nuevas, sin redibujar ni saltar lo que ya se ve.
            results.addAll(next.subList(before, next.size()));
            appearFrom = before;
            notifyItemRangeInserted(before, next.size() - before);
            return;
        }
        results.clear();
        results.addAll(next);
        appearFrom = -1;
        notifyDataSetChanged();
    }

    private boolean startsWithCurrent(List<SearchResult> next) {
        for (int i = 0; i < results.size(); i++)
            if (!results.get(i).getId().equals(next.get(i).getId())) return false;
        return true;
    }

    /** Muestra u oculta el spinner del final mientras se carga la página siguiente. */
    public void setLoadingMore(boolean loading) {
        if (loading == loadingMore) return;
        loadingMore = loading;
        if (loading) notifyItemInserted(results.size());
        else notifyItemRemoved(results.size());
    }

    public boolean isLoadingMore() { return loadingMore; }

    @Override
    public int getItemViewType(int position) {
        return position >= results.size() ? TYPE_LOADING_MORE : TYPE_RESULT;
    }
    public List<SearchResult> getResults() { return new ArrayList<>(results); }

    @NonNull
    @Override
    public RecyclerView.ViewHolder onCreateViewHolder(@NonNull ViewGroup parent, int viewType) {
        if (viewType == TYPE_LOADING_MORE) {
            float density = context.getResources().getDisplayMetrics().density;
            android.widget.FrameLayout footer = new android.widget.FrameLayout(context);
            footer.setLayoutParams(new RecyclerView.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, Math.round(72 * density)));
            cl.arichard.descargador.util.LoadingRingView ring = new cl.arichard.descargador.util.LoadingRingView(context);
            ring.setId(R.id.searchLoadingMoreRing);
            int size = Math.round(30 * density);
            footer.addView(ring, new android.widget.FrameLayout.LayoutParams(size, size, android.view.Gravity.CENTER));
            return new LoadingHolder(footer, ring);
        }
        View view = LayoutInflater.from(context).inflate(R.layout.item_search_result, parent, false);
        return new ViewHolder(view);
    }

    @Override
    public void onBindViewHolder(@NonNull RecyclerView.ViewHolder row, int position, @NonNull List<Object> payloads) {
        if (row instanceof ViewHolder && payloads.contains(PROGRESS)) {
            ViewHolder holder = (ViewHolder) row;
            Float fraction = downloadProgress.get(results.get(position).getId());
            holder.progressDownload.setProgress(fraction == null ? -1f : fraction);
            return;
        }
        super.onBindViewHolder(row, position, payloads);
    }

    @Override
    public void onBindViewHolder(@NonNull RecyclerView.ViewHolder row, int position) {
        if (row instanceof LoadingHolder) {
            ((LoadingHolder) row).ring.setActive(true);
            return;
        }
        ViewHolder holder = (ViewHolder) row;
        SearchResult item = results.get(position);
        animateArrival(holder.itemView, position);
        holder.txtTitle.setText(item.getTitle());
        boolean navigable = item.isNavigable();
        boolean isArtist = "artist".equals(item.getKind());
        if (navigable) {
            holder.txtChannel.setText(item.getChannel());
        } else {
            holder.txtChannel.setText(item.getDurationSeconds() > 0
                    ? item.getChannel() + " • " + item.getFormattedDuration()
                    : item.getChannel());
        }

        // Artistas: marco circular. Canciones/álbumes/playlists: cuadrado. Videos: 16:9.
        float density = context.getResources().getDisplayMetrics().density;
        boolean wide = !navigable && ("videos".equals(filter) || "video".equals(item.getKind())
                || ("all".equals(filter) && item.getThumbnailUrl() != null && item.getThumbnailUrl().contains("ytimg.com/vi/")));
        ViewGroup.LayoutParams frame = holder.thumbFrame.getLayoutParams();
        int frameWidth = Math.round((wide ? 110 : 62) * density);
        if (frame.width != frameWidth) { frame.width = frameWidth; holder.thumbFrame.setLayoutParams(frame); }
        holder.circularThumb = isArtist;
        holder.thumbFrame.invalidateOutline();
        ImageLoader.getInstance().load(item.getThumbnailUrl(), holder.imgThumbnail);

        if (navigable) {
            holder.imgDownloaded.animate().cancel();
            holder.imgDownloaded.setVisibility(View.GONE);
            holder.progressDownload.setActive(false);
            if (holder.downloadMarkSlot != null) holder.downloadMarkSlot.setVisibility(View.GONE);
            holder.btnFavorite.setVisibility(View.GONE);
            holder.btnMore.setVisibility(View.GONE);
            if (holder.imgChevron != null) holder.imgChevron.setVisibility(View.VISIBLE);
        } else {
            holder.btnFavorite.setVisibility(View.VISIBLE);
            holder.btnMore.setVisibility(View.VISIBLE);
            if (holder.imgChevron != null) holder.imgChevron.setVisibility(View.GONE);
            boolean isDownloading = downloadingIds.contains(item.getId());
            String normalizedTitle = normalize(item.getTitle());
            boolean isDownloaded = downloadedIds.contains(item.getId()) || (!normalizedTitle.isEmpty() && downloadedTitles.contains(normalizedTitle));

            holder.imgDownloaded.animate().cancel();
            holder.imgDownloaded.setRotation(0f);
            if (isDownloading) {
                Float fraction = downloadProgress.get(item.getId());
                holder.progressDownload.setProgress(fraction == null ? -1f : fraction);
                holder.progressDownload.setActive(true);
                holder.imgDownloaded.setVisibility(View.GONE);
            } else {
                holder.progressDownload.setActive(false);
                if (isDownloaded) {
                    holder.imgDownloaded.setVisibility(View.VISIBLE);
                    if (justCompletedIds.remove(item.getId())) {
                        cl.arichard.descargador.util.DownloadMark.reveal(holder.imgDownloaded);
                    } else {
                        holder.imgDownloaded.setScaleX(1f);
                        holder.imgDownloaded.setScaleY(1f);
                        holder.imgDownloaded.setAlpha(1f);
                    }
                } else {
                    holder.imgDownloaded.setVisibility(View.GONE);
                }
            }
            if (holder.downloadMarkSlot != null) {
                holder.downloadMarkSlot.setVisibility(isDownloading || isDownloaded ? View.VISIBLE : View.GONE);
            }
            boolean favorite = PlaylistManager.getInstance(context).isOnlineTrackInPlaylist("Favoritos", item.getId());
            holder.btnFavorite.setImageResource(favorite ? R.drawable.ic_favorite_filled : R.drawable.ic_favorite);
        }

        holder.btnMore.setOnClickListener(v -> {
            if (!navigable && listener != null) listener.onMoreClick(item, holder.btnMore);
        });

        holder.btnPlay.setOnClickListener(v -> {
            if (listener == null) return;
            if (navigable) listener.onItemClick(item);
            else listener.onPlayClick(item);
        });
        cl.arichard.descargador.util.SafeTap.install(holder.btnPlay);
        cl.arichard.descargador.util.SafeTap.install(holder.btnFavorite);
        cl.arichard.descargador.util.SafeTap.install(holder.btnMore);
        cl.arichard.descargador.util.SafeTap.installRowTap(holder.itemView);
        holder.btnFavorite.setOnClickListener(v -> {
            PlaylistManager pm = PlaylistManager.getInstance(context);
            boolean exists = pm.isOnlineTrackInPlaylist("Favoritos", item.getId());
            if (exists) pm.removeSongFromPlaylist("Favoritos", "youtube:" + item.getId());
            else pm.addOnlineTrack("Favoritos", item);
            cl.arichard.descargador.util.SafeTap.pop(holder.btnFavorite, !exists);
            if (listener != null) listener.onFavoriteChanged(item, !exists);
            int currentPosition = holder.getBindingAdapterPosition();
            if (currentPosition != RecyclerView.NO_POSITION) notifyItemChanged(currentPosition);
        });

        holder.itemView.setOnClickListener(v -> {
            if (listener != null) listener.onItemClick(item);
        });
    }

    /** Las filas de una página nueva suben y aparecen en cascada, sin cortes. */
    private void animateArrival(View row, int position) {
        row.animate().cancel();
        if (appearFrom < 0 || position < appearFrom) {
            row.setAlpha(1f);
            row.setTranslationY(0f);
            return;
        }
        float density = context.getResources().getDisplayMetrics().density;
        row.setAlpha(0f);
        row.setTranslationY(18 * density);
        row.animate().alpha(1f).translationY(0f).setDuration(280)
                .setStartDelay(Math.min(6, position - appearFrom) * 45L)
                .setInterpolator(new android.view.animation.DecelerateInterpolator(1.6f)).start();
    }

    @Override
    public void onViewRecycled(@NonNull RecyclerView.ViewHolder holder) {
        if (holder instanceof LoadingHolder) {
            ((LoadingHolder) holder).ring.setActive(false);
        } else {
            holder.itemView.animate().cancel();
            holder.itemView.setAlpha(1f);
            holder.itemView.setTranslationY(0f);
        }
        super.onViewRecycled(holder);
    }

    @Override
    public int getItemCount() {
        return results.size() + (loadingMore ? 1 : 0);
    }

    private static final class LoadingHolder extends RecyclerView.ViewHolder {
        final cl.arichard.descargador.util.LoadingRingView ring;

        LoadingHolder(View footer, cl.arichard.descargador.util.LoadingRingView ring) {
            super(footer);
            this.ring = ring;
        }
    }

    private static final class ViewHolder extends RecyclerView.ViewHolder {
        ImageView imgThumbnail;
        TextView txtTitle;
        TextView txtChannel;
        View btnMore;
        ImageView btnPlay, btnFavorite, imgDownloaded, imgChevron;
        cl.arichard.descargador.util.LoadingRingView progressDownload;

        View thumbFrame, downloadMarkSlot;
        boolean circularThumb;

        public ViewHolder(@NonNull View itemView) {
            super(itemView);
            thumbFrame = itemView.findViewById(R.id.thumbFrame);
            downloadMarkSlot = itemView.findViewById(R.id.downloadMarkSlotResult);
            // Esquinas redondeadas del marco de la portada (o círculo para artistas).
            final float radius = 10 * itemView.getResources().getDisplayMetrics().density;
            thumbFrame.setOutlineProvider(new android.view.ViewOutlineProvider() {
                @Override public void getOutline(View view, android.graphics.Outline outline) {
                    float r = circularThumb ? Math.min(view.getWidth(), view.getHeight()) / 2f : radius;
                    outline.setRoundRect(0, 0, view.getWidth(), view.getHeight(), r);
                }
            });
            thumbFrame.setClipToOutline(true);
            imgThumbnail = itemView.findViewById(R.id.imgThumbnail);
            txtTitle = itemView.findViewById(R.id.txtResultTitle);
            txtChannel = itemView.findViewById(R.id.txtResultChannel);
            btnMore = itemView.findViewById(R.id.btnMoreResult);
            btnPlay = itemView.findViewById(R.id.btnPlayResult);
            btnFavorite = itemView.findViewById(R.id.btnFavoriteResult);
            imgDownloaded = itemView.findViewById(R.id.imgDownloadedResult);
            imgChevron = itemView.findViewById(R.id.imgChevronResult);
            progressDownload = itemView.findViewById(R.id.progressDownloadResult);
        }
    }
}
