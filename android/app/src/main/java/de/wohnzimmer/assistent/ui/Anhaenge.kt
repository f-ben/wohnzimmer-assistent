package de.wohnzimmer.assistent.ui

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.webkit.MimeTypeMap
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil3.compose.AsyncImage
import de.wohnzimmer.assistent.R
import de.wohnzimmer.assistent.daten.Anhang
import de.wohnzimmer.assistent.daten.AnhangSpeicher
import de.wohnzimmer.assistent.daten.Bild

/** Mini-Vorschau eines Anhangs: Bilder als Foto, alles andere als Kachel mit der Endung („.PDF“). */
@Composable
private fun AnhangBild(a: Anhang, speicher: AnhangSpeicher, modifier: Modifier, kachelFarbe: Color, textFarbe: Color, mitName: Boolean = false) {
    if (a.istBild && speicher.vorhanden(a)) {
        AsyncImage(
            model = speicher.datei(a), contentDescription = a.name, contentScale = ContentScale.Crop,
            modifier = modifier.background(MaterialTheme.colorScheme.surfaceVariant),
        )
    } else {
        Box(modifier.background(kachelFarbe), contentAlignment = Alignment.Center) {
            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                Text(a.kachelText, color = textFarbe, fontSize = 13.sp, fontWeight = FontWeight.Bold, letterSpacing = 0.6.sp)
                if (mitName) Text(a.name, color = textFarbe.copy(alpha = 0.75f), fontSize = 10.5.sp, maxLines = 1,
                    overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(horizontal = 8.dp))
            }
        }
    }
}

/**
 * Gewählte, noch nicht gesendete Anhänge über dem Eingabefeld: kleine Vorschau, Antippen entfernt den Anhang.
 * Wird es zu viel, wischt man seitlich.
 */
@Composable
fun AnhangVorschau(anhaenge: List<Anhang>, speicher: AnhangSpeicher, onEntfernen: (Anhang) -> Unit, modifier: Modifier = Modifier) {
    val kachel = MaterialTheme.colorScheme.surfaceVariant
    val schrift = MaterialTheme.colorScheme.onSurfaceVariant
    LazyRow(
        modifier, horizontalArrangement = Arrangement.spacedBy(8.dp),
        contentPadding = PaddingValues(top = 7.dp, end = 7.dp, bottom = 2.dp),
    ) {
        items(anhaenge, key = { it.datei }) { a ->
            Box(Modifier.size(60.dp)) {
                AnhangBild(
                    a, speicher,
                    Modifier.fillMaxSize().clip(RoundedCornerShape(13.dp)).border(1.dp, MaterialTheme.colorScheme.outlineVariant, RoundedCornerShape(13.dp))
                        .clickable(onClickLabel = "Anhang entfernen") { onEntfernen(a) }
                        .semantics { contentDescription = "Anhang ${a.name} entfernen" },
                    kachel, schrift,
                )
                // Nur ein Hinweis, dass Antippen entfernt – getippt wird die ganze Vorschau
                Box(
                    Modifier.align(Alignment.TopEnd).offset(6.dp, (-6).dp).size(20.dp).clip(CircleShape)
                        .background(MaterialTheme.colorScheme.surfaceContainerHigh)
                        .border(1.5.dp, MaterialTheme.colorScheme.surface, CircleShape),
                    contentAlignment = Alignment.Center,
                ) { Icon(painterResource(R.drawable.ic_x), null, Modifier.size(10.dp), tint = MaterialTheme.colorScheme.onSurface) }
            }
        }
    }
}

/**
 * Die Anhänge in meiner Blase: Fotos groß (zwei nebeneinander), Dateien als Kachel mit Endung und Namen. Antippen
 * öffnet die Kopie; ist sie gelöscht („Speicher freigeben“), bleibt nur die blasse Kachel.
 */
@Composable
fun AnhangBlock(anhaenge: List<Anhang>, speicher: AnhangSpeicher, onOeffnen: (Anhang) -> Unit, modifier: Modifier = Modifier) {
    val fotos = anhaenge.filter { it.istBild && speicher.vorhanden(it) }
    val dateien = anhaenge.filterNot { it in fotos }
    val kachel = MaterialTheme.colorScheme.onPrimary.copy(alpha = 0.16f)
    val schrift = MaterialTheme.colorScheme.onPrimary
    Column(modifier, verticalArrangement = Arrangement.spacedBy(4.dp)) {
        fotos.chunked(2).forEach { zeile ->
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                zeile.forEach { a ->
                    AnhangBild(
                        a, speicher,
                        Modifier.weight(1f).aspectRatio(if (fotos.size == 1) 4f / 3f else 1f).clip(RoundedCornerShape(10.dp))
                            .clickable { onOeffnen(a) },
                        kachel, schrift,
                    )
                }
                if (zeile.size == 1 && fotos.size > 1) Spacer(Modifier.weight(1f))
            }
        }
        dateien.chunked(2).forEach { zeile ->
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                zeile.forEach { a ->
                    val da = speicher.vorhanden(a)
                    AnhangBild(
                        a, speicher,
                        Modifier.weight(1f).height(48.dp).clip(RoundedCornerShape(10.dp)).alpha(if (da) 1f else 0.5f)
                            .then(if (da) Modifier.clickable { onOeffnen(a) } else Modifier)
                            .semantics { contentDescription = if (da) "Anhang ${a.name} öffnen" else "Anhang ${a.name}, nicht mehr gespeichert" },
                        kachel, schrift, mitName = true,
                    )
                }
                if (zeile.size == 1 && dateien.size > 1) Spacer(Modifier.weight(1f))
            }
        }
    }
}

/** Die Bilder unter den Anhängen als Bildliste fürs Vollbild (lokale Dateien). */
fun anhangBilder(anhaenge: List<Anhang>, speicher: AnhangSpeicher): List<Bild> =
    anhaenge.filter { it.istBild && speicher.vorhanden(it) }
        .map { Bild(bild = Uri.fromFile(speicher.datei(it)).toString(), titel = it.name) }

/** Eine Datei mit der passenden App öffnen („Öffnen mit …“). Gibt false zurück, wenn es keine solche App gibt. */
fun anhangOeffnen(context: Context, speicher: AnhangSpeicher, a: Anhang): Boolean {
    val typ = a.typ.takeIf { it.isNotBlank() && it != "application/octet-stream" }
        ?: MimeTypeMap.getSingleton().getMimeTypeFromExtension(de.wohnzimmer.assistent.daten.AnhangLogik.endung(a.name)) ?: "*/*"
    val absicht = Intent(Intent.ACTION_VIEW).setDataAndType(speicher.uri(a), typ)
        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
    return try {
        context.startActivity(absicht)
        true
    } catch (e: ActivityNotFoundException) {
        false
    }
}
