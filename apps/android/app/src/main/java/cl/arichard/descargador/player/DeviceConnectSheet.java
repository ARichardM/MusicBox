package cl.arichard.descargador.player;

import android.app.Activity;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.SeekBar;
import android.widget.TextView;
import android.widget.Toast;
import androidx.core.content.ContextCompat;
import cl.arichard.descargador.R;
import cl.arichard.descargador.data.DeviceConnectManager;
import cl.arichard.descargador.util.AccentColors;
import cl.arichard.descargador.util.Tr;
import com.google.android.material.bottomsheet.BottomSheetDialog;
import java.util.List;

/**
 * Hoja compacta para elegir y controlar el dispositivo donde suena MusicBox
 * (Android, Windows y Web), con ícono diferenciado por plataforma y volumen remoto.
 */
public final class DeviceConnectSheet implements DeviceConnectManager.Listener {
    private final Activity activity;
    private final DeviceConnectManager connect;
    private BottomSheetDialog dialog;
    private LinearLayout listContainer;
    private LinearLayout volumeBox;
    private SeekBar volumeSeek;
    private TextView volumeLabel;
    private TextView subtitleView;
    private boolean draggingVolume;
    private String lastListSignature = "";

    private DeviceConnectSheet(Activity activity) {
        this.activity = activity;
        this.connect = DeviceConnectManager.getInstance(activity);
    }

    public static void show(Activity activity) {
        if (activity == null || activity.isFinishing()) return;
        new DeviceConnectSheet(activity).open();
    }

    private int dp(int value) {
        return Math.round(value * activity.getResources().getDisplayMetrics().density);
    }

    private void open() {
        connect.refreshNow();
        dialog = new BottomSheetDialog(activity);
        LinearLayout root = new LinearLayout(activity);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(18), dp(12), dp(18), dp(22));
        root.setBackgroundResource(R.drawable.bg_queue_sheet);

        // Handle
        View handle = new View(activity);
        GradientDrawable handleBg = new GradientDrawable();
        handleBg.setColor(ContextCompat.getColor(activity, R.color.text_muted));
        handleBg.setAlpha(90);
        handleBg.setCornerRadius(dp(3));
        handle.setBackground(handleBg);
        LinearLayout.LayoutParams handleLp = new LinearLayout.LayoutParams(dp(36), dp(4));
        handleLp.gravity = Gravity.CENTER_HORIZONTAL;
        handleLp.bottomMargin = dp(14);
        root.addView(handle, handleLp);

        // Header
        LinearLayout header = new LinearLayout(activity);
        header.setOrientation(LinearLayout.HORIZONTAL);
        header.setGravity(Gravity.CENTER_VERTICAL);

        ImageView headerIcon = new ImageView(activity);
        headerIcon.setImageResource(R.drawable.ic_devices);
        headerIcon.setColorFilter(AccentColors.getColor(activity, R.color.accent));
        LinearLayout.LayoutParams hiLp = new LinearLayout.LayoutParams(dp(22), dp(22));
        hiLp.setMarginEnd(dp(10));
        header.addView(headerIcon, hiLp);

        LinearLayout titles = new LinearLayout(activity);
        titles.setOrientation(LinearLayout.VERTICAL);
        TextView title = new TextView(activity);
        title.setText(Tr.t("Dispositivos"));
        title.setTextColor(ContextCompat.getColor(activity, R.color.text_primary));
        title.setTextSize(17);
        title.setTypeface(null, Typeface.BOLD);
        titles.addView(title);

        subtitleView = new TextView(activity);
        subtitleView.setTextColor(ContextCompat.getColor(activity, R.color.text_secondary));
        subtitleView.setTextSize(12);
        titles.addView(subtitleView);

        header.addView(titles, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        root.addView(header);

        // Device list container
        listContainer = new LinearLayout(activity);
        listContainer.setOrientation(LinearLayout.VERTICAL);
        LinearLayout.LayoutParams listLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        listLp.topMargin = dp(14);
        root.addView(listContainer, listLp);

        // Compact remote volume control (shown only when controlling a remote device)
        volumeBox = new LinearLayout(activity);
        volumeBox.setOrientation(LinearLayout.VERTICAL);
        volumeBox.setPadding(dp(14), dp(10), dp(14), dp(10));
        GradientDrawable volBg = new GradientDrawable();
        volBg.setColor(ContextCompat.getColor(activity, R.color.bg_card));
        volBg.setCornerRadius(dp(14));
        volumeBox.setBackground(volBg);
        LinearLayout.LayoutParams volLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        volLp.topMargin = dp(12);

        LinearLayout volHeader = new LinearLayout(activity);
        volHeader.setOrientation(LinearLayout.HORIZONTAL);
        volHeader.setGravity(Gravity.CENTER_VERTICAL);
        TextView volTitle = new TextView(activity);
        volTitle.setText(Tr.t("Volumen remoto"));
        volTitle.setTextColor(ContextCompat.getColor(activity, R.color.text_secondary));
        volTitle.setTextSize(12);
        volTitle.setTypeface(null, Typeface.BOLD);
        volHeader.addView(volTitle, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        volumeLabel = new TextView(activity);
        volumeLabel.setTextColor(AccentColors.getColor(activity, R.color.accent));
        volumeLabel.setTextSize(12);
        volumeLabel.setTypeface(null, Typeface.BOLD);
        volHeader.addView(volumeLabel);
        volumeBox.addView(volHeader);

        volumeSeek = new SeekBar(activity);
        volumeSeek.setMax(100);
        volumeSeek.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            @Override public void onProgressChanged(SeekBar sb, int progress, boolean fromUser) {
                if (fromUser) volumeLabel.setText(progress + "%");
            }
            @Override public void onStartTrackingTouch(SeekBar sb) { draggingVolume = true; }
            @Override public void onStopTrackingTouch(SeekBar sb) {
                draggingVolume = false;
                connect.setRemoteVolume(sb.getProgress() / 100f);
            }
        });
        LinearLayout.LayoutParams seekLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        seekLp.topMargin = dp(4);
        volumeBox.addView(volumeSeek, seekLp);
        volumeBox.setVisibility(View.GONE);
        root.addView(volumeBox, volLp);

        dialog.setContentView(root);
        dialog.setOnShowListener(d -> {
            View sheet = dialog.findViewById(com.google.android.material.R.id.design_bottom_sheet);
            if (sheet != null) sheet.setBackgroundColor(Color.TRANSPARENT);
        });
        dialog.setOnDismissListener(d -> connect.removeListener(this));
        connect.addListener(this);
        render();
        dialog.show();
    }

    private void render() {
        if (dialog == null || activity.isFinishing()) return;
        int accent = AccentColors.getColor(activity, R.color.accent);
        int textPrimary = ContextCompat.getColor(activity, R.color.text_primary);
        int textSecondary = ContextCompat.getColor(activity, R.color.text_secondary);
        int textMuted = ContextCompat.getColor(activity, R.color.text_muted);
        int cardColor = ContextCompat.getColor(activity, R.color.bg_card);

        DeviceConnectManager.DeviceState remote = connect.getControlledDevice();
        if (remote != null) {
            subtitleView.setText(Tr.t("Escuchando en ") + remote.name + " · " + DeviceConnectManager.platformLabel(remote.platform));
            subtitleView.setTextColor(accent);
            volumeBox.setVisibility(View.VISIBLE);
            if (!draggingVolume) {
                int pct = Math.round(connect.getDisplayVolume() * 100f);
                volumeSeek.setProgress(pct);
                volumeLabel.setText(pct + "%");
            }
        } else {
            subtitleView.setText(Tr.t("Escuchando en este dispositivo"));
            subtitleView.setTextColor(textSecondary);
            volumeBox.setVisibility(View.GONE);
        }

        List<DeviceConnectManager.DeviceState> devices = connect.getAvailableDevices();
        String activeTargetId = remote != null ? remote.id : connect.getDeviceId();
        StringBuilder sig = new StringBuilder(activeTargetId).append('|').append(connect.isSignedIn());
        for (DeviceConnectManager.DeviceState d : devices) {
            sig.append(';').append(d.id).append(':').append(d.name).append(':').append(d.platform)
                    .append(':').append(d.playing).append(':').append(d.track == null ? "" : d.track.title);
        }
        String signature = sig.toString();
        if (signature.equals(lastListSignature)) return;
        lastListSignature = signature;

        listContainer.removeAllViews();
        for (int i = 0; i < devices.size(); i++) {
            DeviceConnectManager.DeviceState device = devices.get(i);
            boolean isSelf = device.id.equals(connect.getDeviceId());
            boolean isSelected = device.id.equals(activeTargetId);

            LinearLayout row = new LinearLayout(activity);
            row.setOrientation(LinearLayout.HORIZONTAL);
            row.setGravity(Gravity.CENTER_VERTICAL);
            row.setPadding(dp(12), dp(11), dp(12), dp(11));

            GradientDrawable rowBg = new GradientDrawable();
            rowBg.setCornerRadius(dp(14));
            if (isSelected) {
                rowBg.setColor(Color.argb(30, Color.red(accent), Color.green(accent), Color.blue(accent)));
                rowBg.setStroke(dp(1), Color.argb(140, Color.red(accent), Color.green(accent), Color.blue(accent)));
            } else {
                rowBg.setColor(cardColor);
            }
            row.setBackground(rowBg);

            // Platform icon circle
            ImageView icon = new ImageView(activity);
            icon.setImageResource(DeviceConnectManager.platformIconRes(device.platform));
            icon.setColorFilter(isSelected ? accent : textPrimary);
            icon.setPadding(dp(8), dp(8), dp(8), dp(8));
            GradientDrawable iconBg = new GradientDrawable();
            iconBg.setShape(GradientDrawable.OVAL);
            iconBg.setColor(isSelected
                    ? Color.argb(42, Color.red(accent), Color.green(accent), Color.blue(accent))
                    : Color.argb(24, Color.red(textPrimary), Color.green(textPrimary), Color.blue(textPrimary)));
            icon.setBackground(iconBg);
            LinearLayout.LayoutParams iconLp = new LinearLayout.LayoutParams(dp(38), dp(38));
            iconLp.setMarginEnd(dp(12));
            row.addView(icon, iconLp);

            // Name & status
            LinearLayout info = new LinearLayout(activity);
            info.setOrientation(LinearLayout.VERTICAL);

            TextView nameView = new TextView(activity);
            nameView.setText(isSelf ? Tr.t("Este dispositivo") + " · " + device.name : device.name);
            nameView.setTextColor(isSelected ? accent : textPrimary);
            nameView.setTextSize(14);
            nameView.setTypeface(null, Typeface.BOLD);
            nameView.setSingleLine(true);
            nameView.setEllipsize(android.text.TextUtils.TruncateAt.END);
            info.addView(nameView);

            String platformTag = DeviceConnectManager.platformLabel(device.platform);
            String stateText;
            if (device.playing && device.track != null && !device.track.title.isEmpty()) {
                stateText = platformTag + " · " + Tr.t("Reproduciendo") + " · " + device.track.title;
            } else if (device.track != null && !device.track.title.isEmpty()) {
                stateText = platformTag + " · " + Tr.t("En pausa") + " · " + device.track.title;
            } else {
                stateText = platformTag + " · " + Tr.t("Disponible");
            }
            TextView detailView = new TextView(activity);
            detailView.setText(stateText);
            detailView.setTextColor(isSelected ? textPrimary : textSecondary);
            detailView.setTextSize(12);
            detailView.setSingleLine(true);
            detailView.setEllipsize(android.text.TextUtils.TruncateAt.END);
            info.addView(detailView);

            row.addView(info, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

            // Right compact badge
            if (isSelected) {
                TextView badge = new TextView(activity);
                badge.setText(device.playing ? "● " + Tr.t("Activo") : Tr.t("Activo"));
                badge.setTextColor(accent);
                badge.setTextSize(11);
                badge.setTypeface(null, Typeface.BOLD);
                badge.setPadding(dp(8), dp(3), dp(2), dp(3));
                row.addView(badge);
            } else {
                TextView action = new TextView(activity);
                action.setText(isSelf ? Tr.t("Escuchar aquí") : Tr.t("Cambiar"));
                action.setTextColor(textSecondary);
                action.setTextSize(11);
                action.setTypeface(null, Typeface.BOLD);
                action.setPadding(dp(10), dp(5), dp(10), dp(5));
                GradientDrawable pillBg = new GradientDrawable();
                pillBg.setCornerRadius(dp(99));
                pillBg.setColor(Color.argb(24, Color.red(textPrimary), Color.green(textPrimary), Color.blue(textPrimary)));
                action.setBackground(pillBg);
                row.addView(action);
            }

            row.setOnClickListener(v -> {
                if (!isSelected) {
                    connect.selectDevice(device.id);
                }
                if (dialog != null) dialog.dismiss();
            });

            LinearLayout.LayoutParams rowLp = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            if (i > 0) rowLp.topMargin = dp(8);
            listContainer.addView(row, rowLp);
        }

        if (connect.getOtherOnlineCount() == 0) {
            TextView hint = new TextView(activity);
            hint.setText(connect.isSignedIn()
                    ? Tr.t("Abre MusicBox en tu computador o en la Web con tu cuenta para controlar o pasar la música al instante.")
                    : Tr.t("Inicia sesión para conectar y controlar MusicBox entre tus dispositivos."));
            hint.setTextColor(textMuted);
            hint.setTextSize(12);
            hint.setPadding(dp(4), dp(12), dp(4), dp(2));
            listContainer.addView(hint);
        }
    }

    @Override public void onConnectStateChanged() {
        render();
    }

    @Override public void onConnectMessage(String message) {
        if (activity != null && !activity.isFinishing() && message != null && !message.isEmpty()) {
            Toast.makeText(activity, message, Toast.LENGTH_SHORT).show();
        }
    }
}
