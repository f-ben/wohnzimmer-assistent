package de.wohnzimmer.assistent.timer

import android.Manifest
import android.app.AlarmManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.media.AudioAttributes
import android.media.RingtoneManager
import android.os.Build
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import de.wohnzimmer.assistent.MainActivity
import de.wohnzimmer.assistent.R
import de.wohnzimmer.assistent.daten.FrageEreignis
import de.wohnzimmer.assistent.daten.HandyTimer
import de.wohnzimmer.assistent.daten.Speicher
import de.wohnzimmer.assistent.daten.TimerAnPi
import de.wohnzimmer.assistent.daten.TimerLogik
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch

/**
 * Timer auf dem Handy (Punkt 10): Wecker über den AlarmManager (setAlarmClock – exakt, auch im Ruhemodus, Uhr-Symbol
 * in der Statusleiste), solange er läuft eine Benachrichtigung mit Countdown und „Löschen“, beim Ablauf eine
 * Benachrichtigung mit Weckton, die sich wiederholt (FLAG_INSISTENT), bis „Stopp“ gedrückt wird oder die Klingeldauer
 * aus dem Webinterface um ist.
 *
 * Warum nicht die Uhr-App von Android? Stellen ginge (AlarmClock.ACTION_SET_TIMER), aber Android bietet keinen Weg,
 * einen laufenden Timer dort wieder zu löschen – „10-Minuten-Timer löschen“ wäre so nicht möglich.
 */
object TimerWecker {
    private const val KANAL_LAEUFT = "timer_laeuft"
    private const val KANAL_KLINGELT = "timer_klingelt"
    const val ABGELAUFEN = "de.wohnzimmer.assistent.TIMER_ABGELAUFEN"
    const val STOPP = "de.wohnzimmer.assistent.TIMER_STOPP"
    const val LOESCHEN = "de.wohnzimmer.assistent.TIMER_LOESCHEN"
    const val ID = "id"

    /** Für die Frage an den Pi: laufende Timer dieses Handys. */
    suspend fun fuerPi(context: Context): List<TimerAnPi> =
        TimerLogik.fuerPi(Speicher(context).handyTimer(), System.currentTimeMillis())

    /** Ereignis „timer“ vom Pi ausführen: stellen bzw. löschen. */
    suspend fun anwenden(context: Context, e: FrageEreignis.Timer) {
        var ergebnis: TimerLogik.Ergebnis? = null
        Speicher(context).handyTimerAendern { liste ->
            TimerLogik.anwenden(liste, e, System.currentTimeMillis()).also { ergebnis = it }.liste
        }
        val r = ergebnis ?: return
        r.weg.forEach { abbrechen(context, it.id) }
        r.neu?.let { stellen(context, it) }
    }

    /** Timer per Knopf „Löschen“ in der Benachrichtigung entfernen. */
    suspend fun loeschen(context: Context, id: String) {
        Speicher(context).handyTimerAendern { l -> l.filter { it.id != id } }
        abbrechen(context, id)
    }

    /** Nach einem Neustart des Handys: Wecker sind dann weg, die Timer stehen noch im Speicher. */
    suspend fun neuPlanen(context: Context) {
        val jetzt = System.currentTimeMillis()
        val liste = Speicher(context).handyTimerAendern { TimerLogik.aktive(it, jetzt) }
        liste.forEach { stellen(context, it) }
    }

    /** Wecker abgelaufen: aus der Liste nehmen und klingeln. */
    suspend fun abgelaufen(context: Context, id: String) {
        var timer: HandyTimer? = null
        Speicher(context).handyTimerAendern { l -> timer = l.firstOrNull { it.id == id }; l.filter { it.id != id } }
        val t = timer ?: return
        nm(context).cancel(nummer(t.id, laeuft = true))
        klingeln(context, t)
    }

    fun stopp(context: Context, id: String) = nm(context).cancel(nummer(id, laeuft = false))

    private fun stellen(context: Context, t: HandyTimer) {
        val am = context.getSystemService(AlarmManager::class.java)
        val wecken = absicht(context, ABGELAUFEN, t.id)
        try {
            val zeigen = PendingIntent.getActivity(
                context, 0, Intent(context, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
            )
            am.setAlarmClock(AlarmManager.AlarmClockInfo(t.ende, zeigen), wecken)
        } catch (e: SecurityException) {
            // Exakte Wecker nicht erlaubt (sollte mit USE_EXACT_ALARM nicht vorkommen): ungefähr reicht notfalls
            Log.w("Timer", "Exakter Wecker nicht erlaubt – Timer kann etwas später klingeln", e)
            am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, t.ende, wecken)
        }
        kanaele(context)
        if (darfMelden(context)) {
            val n = NotificationCompat.Builder(context, KANAL_LAEUFT)
                .setSmallIcon(R.drawable.ic_timer)
                .setContentTitle(t.name)
                .setContentText("Timer · ${TimerLogik.dauerText(t.dauerS)}")
                .setWhen(t.ende).setShowWhen(true).setUsesChronometer(true).setChronometerCountDown(true)
                .setOngoing(true).setOnlyAlertOnce(true).setCategory(NotificationCompat.CATEGORY_STOPWATCH)
                .addAction(0, "Löschen", absicht(context, LOESCHEN, t.id))
                .setContentIntent(appOeffnen(context))
                .build()
            nm(context).notify(nummer(t.id, laeuft = true), n)
        }
        Log.i("Timer", "Gestellt: ${t.name} (${t.dauerS} s)")
    }

    private fun abbrechen(context: Context, id: String) {
        context.getSystemService(AlarmManager::class.java).cancel(absicht(context, ABGELAUFEN, id))
        nm(context).cancel(nummer(id, laeuft = true))
        nm(context).cancel(nummer(id, laeuft = false))
        Log.i("Timer", "Gelöscht: $id")
    }

    private fun klingeln(context: Context, t: HandyTimer) {
        kanaele(context)
        if (!darfMelden(context)) {
            Log.w("Timer", "Benachrichtigungen nicht erlaubt – Timer ${t.name} klingelt nicht")
            return
        }
        val n = NotificationCompat.Builder(context, KANAL_KLINGELT)
            .setSmallIcon(R.drawable.ic_timer)
            .setContentTitle("${t.name} ist abgelaufen")
            .setContentText(t.nachricht.ifBlank { "Timer · ${TimerLogik.dauerText(t.dauerS)}" })
            .setPriority(NotificationCompat.PRIORITY_MAX).setCategory(NotificationCompat.CATEGORY_ALARM)
            .setTimeoutAfter(t.klingelnS * 1000L)     // Klingeldauer aus dem Webinterface
            .setAutoCancel(true)
            .addAction(0, "Stopp", absicht(context, STOPP, t.id))
            .setDeleteIntent(absicht(context, STOPP, t.id))
            .setContentIntent(appOeffnen(context))
            .build()
        n.flags = n.flags or Notification.FLAG_INSISTENT          // Weckton wiederholt sich bis Stopp
        nm(context).notify(nummer(t.id, laeuft = false), n)
        Log.i("Timer", "Abgelaufen: ${t.name}, klingelt bis zu ${t.klingelnS} s")
    }

    private fun kanaele(context: Context) {
        val nm = nm(context)
        if (nm.getNotificationChannel(KANAL_LAEUFT) == null) {
            nm.createNotificationChannel(NotificationChannel(KANAL_LAEUFT, "Laufende Timer", NotificationManager.IMPORTANCE_LOW))
        }
        if (nm.getNotificationChannel(KANAL_KLINGELT) == null) {
            nm.createNotificationChannel(
                NotificationChannel(KANAL_KLINGELT, "Abgelaufene Timer", NotificationManager.IMPORTANCE_HIGH).apply {
                    setSound(
                        RingtoneManager.getDefaultUri(RingtoneManager.TYPE_ALARM)
                            ?: RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION),
                        AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ALARM)
                            .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build(),
                    )
                    enableVibration(true)
                },
            )
        }
    }

    fun darfMelden(context: Context): Boolean =
        Build.VERSION.SDK_INT < 33 ||
            ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED

    private fun nm(context: Context) = context.getSystemService(NotificationManager::class.java)

    /** Eigene Nummer je Timer: gerade = läuft, ungerade = klingelt. */
    private fun nummer(id: String, laeuft: Boolean) = (id.hashCode() and 0x3fffffff) * 2 + if (laeuft) 0 else 1

    private fun absicht(context: Context, aktion: String, id: String): PendingIntent = PendingIntent.getBroadcast(
        context, (aktion + id).hashCode(),
        Intent(context, TimerEmpfaenger::class.java).setAction(aktion).putExtra(ID, id),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
    )

    private fun appOeffnen(context: Context): PendingIntent = PendingIntent.getActivity(
        context, 1, Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
    )
}

/** Wecker abgelaufen, „Stopp“, „Löschen“ und Neustart des Handys. */
class TimerEmpfaenger : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val id = intent.getStringExtra(TimerWecker.ID).orEmpty()
        val fertig = goAsync()
        CoroutineScope(SupervisorJob() + Dispatchers.Default).launch {
            try {
                when (intent.action) {
                    TimerWecker.ABGELAUFEN -> TimerWecker.abgelaufen(context, id)
                    TimerWecker.STOPP -> TimerWecker.stopp(context, id)
                    TimerWecker.LOESCHEN -> TimerWecker.loeschen(context, id)
                    Intent.ACTION_BOOT_COMPLETED, Intent.ACTION_MY_PACKAGE_REPLACED -> TimerWecker.neuPlanen(context)
                }
            } finally {
                fertig.finish()
            }
        }
    }
}
