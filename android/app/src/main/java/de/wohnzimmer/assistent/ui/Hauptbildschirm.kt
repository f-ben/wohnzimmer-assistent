package de.wohnzimmer.assistent.ui

import androidx.annotation.DrawableRes
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import de.wohnzimmer.assistent.AppModell
import de.wohnzimmer.assistent.R
import de.wohnzimmer.assistent.Ziel
import de.wohnzimmer.assistent.daten.Netz
import de.wohnzimmer.assistent.sprache.Spracheingabe
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import de.wohnzimmer.assistent.daten.Verbindung

enum class Reiter(val titel: String, @param:DrawableRes val symbol: Int) {
    Unterhaltung("Unterhaltung", R.drawable.ic_unterhaltung),
    Musik("Musik", R.drawable.ic_noten),
    Befehle("Befehle", R.drawable.ic_befehle),
    Einkauf("Einkauf", R.drawable.ic_einkauf),
    Einstellungen("Einstellungen", R.drawable.ic_einstellungen),
}

@Composable
fun Hauptbildschirm(verbindung: Verbindung, modell: AppModell) {
    var reiter by rememberSaveable { mutableStateOf(Reiter.Unterhaltung) }
    val netz by modell.netz.collectAsStateWithLifecycle()
    val einkaufZeigen by modell.einkaufZeigen.collectAsStateWithLifecycle()
    androidx.compose.runtime.LaunchedEffect(einkaufZeigen) { if (einkaufZeigen > 0) reiter = Reiter.Einkauf }
    val befehleZeigen by modell.befehleZeigen.collectAsStateWithLifecycle()
    androidx.compose.runtime.LaunchedEffect(befehleZeigen) { if (befehleZeigen > 0) reiter = Reiter.Befehle }
    val unterhaltungZeigen by modell.unterhaltungZeigen.collectAsStateWithLifecycle()
    androidx.compose.runtime.LaunchedEffect(unterhaltungZeigen) { if (unterhaltungZeigen > 0) reiter = Reiter.Unterhaltung }
    Scaffold(
        bottomBar = {
            NavigationBar(containerColor = MaterialTheme.colorScheme.surfaceContainer) {
                Reiter.entries.forEach { r ->
                    NavigationBarItem(
                        selected = r == reiter, onClick = { reiter = r },
                        icon = { Icon(painterResource(r.symbol), contentDescription = null) },
                        label = { Text(r.titel, maxLines = 1) },
                        colors = NavigationBarItemDefaults.colors(
                            selectedIconColor = MaterialTheme.colorScheme.primary,
                            selectedTextColor = MaterialTheme.colorScheme.onSurface,
                            indicatorColor = MaterialTheme.colorScheme.primaryContainer,
                        ),
                    )
                }
            }
        },
    ) { innen ->
        // Tastatur schiebt die Eingabe nach oben, ohne die Navigationsleiste doppelt zu zählen
        Column(Modifier.padding(innen).consumeWindowInsets(innen).imePadding().fillMaxSize()) {
          if (netz.offline) OfflineBalken(verbindet = netz.netz == Netz.VERBINDET, onTipp = modell::verbindungPruefen)
          Box(Modifier.weight(1f).fillMaxWidth()) {
            when (reiter) {
                Reiter.Einkauf -> {
                    val z by modell.einkauf.collectAsStateWithLifecycle()
                    val u by modell.unterhaltung.collectAsStateWithLifecycle()
                    val mikro = mitMikrofon { modell.zuhoeren(Ziel.EINKAUF) }
                    val v by modell.vorlieben.collectAsStateWithLifecycle()
                    EinkaufBildschirm(
                        z, hoert = u.hoert, zwischentext = u.zwischentext,
                        mikroGeht = !(netz.offline && v.spracheingabe == Spracheingabe.REMOTE), offline = netz.offline,
                        onLaden = modell::einkaufLaden, onEingabe = modell::einkaufEingabe, onHinzufuegen = modell::hinzufuegen,
                        onAbhaken = modell::abhaken, onZuruecklegen = modell::zuruecklegen,
                        onLoeschen = modell::loeschen, onHinweisWeg = modell::hinweisWeg,
                        onMikro = { if (u.hoert) modell.zuhoerenBeenden() else mikro() },
                    )
                }
                Reiter.Musik -> MusikBildschirm(verbindung, offline = netz.offline)
                Reiter.Einstellungen -> EinstellungenBildschirm(verbindung, modell)
                Reiter.Unterhaltung -> UnterhaltungBildschirm(modell)
                Reiter.Befehle -> BefehleBildschirm(modell)
            }
          }
        }
    }
}
