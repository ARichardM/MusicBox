package cl.arichard.descargador;

import static org.junit.Assert.assertTrue;

import android.content.Context;
import android.content.Intent;
import androidx.test.core.app.ActivityScenario;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;

import org.junit.Test;
import org.junit.runner.RunWith;

/**
 * El escáner existe en el manifiesto y se cierra solo cuando no hay cuenta con la que aprobar.
 * El envío del permiso se prueba en las pruebas de JVM con un servidor local.
 */
@RunWith(AndroidJUnit4.class)
public class LinkApprovalDeviceTest {
    @Test public void the_scanner_opens_without_an_account_and_closes_itself() throws Exception {
        Context context = InstrumentationRegistry.getInstrumentation().getTargetContext();
        Intent intent = new Intent(context, LinkScanActivity.class)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK);
        try (ActivityScenario<LinkScanActivity> scenario = ActivityScenario.launch(intent)) {
            long deadline = System.currentTimeMillis() + 6000;
            while (System.currentTimeMillis() < deadline
                    && scenario.getState() != androidx.lifecycle.Lifecycle.State.DESTROYED) {
                Thread.sleep(120);
            }
            assertTrue("Sin cuenta, el escáner se cierra solo",
                    scenario.getState() == androidx.lifecycle.Lifecycle.State.DESTROYED);
        }
    }
}
