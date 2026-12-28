# Liclick

**Organiza tus sesiones fotográficas y controla su edición y entrega** — Agendada, Por editar, Editando, Para revisar, Revisadas, Enviado a impresión y Entregada.

LICLICK guarda las sesiones con su cliente, fecha, lugar y tipo, las ofertas contratadas, las piezas por imprimir y los envíos a impresión con sus gastos, tamaños, cantidades y catálogo de precios. Funciona por Wi-Fi local, sin internet y sin cuentas.

<p align="center">
  <img src="docs/capturas/telefono-claro.png" alt="LICLICK en el teléfono, modo claro" width="260">
  <img src="docs/capturas/telefono-oscuro.png" alt="LICLICK en el teléfono, modo oscuro" width="260">
</p>

<p align="center">
  <img src="docs/capturas/pc-panel.png" alt="Panel de LICLICK en la PC" width="720">
</p>

> ## Se busca colaborador para la aplicación de iOS
>
> LICLICK ya funciona en PC y Android, y en el iPhone como página HTML con Documents by Readdle. Falta la aplicación de iPhone.
>
> **No hace falta empezar de cero:** la cara del teléfono ya es una página web completa en un solo archivo, la aplicación de Android es una cáscara que la envuelve y sirve de referencia, y el servidor de la PC ya habla por Wi-Fi local. La aplicación de iOS puede envolver esa misma cara o ser nativa (Swift, React Native…).
>
> **Qué se ofrece:** un permiso claro y por escrito solo para la aplicación de iOS ([PERMISO-COLABORADOR-IOS.md](PERMISO-COLABORADOR-IOS.md)): puedes crearla y distribuirla gratis con el nombre LICLICK, tu código de iOS es tuyo y tu nombre va como autor en la aplicación y en este repositorio. LICLICK no es código abierto; el permiso es solo para esta colaboración.
>
> Si te interesa, comenta en la tarea [«Crear la aplicación de iOS de LICLICK»](https://github.com/li8898/Liclick/issues/1) o lee el llamamiento completo, en español y en inglés: [docs/llamamiento-cliente-iphone.md](docs/llamamiento-cliente-iphone.md).

## Plataformas

- **PC (Windows):** el servidor. Instala `Instalar-Liclick-v1.21.exe` (está en la Release de esta versión). El instalador no tiene firma: Windows puede mostrar un aviso la primera vez.
- **iPhone:** un solo HTML, `Liclick-v1.21.html`. Ábrelo con Documents by Readdle estando en la misma Wi-Fi que la PC.
- **Android:** la aplicación `Liclick-v1.21.apk` (está en la Release). Es la misma cara del teléfono en una cáscara WebView. Instálala permitiendo la instalación desde esta fuente la primera vez.

Las tres plataformas van siempre con el mismo número de versión.

## Novedades de la 1.21

- **Ventana pequeña sin cortes en PC:** la barra lateral se compacta según el alto y Configuración se reordena según el ancho, así se ve igual de bien pequeña que maximizada; nada queda fuera ni cortado. Maximizada sigue igual, con el almanaque y Presupuesto completos sin scroll.

## Novedades de la 1.20

- **Actualización con aviso:** al abrir, si hay internet, comprueba sola en GitHub si hay una versión nueva y avisa con un punto verde en Ajustes; descargar e instalar solo cuando tú toques «Descargar». Interruptor para apagar el aviso y búsqueda a mano.
- **Reportar un error:** formulario corto sin datos de sesiones ni clientes; abre el reporte ya escrito en el repositorio (con cuenta de GitHub) o lo copia para pegarlo donde quieras. Nada se envía solo.
- Corregido el APK de Android, que cargaba el archivo de la versión anterior y podía abrir en blanco.

## Novedades de la 1.19

- **Donaciones:** apartado propio «Donaciones» en Ajustes/Configuración con la dirección USDT (red Tron TRC-20), código QR generado sin internet y botón para copiar la dirección.

## Novedades de la 1.18

- **Tableta con navegación lateral** (600–839 px), Presupuesto en dos columnas y tarjetas que se reparten.
- **Sesiones en PC como lista + detalle fijo**, sin ventana flotante, y anchos máximos centrados; almanaque y Presupuesto completos sin scroll.

## Novedades de la 1.17

- **Barra lateral simétrica en PC**, movimientos fluidos con los tiempos de la casa, menús que nacen del botón tocado y ayuditas al pasar el mouse por cada botón.

## Novedades de la 1.16

- **Sesiones como calendario del mes:** días con foto circular del cliente y nombre, varias sesiones el mismo día, tarjetas que se levantan al tocar el día y botones Retroceder/Avanzar de estado. La foto del cliente se pone y se encuadra desde la propia tarjeta.

## Novedades de la 1.14

- **Presupuesto de impresión:** cuánto hay que tener guardado cada mes para imprimir los contratos, con tarjetas por mes que se marcan por pieza, por envío, por contrato o por mes entero, y selector de moneda.
- **Modo claro y oscuro** con botón siempre visible y cambio en círculo que se agranda; fondo plano, sin colores detrás.
- **Menú de contacto:** al tocar el número del cliente sale WhatsApp, Mensaje, Llamar y Copiar número; cada número puede llevar un nombre (Mamá, Papá…).
- **Piezas arrastrables** dentro de su grupo en «Lo que contrató», y moneda a elegir al cambiar el salario de un trabajador para una sesión sola.
- **Barra de abajo solo con iconos** en el teléfono, con el seleccionado subiendo en un círculo verde, y **detalle de la sesión solo para ver**: se edita desde «Editar sesión».
- **Comprobante de reserva** mientras la sesión está Agendada, aunque no haya cantidad puesta, e interruptor **«Contrato pagado»** para que la factura salga con la línea verde y pendiente en cero.

## El código

- `codigo-pc/` — el programa de Windows: `servidor.py` (Python 3, solo biblioteca estándar), `aplicacion.py` (la ventana propia) y `static/` (la cara de la PC). El instalador se compila con Nuitka y NSIS (`instalador-liclick-v121.nsi`).
- `android/` — la aplicación Android (Java, una cáscara WebView que carga la misma cara del teléfono desde `assets/`), con su receta de compilación en `COMPILACION.md`. Se compila a mano, sin Gradle, con el mismo método que iMandro.
- `Liclick-v1.21.html` — la cara del teléfono (la misma que lleva el APK en sus assets).

**Tus datos no están aquí:** ni las sesiones, ni los estudios, ni los precios, ni los clientes. Todo eso vive en la base de datos local de cada equipo (`datos.db`), que nunca se publica.

**Los iconos no están en el repo:** el icono de la PC (`icono.ico`) y el icono de Android (`res/drawable/icono.png`) son binarios y van en el zip de entrega. El icono de Android se dibuja desde el SVG del logo viejo que lleva el propio HTML del teléfono.

## Donaciones

LICLICK es gratis. Si te sirve y quieres apoyar su desarrollo, puedes enviar una donación en **USDT por la red Tron (TRC-20)**:

`TExWmb8jiJBeeK37LF85YX3UYEkbxYrB6S`

Envía solo por la red Tron (TRC-20): enviar por otra red puede hacer que se pierda la donación. ¡Gracias!

## Colabora

**Se busca colaborador para hacer la aplicación de iPhone.** La cara del teléfono ya es una página web completa y hoy se usa en el iPhone con Documents by Readdle; la aplicación de Android sirve de referencia. La de iOS puede envolver la misma cara o ser nativa (Swift, React Native…), conectándose solo por Wi-Fi local a la PC.

El permiso para el colaborador está escrito y es solo para la aplicación de iOS: crearla y distribuirla gratis con el nombre LICLICK, con tu nombre como autor y tu código tuyo. Léelo en [PERMISO-COLABORADOR-IOS.md](PERMISO-COLABORADOR-IOS.md) y el llamamiento completo, en español y en inglés, en [docs/llamamiento-cliente-iphone.md](docs/llamamiento-cliente-iphone.md). Para apuntarte, comenta en la tarea «Crear la aplicación de iOS de LICLICK».

## Licencia

LICLICK es código privado de su autor. Se puede descargar, instalar y usar gratis, solo para uso personal y sin fines comerciales. Prohibido el uso comercial, copiarlo, modificarlo, distribuirlo o venderlo sin permiso escrito del autor. No es código abierto. Lee la licencia completa en el archivo `LICENSE`.

**Copyright © 2026 Liesky Vázquez.**
