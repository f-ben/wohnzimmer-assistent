package de.wohnzimmer.assistent

import android.content.Context
import android.content.pm.PackageManager
import androidx.core.content.ContextCompat

/**
 * Seit Android 17 brauchen Apps eine eigene Erlaubnis, um Geräte im Heimnetz zu erreichen (Schutz des lokalen
 * Netzes). Ohne sie laufen Verbindungen zum Pi einfach ins Zeitlimit. Auf älteren Android-Versionen gibt es die
 * Erlaubnis nicht – dann ist nichts zu tun.
 */
object LokalesNetz {
    const val RECHT = "android.permission.ACCESS_LOCAL_NETWORK"

    private fun gibtEs(c: Context): Boolean = try {
        c.packageManager.getPermissionInfo(RECHT, 0)
        true
    } catch (e: PackageManager.NameNotFoundException) {
        false
    }

    fun fehlt(c: Context): Boolean = gibtEs(c) && ContextCompat.checkSelfPermission(c, RECHT) != PackageManager.PERMISSION_GRANTED

    // Android fasst die Erlaubnis unter „Geräte in der Nähe“ zusammen
    const val HINWEIS = "Die App darf das Heimnetz nicht erreichen. Bitte in den Android-Einstellungen unter " +
        "Apps → Wohnzimmer → Berechtigungen „Geräte in der Nähe“ erlauben."
}
