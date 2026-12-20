package de.wohnzimmer.assistent.daten

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.media.ExifInterface
import android.net.Uri
import android.provider.OpenableColumns
import android.util.Base64
import androidx.core.content.FileProvider
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File
import java.util.UUID

/**
 * Kopien der Anhänge im App-Ordner `filesDir/anhaenge`. Beim Auswählen kopiert (Bilder verkleinert), nicht erst beim
 * Senden: Dann stimmen Vorschau, Größe und Upload, und der Verlauf bleibt bedienbar, auch wenn das Original weg ist.
 * Unter „Einstellungen“ steht die Größe des Ordners, „Speicher freigeben“ leert ihn.
 */
class AnhangSpeicher(private val context: Context) {
    private val ordner: File get() = File(context.filesDir, "anhaenge").also { it.mkdirs() }

    fun datei(a: Anhang): File = File(ordner, a.datei)

    fun vorhanden(a: Anhang): Boolean = datei(a).isFile

    fun uri(a: Anhang): Uri = FileProvider.getUriForFile(context, "${context.packageName}.anhaenge", datei(a))

    /** Größe aller Kopien in Bytes. */
    fun groesse(): Long = ordner.listFiles()?.sumOf { it.length() } ?: 0L

    fun anzahl(): Int = ordner.listFiles()?.size ?: 0

    fun loeschen(a: Anhang) {
        datei(a).delete()
    }

    /** Alles löschen („Speicher freigeben“). */
    fun alleLoeschen() {
        ordner.listFiles()?.forEach { it.delete() }
    }

    /** Löscht alles, was nicht in [behalten] steht (Reste von nie gesendeten Anhängen, gekürzter Verlauf). */
    fun aufraeumen(behalten: Set<String>) {
        ordner.listFiles()?.filter { it.name !in behalten }?.forEach { it.delete() }
    }

    /** Eine gewählte Datei kopieren. Wirft [AnhangFehler] mit einer Meldung für den Nutzer. */
    suspend fun aufnehmen(uri: Uri, vorhanden: List<Anhang>): Anhang = withContext(Dispatchers.IO) {
        val aufloeser = context.contentResolver
        var name = "Datei"
        var groesse = -1L
        aufloeser.query(uri, null, null, null, null)?.use { c ->
            if (c.moveToFirst()) {
                c.getColumnIndex(OpenableColumns.DISPLAY_NAME).takeIf { it >= 0 }?.let { c.getString(it)?.let { n -> name = n } }
                c.getColumnIndex(OpenableColumns.SIZE).takeIf { it >= 0 && !c.isNull(it) }?.let { groesse = c.getLong(it) }
            }
        }
        val typ = aufloeser.getType(uri).orEmpty()
        val bild = AnhangLogik.istBild(typ, name)
        // Bilder werden verkleinert – die Prüfung auf die Größe gilt dem Ergebnis
        if (!bild) AnhangLogik.pruefen(vorhanden, name, groesse.coerceAtLeast(0))?.let { throw AnhangFehler(it) }
        val ziel = File(ordner, UUID.randomUUID().toString() + if (bild) ".jpg" else AnhangLogik.endung(name).let { if (it.isEmpty()) "" else ".$it" })
        try {
            if (bild) bildKopieren(uri, ziel) else dateiKopieren(uri, ziel)
        } catch (e: AnhangFehler) {
            ziel.delete()
            throw e
        } catch (e: Exception) {
            ziel.delete()
            throw AnhangFehler("„$name“ ließ sich nicht lesen.")
        }
        val a = Anhang(
            name = if (bild) name.substringBeforeLast('.', name) + ".jpg" else name,
            typ = if (bild) "image/jpeg" else typ.ifEmpty { "application/octet-stream" },
            datei = ziel.name, bytes = ziel.length(),
        )
        AnhangLogik.pruefen(vorhanden, name, a.bytes)?.let { ziel.delete(); throw AnhangFehler(it) }
        a
    }

    private fun dateiKopieren(uri: Uri, ziel: File) {
        val rein = context.contentResolver.openInputStream(uri) ?: throw AnhangFehler("Datei nicht lesbar.")
        rein.use { i ->
            ziel.outputStream().use { o ->
                val puffer = ByteArray(64 * 1024)
                var summe = 0L
                while (true) {
                    val n = i.read(puffer)
                    if (n < 0) break
                    summe += n
                    if (summe > AnhangLogik.MAX_DATEI_BYTES) throw AnhangFehler("Die Datei ist zu groß (höchstens ${AnhangLogik.groesse(AnhangLogik.MAX_DATEI_BYTES)}).")
                    o.write(puffer, 0, n)
                }
            }
        }
    }

    /** Bild verkleinern (längste Kante 1600 px), nach EXIF drehen, als JPEG speichern. */
    private fun bildKopieren(uri: Uri, ziel: File) {
        val aufloeser = context.contentResolver
        val masse = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        aufloeser.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, masse) }
        if (masse.outWidth <= 0) throw AnhangFehler("Das Bild ließ sich nicht lesen.")
        val optionen = BitmapFactory.Options().apply { inSampleSize = AnhangLogik.skalierung(masse.outWidth, masse.outHeight) }
        var bild = aufloeser.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, optionen) }
            ?: throw AnhangFehler("Das Bild ließ sich nicht lesen.")
        val (b, h) = AnhangLogik.zielMasse(bild.width, bild.height)
        if (b != bild.width || h != bild.height) bild = Bitmap.createScaledBitmap(bild, b, h, true)
        val drehung = try {
            aufloeser.openInputStream(uri)?.use { AnhangLogik.drehung(ExifInterface(it).getAttributeInt(ExifInterface.TAG_ORIENTATION, 1)) } ?: 0
        } catch (e: Exception) { 0 }
        if (drehung != 0) bild = Bitmap.createBitmap(bild, 0, 0, bild.width, bild.height, Matrix().apply { postRotate(drehung.toFloat()) }, true)
        ziel.outputStream().use { bild.compress(Bitmap.CompressFormat.JPEG, AnhangLogik.BILD_QUALITAET, it) }
    }

    /** Für den Upload: Inhalt als Base64. null, wenn die Kopie fehlt. */
    suspend fun lesen(a: Anhang): AnhangDaten? = withContext(Dispatchers.IO) {
        val f = datei(a)
        if (!f.isFile) null else AnhangDaten(a.name, a.typ, Base64.encodeToString(f.readBytes(), Base64.NO_WRAP))
    }
}
