# Liclick Android — compilación y firma

- Paquete: `cu.estudioluna.liclick` · minSdk 24 / targetSdk 34.
- Toolchain: JDK 17 en `~/jdk17` (Temurin 17.0.21.1), SDK en `~/android-sdk`
  (build-tools 34.0.0, platform android-34). Exportar
  `JAVA_HOME=$HOME/jdk17` y `PATH=$JAVA_HOME/bin:$PATH` antes de compilar.
- Método: el mismo de iMandro (cáscara WebView manual, sin Gradle). La
  cara del teléfono va en `assets/` (copia exacta del HTML del teléfono)
  y `MainActivity.java` solo la muestra; no hay diseño nuevo.
- versionCode: como iMandro, un contador que sube de 1 en 1 por versión
  de Android (no es el número de versión): v1.9.27 es vc1, la próxima
  versión Android será vc2, y así.
- Icono: el LOGO VIEJO (`res/drawable/icono.png`, 512×512, dibujado desde
  el SVG viejo del HTML del teléfono: baldosa #20344D, anillo blanco,
  punto naranja #EA580C, rayos). El kit del logo nuevo A NO se usa.

## Firma (NO cambiar nunca)

- Keystore: `liclick.keystore` (en esta carpeta). Alias: `liclick`.
- Contraseña del almacén y de la clave: `********` (está solo en el
  archivo local `CLAVE-liclick-keystore-SOLO-LOCAL.txt` junto al proyecto;
  NUNCA se publica: ni en GitHub, ni en Drive, ni en el zip, ni en el chat).
- Certificado SHA-256: `53CC032BEBDF1F4D893817701BB6F80AFDD8109E1D26D1F6CF7989317FED2D8C` (CN=Liesky Vazquez, O=Estudio Luna).
- Todas las versiones se firman con este mismo keystore para que se
  instalen encima sin perder datos. La llave NO se publica en GitHub:
  quien compile la APK debe generar la suya.

## Pipeline manual (sin Gradle)

Con `JAVA_HOME` exportado y `PATH=$JAVA_HOME/bin:$PATH`,
`BT=~/android-sdk/build-tools/34.0.0`,
`AJ=~/android-sdk/platforms/android-34/android.jar`, desde esta carpeta:

1. `aapt2 compile --dir res -o build/res.zip`
2. `aapt2 link -o build/liclick-unsigned.apk -I $AJ --manifest AndroidManifest.xml -A assets --version-code N --version-name X.Y.Z build/res.zip`
3. `javac -encoding UTF-8 -cp $AJ -d build/classes src/cu/estudioluna/liclick/MainActivity.java`
4. `(cd build/classes && jar cf ../classes.jar .)` — d8 necesita un JAR, no la carpeta.
5. `d8 --output build/dex build/classes.jar` (la carpeta `build/dex` debe existir antes).
6. `(cd build/dex && zip ../liclick-unsigned.apk classes.dex)` — el dex entra en la raíz del APK.
7. `zipalign -f 4 build/liclick-unsigned.apk build/liclick-aligned.apk`
8. `apksigner sign --ks liclick.keystore --ks-key-alias liclick --ks-pass pass:******** --key-pass pass:******** --out ../entrega/Liclick-v1.9.29.apk build/liclick-aligned.apk`
9. Verificar: `apksigner verify --print-certs` (SHA-256 de arriba),
   `aapt2 dump badging` (versionCode/Name) y `unzip -l` (classes.dex y
   resources.arsc en la raíz, assets dentro); el HTML de assets debe
   tener el mismo SHA-256 que el HTML del teléfono de esa versión.

Versiones: v1.9.27 vc1, v1.9.28 vc2, v1.9.29 vc3, v1.9.30 vc4, v1.10 vc5, v1.11 vc6, v1.12 vc7, v1.13 vc8, v1.14 vc9. En la 1.9.28 el `loadUrl` de MainActivity se quedó en v1.9.27 mientras el asset era v1.9.28 y esa APK no abría la cara: al subir versión hay que cambiar las tres cosas (comentario, VERSION_APP y loadUrl) y comprobar que el asset del APK coincide con el loadUrl.
La versión visible dentro de la aplicación sale de `VERSION_APP` en
`MainActivity.java` y del HTML de la cara: ambas deben coincidir con el
nombre del archivo.
