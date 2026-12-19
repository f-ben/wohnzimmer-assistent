package de.wohnzimmer.assistent.netz

import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.util.Log
import androidx.core.content.ContextCompat

/**
 * Steuert die offizielle WireGuard-App (com.wireguard.android) per Broadcast – so, wie sie es selbst anbietet:
 * Aktionen SET_TUNNEL_UP/SET_TUNNEL_DOWN mit Extra „tunnel“, Empfänger verlangt CONTROL_TUNNELS.
 * In der WireGuard-App muss außerdem die Fernsteuerung durch Apps erlaubt sein – sonst ignoriert sie den Befehl still.
 */
class WireGuard(private val context: Context) {
    companion object {
        const val PAKET = "com.wireguard.android"
        const val RECHT = "com.wireguard.android.permission.CONTROL_TUNNELS"
        private const val AN = "com.wireguard.android.action.SET_TUNNEL_UP"
        private const val AUS = "com.wireguard.android.action.SET_TUNNEL_DOWN"
    }

    fun installiert(): Boolean = try {
        context.packageManager.getPackageInfo(PAKET, 0)
        true
    } catch (e: PackageManager.NameNotFoundException) {
        false
    }

    fun darf(): Boolean = installiert() &&
        ContextCompat.checkSelfPermission(context, RECHT) == PackageManager.PERMISSION_GRANTED

    /** Tunnel schalten; false, wenn es gar nicht ging (App fehlt oder Erlaubnis fehlt). */
    fun schalten(an: Boolean, tunnel: String): Boolean {
        if (!darf() || tunnel.isBlank()) {
            Log.i("WireGuard", "Tunnel nicht geschaltet: " + if (!installiert()) "App fehlt" else if (tunnel.isBlank()) "kein Name" else "keine Erlaubnis")
            return false
        }
        Log.i("WireGuard", "Tunnel „${tunnel.trim()}“ " + if (an) "ein" else "aus")
        context.sendBroadcast(Intent(if (an) AN else AUS).setPackage(PAKET).putExtra("tunnel", tunnel.trim()))
        return true
    }

    /** WireGuard-App öffnen (z. B. um den Tunnel von Hand zu starten). */
    fun oeffnen(): Boolean {
        val start = context.packageManager.getLaunchIntentForPackage(PAKET) ?: return false
        context.startActivity(start.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        return true
    }
}
