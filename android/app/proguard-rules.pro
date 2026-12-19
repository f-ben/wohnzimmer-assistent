# kotlinx.serialization: erzeugte Serializer behalten
-keepattributes *Annotation*, InnerClasses
-keepclassmembers class de.wohnzimmer.assistent.** {
    *** Companion;
    kotlinx.serialization.KSerializer serializer(...);
}

# QR-Scanner (Google-Play-Dienste / ML Kit): R8 optimiert sonst interne Klassen weg und die App stürzt beim
# Antippen von „QR-Code scannen“ ab (NullPointerException in …mlkit_code_scanner…, nur in der Release-APK).
-keep class com.google.mlkit.** { *; }
-keep class com.google.android.gms.internal.mlkit_code_scanner.** { *; }
-keep class com.google.android.gms.internal.mlkit_vision_common.** { *; }
-keep class com.google.android.gms.internal.mlkit_vision_barcode.** { *; }
-dontwarn com.google.mlkit.**

# Glance erzeugt ActionCallbacks (Abhaken im Widget) per Reflection – ohne diese Regel entfernt R8 den
# leeren Konstruktor und das Antippen im Widget tut im Release nichts (NoSuchMethodException).
-keep class * implements androidx.glance.appwidget.action.ActionCallback { <init>(); }
