package de.wohnzimmer.assistent.netz

import android.content.Context
import android.util.Log
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import de.wohnzimmer.assistent.daten.Abgleich
import de.wohnzimmer.assistent.daten.Api
import de.wohnzimmer.assistent.daten.ApiFehler
import de.wohnzimmer.assistent.daten.Speicher
import java.util.concurrent.TimeUnit

/**
 * Läuft 2 Minuten, nachdem die App in den Hintergrund gegangen ist – auch wenn Android sie inzwischen beendet hat:
 * wartende Änderungen der Einkaufsliste abgleichen, dann den WireGuard-Tunnel ausschalten, aber nur, wenn die App
 * ihn selbst eingeschaltet hat. Kein Dauerdienst, kein Akkuverbrauch.
 */
class Aufraeumen(context: Context, parameter: WorkerParameters) : CoroutineWorker(context, parameter) {
    override suspend fun doWork(): Result {
        val speicher = Speicher(applicationContext)
        speicher.verbindungJetzt()?.let { v ->
            try {
                Abgleich.ausfuehren(Api(v.adresse, v.schluessel), speicher)
            } catch (e: ApiFehler) {
                Log.i(NAME, "Abgleich im Hintergrund nicht möglich: ${e.message}")   // bleibt in der Warteschlange
            }
        }
        if (speicher.tunnelVonApp()) {
            WireGuard(applicationContext).schalten(false, speicher.vorliebenJetzt().tunnel)
            speicher.tunnelVonAppSetzen(false)
        }
        return Result.success()
    }

    companion object {
        private const val NAME = "aufraeumen"
        const val NACH_MIN = 2L

        fun planen(context: Context) {
            WorkManager.getInstance(context).enqueueUniqueWork(
                NAME, ExistingWorkPolicy.REPLACE,
                OneTimeWorkRequestBuilder<Aufraeumen>().setInitialDelay(NACH_MIN, TimeUnit.MINUTES).build(),
            )
        }

        fun streichen(context: Context) {
            WorkManager.getInstance(context).cancelUniqueWork(NAME)
        }
    }
}
