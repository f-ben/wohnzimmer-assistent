package de.wohnzimmer.assistent.ui

import android.annotation.SuppressLint
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.view.View
import android.view.ViewGroup
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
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
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import coil3.compose.SubcomposeAsyncImage
import de.wohnzimmer.assistent.R
import de.wohnzimmer.assistent.daten.Video

/**
 * Videos unter der Antwort: Vorschaubild mit Abspiel-Knopf, Titel, Quelle und Länge. YouTube, Vimeo und
 * Dailymotion spielen in einem Player-Fenster in der App; Mediatheken öffnen die Seite (oder die Mediathek-App).
 */
@Composable
fun VideoKarten(videos: List<Video>, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    var spielt by remember { mutableStateOf<Video?>(null) }
    Column(modifier, verticalArrangement = Arrangement.spacedBy(8.dp)) {
        videos.forEach { v -> VideoKarte(v) { if (v.player != null) spielt = v else extern(context, v.url) } }
    }
    spielt?.let { VideoPlayer(it) { spielt = null } }
}

@Composable
private fun VideoKarte(v: Video, onTippen: () -> Unit) {
    val form = RoundedCornerShape(13.dp)
    Column(
        Modifier.fillMaxWidth().clip(form).background(MaterialTheme.colorScheme.surfaceVariant).clickable(onClick = onTippen),
    ) {
        Box(Modifier.fillMaxWidth().aspectRatio(16f / 9f).background(Color(0xFF101614)), contentAlignment = Alignment.Center) {
            if (v.vorschau.isNotBlank()) SubcomposeAsyncImage(
                model = v.vorschau, contentDescription = null, contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxSize(), error = {}, loading = {},
            )
            Box(Modifier.size(52.dp).clip(CircleShape).background(Color(0xA0000000)), contentAlignment = Alignment.Center) {
                Icon(painterResource(R.drawable.ic_abspielen), if (v.player != null) "Abspielen" else "Öffnen",
                    Modifier.size(26.dp), tint = Color.White)
            }
            if (v.dauer.isNotBlank()) Text(
                v.dauer,
                Modifier.align(Alignment.BottomEnd).padding(6.dp).clip(RoundedCornerShape(4.dp))
                    .background(Color(0xB8000000)).padding(horizontal = 5.dp, vertical = 1.dp),
                color = Color.White, fontSize = 11.sp, fontWeight = FontWeight.SemiBold,
            )
        }
        Column(Modifier.padding(horizontal = 10.dp, vertical = 8.dp)) {
            Text(v.titel.ifBlank { "Video" }, color = MaterialTheme.colorScheme.onSurface, fontSize = 13.5.sp,
                fontWeight = FontWeight.SemiBold, lineHeight = 18.sp, maxLines = 2, overflow = TextOverflow.Ellipsis)
            Text(
                listOf(v.quelle, if (v.player != null) "in der App abspielen" else "öffnet die Seite").filter { it.isNotBlank() }
                    .joinToString(" · "),
                Modifier.padding(top = 2.dp), color = MaterialTheme.colorScheme.outline, fontSize = 11.sp,
            )
        }
    }
}

/** Player-Fenster: der Einbett-Player des Anbieters in einer WebView, oben Schließen und „Im Browser öffnen“. */
@Composable
private fun VideoPlayer(v: Video, onZu: () -> Unit) {
    val context = LocalContext.current
    val player = v.player ?: return
    Dialog(onDismissRequest = onZu, properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false)) {
        Box(Modifier.fillMaxSize().background(Color.Black)) {
            Column(Modifier.fillMaxSize().safeDrawingPadding()) {
                Row(Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                    Knopf(R.drawable.ic_x, "Schließen", onZu)
                    Text(v.titel, Modifier.weight(1f).padding(horizontal = 12.dp), color = Color.White, fontSize = 14.sp,
                        fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Knopf(R.drawable.ic_extern, "Im Browser öffnen") { extern(context, v.url) }
                }
                Box(Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) {
                    AndroidView(
                        factory = { ctx -> playerAnsicht(ctx, player) },
                        onRelease = { (it.getChildAt(0) as? WebView)?.destroy() },   // Ton aus beim Schließen
                        modifier = Modifier.fillMaxWidth().aspectRatio(16f / 9f),
                    )
                }
            }
        }
    }
}

@Composable
private fun Knopf(symbol: Int, beschreibung: String, onKlick: () -> Unit) {
    Box(Modifier.size(40.dp).clip(CircleShape).background(Color.White.copy(alpha = 0.12f)).clickable(onClick = onKlick),
        contentAlignment = Alignment.Center) {
        Icon(painterResource(symbol), beschreibung, Modifier.size(19.dp), tint = Color.White)
    }
}

/** Seite, die nur den Player enthält; ohne Absender verweigert YouTube das Abspielen (Fehler 153). */
internal fun playerSeite(player: String): String {
    val adresse = player + (if ("?" in player) "&" else "?") + "autoplay=1&playsinline=1"
    val attribut = adresse.replace("&", "&amp;").replace("\"", "&quot;").replace("<", "&lt;")
    return """<!DOCTYPE html><html><head><meta name="viewport" content="width=device-width,initial-scale=1">
<style>html,body{margin:0;height:100%;background:#000}iframe{display:block;border:0;width:100%;height:100%}</style></head>
<body><iframe src="$attribut" allow="autoplay; encrypted-media; picture-in-picture; fullscreen" allowfullscreen
referrerpolicy="strict-origin-when-cross-origin"></iframe></body></html>"""
}

/** WebView mit dem Player; Vollbild-Knopf des Players legt das Video über die ganze Ansicht. */
@SuppressLint("SetJavaScriptEnabled")
private fun playerAnsicht(ctx: Context, player: String): FrameLayout {
    val rahmen = FrameLayout(ctx)
    val web = WebView(ctx)
    web.settings.javaScriptEnabled = true
    web.settings.domStorageEnabled = true
    web.settings.mediaPlaybackRequiresUserGesture = false
    web.setBackgroundColor(android.graphics.Color.BLACK)
    web.webViewClient = object : WebViewClient() {
        // Klicks aus dem Player hinaus („Auf YouTube ansehen“) öffnen Browser bzw. App statt dieses Fensters
        override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
            if (!request.isForMainFrame) return false
            extern(ctx, request.url.toString())
            return true
        }
    }
    web.webChromeClient = object : WebChromeClient() {
        private var vollbild: View? = null
        override fun onShowCustomView(view: View, callback: CustomViewCallback) {
            vollbild = view
            rahmen.addView(view, ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
            web.visibility = View.INVISIBLE
        }

        override fun onHideCustomView() {
            vollbild?.let { rahmen.removeView(it) }
            vollbild = null
            web.visibility = View.VISIBLE
        }
    }
    rahmen.addView(web, ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
    // Als Herkunft gilt die App selbst (https://<Paketname>) – so empfiehlt es YouTube für WebViews
    web.loadDataWithBaseURL("https://${ctx.packageName}/", playerSeite(player), "text/html", "utf-8", null)
    return rahmen
}

private fun extern(context: Context, adresse: String) {
    try {
        context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(adresse)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    } catch (e: ActivityNotFoundException) {
        // kein Browser – nichts zu tun
    }
}
