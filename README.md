# Liclick

**Organiza tus sesiones fotográficas y controla su edición y entrega** — Agendada, Por editar, Editando, Para revisar, Revisadas, Enviado a impresión y Entregada.

LICLICK guarda las sesiones con su cliente, fecha, lugar y tipo, las ofertas contratadas, las piezas por imprimir y los envíos a impresión con sus gastos, tamaños, cantidades y catálogo de precios. Funciona por Wi-Fi local, sin internet y sin cuentas.

## Plataformas

- **PC (Windows):** el servidor. Instala `Instalar-Liclick-v1.9.27.exe` (está en la Release de esta versión). El instalador no tiene firma: Windows puede mostrar un aviso la primera vez.
- **iPhone:** un solo HTML, `Liclick-v1.9.27.html`. Ábrelo con Documents by Readdle estando en la misma Wi-Fi que la PC.
- **Android:** la aplicación `Liclick-v1.9.27.apk` (está en la Release). Es la misma cara del teléfono en una cáscara WebView. Instálala permitiendo la instalación desde esta fuente la primera vez.

Las tres plataformas van siempre con el mismo número de versión.

## El código

- `codigo-pc/` — el programa de Windows: `servidor.py` (Python 3, solo biblioteca estándar), `aplicacion.py` (la ventana propia) y `static/` (la cara de la PC). El instalador se compila con Nuitka y NSIS (`instalador-liclick-v1927.nsi`).
- `android/` — la aplicación Android (Java, una cáscara WebView que carga la misma cara del teléfono desde `assets/`), con su receta de compilación en `COMPILACION.md`. Se compila a mano, sin Gradle, con el mismo método que iMandro.
- `Liclick-v1.9.27.html` — la cara del teléfono (la misma que lleva el APK en sus assets).

**Tus datos no están aquí:** ni las sesiones, ni los estudios, ni los precios, ni los clientes. Todo eso vive en la base de datos local de cada equipo (`datos.db`), que nunca se publica.

**Los iconos no están en el repo:** el icono de la PC (`icono.ico`) y el icono de Android (`res/drawable/icono.png`) son binarios y van en el zip de entrega. El icono de Android se dibuja desde el SVG del logo viejo que lleva el propio HTML del teléfono.

## Colabora

**Se busca colaborador para hacer la aplicación nativa de iPhone.** La cara del teléfono ya es una página web y hoy se usa en el iPhone con Documents by Readdle; la aplicación de Android sirve de referencia: faltaría la cáscara en Swift para iOS (conexión solo por Wi-Fi). El llamamiento completo, en español y en inglés, está en [docs/llamamiento-cliente-iphone.md](docs/llamamiento-cliente-iphone.md).

## Licencia

LICLICK es código privado de su autor. Se puede descargar, instalar y usar gratis, solo para uso personal y sin fines comerciales. Prohibido el uso comercial, copiarlo, modificarlo, distribuirlo o venderlo sin permiso escrito del autor. No es código abierto. Lee la licencia completa en el archivo `LICENSE`.

**Copyright © 2026 Liesky Vázquez.**
