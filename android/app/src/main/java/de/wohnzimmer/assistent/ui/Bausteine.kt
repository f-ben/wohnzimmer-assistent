package de.wohnzimmer.assistent.ui

import android.Manifest
import android.content.pm.PackageManager
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.annotation.DrawableRes
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import de.wohnzimmer.assistent.R

/** Kopf wie im Mockup: großer Titel, Unterzeile (optional mit Punkt), runder Knopf rechts. */
@Composable
fun Kopf(
    titel: String,
    unterzeile: String,
    punkt: Color? = null,
    @DrawableRes knopf: Int? = null,
    knopfText: String = "",
    onKnopf: () -> Unit = {},
    unterzeileFarbe: Color = MaterialTheme.colorScheme.onSurfaceVariant,
    /** Rot hervorgehobener Zusatz hinter der Unterzeile, z. B. „2 Änderungen warten“. */
    zusatz: String? = null,
) {
    Row(Modifier.fillMaxWidth().padding(start = 20.dp, end = 20.dp, top = 10.dp, bottom = 12.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(titel, fontSize = 22.sp, fontWeight = FontWeight.Bold, letterSpacing = (-0.2).sp)
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                punkt?.let { Box(Modifier.size(8.dp).clip(CircleShape).background(it)) }
                Text(unterzeile, fontSize = 12.5.sp, color = unterzeileFarbe)
                zusatz?.let { Text("· $it", fontSize = 12.5.sp, color = Color(0xFFA24F48), fontWeight = FontWeight.SemiBold) }
            }
        }
        if (knopf != null) {
            Box(
                Modifier.size(38.dp).clip(CircleShape).background(MaterialTheme.colorScheme.surfaceVariant).clickable(onClick = onKnopf),
                contentAlignment = Alignment.Center,
            ) {
                Icon(painterResource(knopf), knopfText, Modifier.size(19.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }
}

/** Abgerundetes Kästchen wie im Mockup (statt des eckigen Material-Häkchens). */
@Composable
fun Kaestchen(an: Boolean) {
    val form = RoundedCornerShape(7.dp)
    if (an) {
        Box(Modifier.size(22.dp).clip(form).background(MaterialTheme.colorScheme.primary), contentAlignment = Alignment.Center) {
            Icon(painterResource(R.drawable.ic_haken), null, Modifier.size(14.dp), tint = MaterialTheme.colorScheme.onPrimary)
        }
    } else {
        Box(Modifier.size(22.dp).border(2.dp, Color(0xFFB9C4C0), form))
    }
}

/** Mikrofon-Berechtigung einholen und danach [los] ausführen. */
@Composable
fun mitMikrofon(los: () -> Unit): () -> Unit {
    val context = LocalContext.current
    val fragen = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { erlaubt -> if (erlaubt) los() }
    return {
        if (ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) los()
        else fragen.launch(Manifest.permission.RECORD_AUDIO)
    }
}


/** Gedeckt roter Balken über allen Bildschirmen (Plan: „OFFLINE MODUS“). Antippen = sofort neu verbinden. */
@Composable
fun OfflineBalken(verbindet: Boolean, onTipp: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().height(30.dp).background(Farben.Offline).clickable(enabled = !verbindet, onClick = onTipp),
        horizontalArrangement = Arrangement.Center, verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(painterResource(R.drawable.ic_offline), null, Modifier.size(15.dp), tint = Color.White)
        Text(
            if (verbindet) "  VERBINDE …" else "  OFFLINE MODUS",
            color = Color.White, fontSize = 12.5.sp, fontWeight = FontWeight.Bold, letterSpacing = 1.6.sp,
        )
    }
}

/** Rötliche Hinweiskarte für den Offline-Modus, optional mit Knopf. */
@Composable
fun OfflineKarte(titel: String?, text: String, knopf: String? = null, knopfKlein: String? = null, onKnopf: () -> Unit = {}) {
    Column(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(Color(0xFFF6E4E1))
            .border(1.dp, Color(0xFFE8C9C4), RoundedCornerShape(16.dp)).padding(horizontal = 14.dp, vertical = 12.dp),
    ) {
        titel?.let { Text(it, color = Color(0xFF8F443D), fontWeight = FontWeight.Bold, fontSize = 14.sp) }
        Text(text, color = Color(0xFF6D3A35), fontSize = 13.sp, lineHeight = 18.sp, modifier = Modifier.padding(top = if (titel != null) 3.dp else 0.dp))
        knopf?.let {
            Row(
                Modifier.padding(top = 9.dp).clip(RoundedCornerShape(18.dp)).background(Color.White)
                    .border(1.dp, Color(0xFFD9B2AC), RoundedCornerShape(18.dp)).clickable(onClick = onKnopf)
                    .padding(horizontal = 13.dp, vertical = 7.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(it, color = Color(0xFF8F443D), fontWeight = FontWeight.SemiBold, fontSize = 12.5.sp)
                knopfKlein?.let { k -> Text(" · $k", color = Color(0xFFA26A63), fontSize = 12.5.sp) }
            }
        }
    }
}

/** Sekunden bis [zeitpunkt] (System-Millisekunden), jede Sekunde neu – für „automatisch in 24 s“. */
@Composable
fun restSekunden(zeitpunkt: Long): Int {
    var jetzt by androidx.compose.runtime.remember { androidx.compose.runtime.mutableLongStateOf(System.currentTimeMillis()) }
    androidx.compose.runtime.LaunchedEffect(zeitpunkt) {
        while (true) {
            jetzt = System.currentTimeMillis()
            kotlinx.coroutines.delay(1_000)
        }
    }
    return ((zeitpunkt - jetzt + 999) / 1000).toInt().coerceAtLeast(0)
}
