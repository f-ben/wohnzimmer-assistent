package de.wohnzimmer.assistent.netz

import android.content.Context
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import de.wohnzimmer.assistent.daten.Abgleich
import de.wohnzimmer.assistent.daten.Api
import de.wohnzimmer.assistent.daten.ApiFehler
import de.wohnzimmer.assistent.daten.Speicher
import de.wohnzimmer.assistent.widget.EinkaufWidget
import java.util.concurrent.TimeUnit

/**
 * Abgehaktes aus dem Widget an den Pi schicken, sobald Netz da ist. Ist der Pi nicht erreichbar (unterwegs), wird es
 * mit wachsenden Abständen erneut versucht – spätestens die App gleicht beim nächsten Öffnen ab.
 */
class Abgleichen(context: Context, parameter: WorkerParameters) : CoroutineWorker(context, parameter) {
    override suspend fun doWork(): Result {
        val speicher = Speicher(applicationContext)
        val v = speicher.verbindungJetzt() ?: return Result.success()
        return try {
            Abgleich.ausfuehren(Api(v.adresse, v.schluessel), speicher)
            EinkaufWidget.aktualisieren(applicationContext)
            Result.success()
        } catch (e: ApiFehler.NichtErreichbar) {
            if (runAttemptCount < MAX_VERSUCHE) Result.retry() else Result.success()
        } catch (e: ApiFehler) {
            Result.success()    // nicht gekoppelt o. Ä. – erneut versuchen hilft nicht
        }
    }

    companion object {
        private const val NAME = "abgleichen"
        private const val MAX_VERSUCHE = 8

        fun planen(context: Context) {
            WorkManager.getInstance(context).enqueueUniqueWork(
                NAME, ExistingWorkPolicy.REPLACE,
                OneTimeWorkRequestBuilder<Abgleichen>()
                    .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                    .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 30, TimeUnit.SECONDS)
                    .build(),
            )
        }
    }
}
