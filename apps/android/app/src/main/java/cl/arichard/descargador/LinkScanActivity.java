package cl.arichard.descargador;

import android.content.Intent;
import android.os.Bundle;
import android.os.CancellationSignal;
import android.util.Log;
import android.view.View;
import android.widget.FrameLayout;
import androidx.activity.result.ActivityResultLauncher;
import androidx.annotation.NonNull;
import androidx.core.content.ContextCompat;
import androidx.credentials.Credential;
import androidx.credentials.CredentialManager;
import androidx.credentials.CredentialManagerCallback;
import androidx.credentials.CustomCredential;
import androidx.credentials.GetCredentialRequest;
import androidx.credentials.GetCredentialResponse;
import androidx.credentials.exceptions.GetCredentialCancellationException;
import androidx.credentials.exceptions.GetCredentialException;
import androidx.credentials.exceptions.NoCredentialException;
import com.google.android.libraries.identity.googleid.GetGoogleIdOption;
import com.google.android.libraries.identity.googleid.GoogleIdTokenCredential;
import com.google.android.material.dialog.MaterialAlertDialogBuilder;
import com.google.firebase.auth.FirebaseAuth;
import com.google.firebase.auth.FirebaseUser;
import com.journeyapps.barcodescanner.ScanContract;
import com.journeyapps.barcodescanner.ScanOptions;

import cl.arichard.descargador.util.AppNotice;
import cl.arichard.descargador.util.LinkApproval;
import cl.arichard.descargador.util.Tr;

/**
 * Escanea el código de otro equipo y aprueba su inicio de sesión con la cuenta de Google del teléfono.
 * El equipo que espera recibe su propia sesión; aquí no se comparte ninguna.
 */
public class LinkScanActivity extends AppearanceActivity {
    private View anchor;
    private ActivityResultLauncher<ScanOptions> scanner;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        anchor = new FrameLayout(this);
        setContentView(anchor);
        FirebaseUser user = currentUser();
        if (user == null) {
            AppNotice.error(anchor, Tr.t("Inicia sesión para autorizar otro equipo."));
            leaveSoon(2200);
            return;
        }
        scanner = registerForActivityResult(new ScanContract(), result -> {
            String contents = result.getContents();
            if (contents == null) {
                finish();
                return;
            }
            onScanned(contents);
        });
        if (state == null) {
            String deepLink = deepLinkFrom(getIntent());
            if (!deepLink.isEmpty()) {
                onScanned(deepLink);
            } else {
                startScanner();
            }
        }
    }

    private static String deepLinkFrom(Intent intent) {
        if (intent == null) return "";
        String data = intent.getDataString();
        return data != null && !LinkApproval.codeFrom(data).isEmpty() ? data : "";
    }

    private void startScanner() {
        ScanOptions options = new ScanOptions();
        options.setDesiredBarcodeFormats(ScanOptions.QR_CODE);
        options.setPrompt(Tr.t("Escanea el código que muestra el otro equipo"));
        options.setBeepEnabled(false);
        options.setOrientationLocked(false);
        options.setBarcodeImageEnabled(false);
        scanner.launch(options);
    }

    private void onScanned(String contents) {
        String code = LinkApproval.codeFrom(contents);
        if (code.isEmpty()) {
            AppNotice.error(anchor, Tr.t("Ese código no es de MusicBox."));
            leaveSoon(2000);
            return;
        }
        String targetUrl = LinkApproval.approveUrlFrom(contents);
        new MaterialAlertDialogBuilder(this)
                .setTitle(Tr.t("¿Autorizar el inicio de sesión?"))
                .setMessage(Tr.t("El otro equipo entrará con tu cuenta. Si no fuiste tú, cancela.")
                        + "\n\n" + Tr.t("Código") + ": " + code)
                .setCancelable(false)
                .setNegativeButton(Tr.t("Cancelar"), (dialog, which) -> finish())
                .setPositiveButton(Tr.t("Autorizar"), (dialog, which) -> askGooglePermission(code, targetUrl, true))
                .show();
    }

    /** Pide un permiso de Google recién concedido; es lo único que viaja al otro equipo. */
    private void askGooglePermission(String code, String targetUrl, boolean authorizedOnly) {
        GetGoogleIdOption option = new GetGoogleIdOption.Builder()
                .setFilterByAuthorizedAccounts(authorizedOnly)
                .setServerClientId(getString(R.string.default_web_client_id))
                .setAutoSelectEnabled(authorizedOnly)
                .build();
        GetCredentialRequest request = new GetCredentialRequest.Builder().addCredentialOption(option).build();
        CredentialManager.create(this).getCredentialAsync(this, request, new CancellationSignal(),
                ContextCompat.getMainExecutor(this),
                new CredentialManagerCallback<GetCredentialResponse, GetCredentialException>() {
                    @Override public void onResult(GetCredentialResponse result) {
                        GoogleIdTokenCredential google = tokenFrom(result.getCredential());
                        if (google == null) {
                            AppNotice.error(anchor, Tr.t("Google devolvió una credencial no compatible."));
                            leaveSoon(2400);
                            return;
                        }
                        sendPermission(code, targetUrl, google);
                    }

                    @Override public void onError(@NonNull GetCredentialException error) {
                        if (error instanceof NoCredentialException && authorizedOnly) {
                            // Si Credential Manager no recuerda una cuenta autorizada, muestra el selector completo.
                            askGooglePermission(code, targetUrl, false);
                            return;
                        }
                        if (error instanceof GetCredentialCancellationException) {
                            finish();
                            return;
                        }
                        Log.e("LinkScanActivity", "Google credential error (" + error.getClass().getSimpleName() + "): " + error.getMessage(), error);
                        if (error instanceof NoCredentialException) {
                            AppNotice.error(anchor, Tr.t("No hay una cuenta de Google disponible en este dispositivo."));
                        } else {
                            AppNotice.error(anchor, Tr.t("No se pudo validar la cuenta de Google."));
                        }
                        leaveSoon(2600);
                    }
                });
    }

    private GoogleIdTokenCredential tokenFrom(Credential credential) {
        if (!(credential instanceof CustomCredential)
                || !GoogleIdTokenCredential.TYPE_GOOGLE_ID_TOKEN_CREDENTIAL.equals(credential.getType())) {
            return null;
        }
        try {
            return GoogleIdTokenCredential.createFrom(credential.getData());
        } catch (Exception error) {
            return null;
        }
    }

    private void sendPermission(String code, String targetUrl, GoogleIdTokenCredential google) {
        FirebaseUser user = currentUser();
        String uid = user != null && user.getUid() != null ? user.getUid() : google.getId();
        String email = user != null && user.getEmail() != null ? user.getEmail() : "";
        String name = user != null && user.getDisplayName() != null ? user.getDisplayName() : "";
        String body = LinkApproval.payload(code, google.getIdToken(), uid, email, name);
        AppNotice.info(anchor, Tr.t("Autorizando el otro equipo…"));
        Thread worker = new Thread(() -> {
            String message;
            boolean ok = true;
            try {
                LinkApproval.approve(targetUrl, body, 15000);
                message = Tr.t("Listo, ese equipo ya puede entrar.");
            } catch (LinkApproval.Failure failure) {
                Log.e("LinkScanActivity", "Link approve failed (" + failure.status + "): " + failure.getMessage());
                ok = false;
                message = failure.isExpired()
                        ? Tr.t("El código caducó o ya se usó. Genera uno nuevo en ese equipo.")
                        : Tr.t("No se pudo autorizar. Revisa tu conexión.");
            } catch (Exception error) {
                Log.e("LinkScanActivity", "Link approve error: " + error.getMessage(), error);
                ok = false;
                message = Tr.t("No se pudo autorizar. Revisa tu conexión.");
            }
            final boolean success = ok;
            final String text = message;
            runOnUiThread(() -> {
                if (success) AppNotice.info(anchor, text); else AppNotice.error(anchor, text);
                leaveSoon(1800);
            });
        }, "musicbox-link-approve");
        worker.start();
    }


    /** En compilaciones sin Firebase la cuenta no existe: se trata como si no hubiera sesión. */
    private static FirebaseUser currentUser() {
        try {
            return FirebaseAuth.getInstance().getCurrentUser();
        } catch (IllegalStateException notConfigured) {
            return null;
        }
    }

    private void leaveSoon(long delayMs) {
        anchor.postDelayed(() -> {
            if (!isFinishing() && !isDestroyed()) finish();
        }, delayMs);
    }
}
