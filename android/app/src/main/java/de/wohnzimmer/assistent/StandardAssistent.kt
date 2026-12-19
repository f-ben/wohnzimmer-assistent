package de.wohnzimmer.assistent

import android.app.role.RoleManager
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.os.Build
import android.provider.Settings

/**
 * Die App als „Digitaler Assistent“ des Handys: Ein/Aus-Taste gedrückt halten (bzw. Assistent-Geste) startet sie und
 * sie hört gleich zu. Dafür meldet sich MainActivity für android.intent.action.ASSIST an. Die Rolle lässt sich nicht
 * per Abfrage vergeben – Android verlangt die Auswahl in den Einstellungen, die App öffnet sie nur.
 */
object StandardAssistent {
    /** null: lässt sich auf diesem Android nicht feststellen (vor Android 10). */
    fun istStandard(context: Context): Boolean? {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) return null
        val rollen = context.getSystemService(RoleManager::class.java) ?: return null
        return rollen.isRoleAvailable(RoleManager.ROLE_ASSISTANT) && rollen.isRoleHeld(RoleManager.ROLE_ASSISTANT)
    }

    /** Einstellungen für Standard-Apps öffnen (dort „Digitaler Assistent“ → Wohnzimmer wählen). */
    fun einrichten(context: Context) {
        val ziele = listOf(
            Intent(Settings.ACTION_MANAGE_DEFAULT_APPS_SETTINGS),
            Intent(Settings.ACTION_VOICE_INPUT_SETTINGS),
            Intent(Settings.ACTION_SETTINGS),
        )
        for (ziel in ziele) {
            try {
                context.startActivity(ziel.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                return
            } catch (e: ActivityNotFoundException) {
                // nächste Möglichkeit
            }
        }
    }
}
