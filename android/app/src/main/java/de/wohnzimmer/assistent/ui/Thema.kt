package de.wohnzimmer.assistent.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

/** Farben wie im Mockup (docs/android/mockup.png): Tannengrün, Bernstein, warmes Papier. */
object Farben {
    val Gruen = Color(0xFF2F5D56)
    val GruenHell = Color(0xFFDCE9E5)
    val Bernstein = Color(0xFFE0953A)
    val BernsteinHell = Color(0xFFFBE9D2)
    val Papier = Color(0xFFFBF8F3)
    val Papier2 = Color(0xFFF1EBE1)
    val Linie = Color(0xFFE3DCCF)
    val Tinte = Color(0xFF1C2725)
    val Tinte2 = Color(0xFF56625F)
    val Tinte3 = Color(0xFF8A938F)
    /** Gedecktes Rot für den Offline-Balken (nicht zu knallig). */
    val Offline = Color(0xFFB85C55)
}

private val hell = lightColorScheme(
    // Farben der Webseite (assistent/web/seite.html): --bg, --karte, --text, --leise, --linie, --akzent, --warn
    primary = Color(0xFF2F6F5E), onPrimary = Color.White,
    primaryContainer = Color(0xFFE4F0EC), onPrimaryContainer = Color(0xFF1D1C1A),
    secondary = Color(0xFFB8860B), onSecondary = Color.White,
    secondaryContainer = Color(0xFFF7E6DE), onSecondaryContainer = Color(0xFF5E2A12),
    background = Color(0xFFF4F2EE), onBackground = Color(0xFF1D1C1A),
    surface = Color(0xFFF4F2EE), onSurface = Color(0xFF1D1C1A),
    surfaceVariant = Color(0xFFE3DFD7), onSurfaceVariant = Color(0xFF6B6760),
    surfaceContainer = Color(0xFFFFFFFF), surfaceContainerLow = Color(0xFFFFFFFF), surfaceContainerHigh = Color(0xFFFFFFFF),
    outline = Color(0xFF6B6760), outlineVariant = Color(0xFFE3DFD7),
    error = Color(0xFFB5522B), onError = Color.White,
    errorContainer = Color(0xFFF7E6DE), onErrorContainer = Color(0xFF5E2A12),
)

private val dunkel = darkColorScheme(
    primary = Color(0xFF8CC7B9), onPrimary = Color(0xFF0F2B26),
    primaryContainer = Color(0xFF244A44), onPrimaryContainer = Color(0xFFDCE9E5),
    secondary = Color(0xFFF0B46B), onSecondary = Color(0xFF3D2604),
    secondaryContainer = Color(0xFF5A3D18), onSecondaryContainer = Farben.BernsteinHell,
    background = Color(0xFF151614), onBackground = Color(0xFFECEBE7),
    surface = Color(0xFF151614), onSurface = Color(0xFFECEBE7),
    surfaceVariant = Color(0xFF26302D), onSurfaceVariant = Color(0xFFB4BDB9),
    surfaceContainer = Color(0xFF1F211E), surfaceContainerLow = Color(0xFF1F211E), surfaceContainerHigh = Color(0xFF262925),
    outline = Color(0xFF7D8682), outlineVariant = Color(0xFF30332E),
    error = Color(0xFFE08A82), onError = Color(0xFF3A0F0B),
    errorContainer = Color(0xFF4A2420), onErrorContainer = Color(0xFFF6E4E1),
)

@Composable
fun WohnzimmerThema(nacht: Boolean = true, inhalt: @Composable () -> Unit) {
    MaterialTheme(colorScheme = if (nacht) dunkel else hell, content = inhalt)
}
