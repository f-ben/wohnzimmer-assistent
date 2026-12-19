package de.wohnzimmer.assistent.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.google.mlkit.vision.barcode.common.Barcode
import com.google.mlkit.vision.codescanner.GmsBarcodeScannerOptions
import com.google.mlkit.vision.codescanner.GmsBarcodeScanning
import de.wohnzimmer.assistent.AppModell

@Composable
fun KoppelnBildschirm(modell: AppModell) {
    val z by modell.koppeln.collectAsStateWithLifecycle()
    val context = LocalContext.current

    fun scannen() {
        val optionen = GmsBarcodeScannerOptions.Builder().setBarcodeFormats(Barcode.FORMAT_QR_CODE).build()
        GmsBarcodeScanning.getClient(context, optionen).startScan()
            .addOnSuccessListener { code -> code.rawValue?.let(modell::kopplungslink) }
            .addOnFailureListener {
                modell.koppelnMeldung("QR-Scanner nicht verfügbar – Adresse und Code bitte eintippen.")
            }
    }

    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        Column(
            Modifier.safeDrawingPadding().imePadding().verticalScroll(rememberScrollState()).padding(24.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            Text("Mit dem Wohnzimmer koppeln", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
            Text(
                "1. Im Webinterface des Pi: System → Handy-App → „Handy koppeln“.\n" +
                    "2. Hier den QR-Code scannen – oder Adresse und Code eintippen.\n\n" +
                    "Das Handy muss dafür im Heimnetz sein (oder über WireGuard verbunden).",
                style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Button(onClick = ::scannen, enabled = !z.laeuft, modifier = Modifier.fillMaxWidth().height(52.dp)) {
                Text("QR-Code scannen")
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                HorizontalDivider(Modifier.weight(1f))
                Text("  oder von Hand  ", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.outline)
                HorizontalDivider(Modifier.weight(1f))
            }
            OutlinedTextField(
                value = z.adresse, onValueChange = { modell.koppelnAendern(adresse = it) },
                label = { Text("Adresse des Pi") }, placeholder = { Text("http://192.168.100.20:8080") },
                singleLine = true, modifier = Modifier.fillMaxWidth(),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Next),
            )
            OutlinedTextField(
                value = z.code, onValueChange = { modell.koppelnAendern(code = it) },
                label = { Text("Code (6 Ziffern)") }, singleLine = true, modifier = Modifier.fillMaxWidth(),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword, imeAction = ImeAction.Next),
            )
            OutlinedTextField(
                value = z.geraetename, onValueChange = { modell.koppelnAendern(geraetename = it) },
                label = { Text("Name dieses Handys") }, singleLine = true, modifier = Modifier.fillMaxWidth(),
                supportingText = { Text("So erscheint es im Webinterface.") },
            )
            OutlinedButton(onClick = modell::koppelnStarten, enabled = !z.laeuft, modifier = Modifier.fillMaxWidth().height(52.dp)) {
                if (z.laeuft) CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp) else Text("Koppeln")
            }
            z.fehler?.let { Meldung(it, fehler = true) }
            Spacer(Modifier.height(24.dp))
        }
    }
}

@Composable
fun Meldung(text: String, fehler: Boolean, modifier: Modifier = Modifier) {
    Surface(
        color = if (fehler) MaterialTheme.colorScheme.errorContainer else MaterialTheme.colorScheme.primaryContainer,
        contentColor = if (fehler) MaterialTheme.colorScheme.onErrorContainer else MaterialTheme.colorScheme.onPrimaryContainer,
        shape = MaterialTheme.shapes.medium,
        modifier = modifier.fillMaxWidth(),
    ) {
        Text(text, Modifier.padding(horizontal = 14.dp, vertical = 10.dp), style = MaterialTheme.typography.bodyMedium)
    }
}
