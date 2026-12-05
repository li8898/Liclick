# Se busca colaborador: aplicación nativa de LICLICK para iPhone

_Este llamamiento está preparado para publicarse como «issue» destacado el día en que el repositorio se haga público._

## Español

LICLICK organiza las sesiones fotográficas de un estudio y controla su edición y entrega. El servidor (la PC) y la cara del teléfono ya existen y funcionan; en el iPhone hoy se usa con el HTML en Documents by Readdle. Falta una pieza: **una aplicación nativa para iPhone**.

**En qué consiste el trabajo**

- La cara del teléfono de LICLICK ya es una página web: la aplicación de Android es una cáscara WebView que la carga y le añade la conexión. La aplicación de iPhone sería el equivalente en iOS: una aplicación en Swift que envuelva la misma cara y hable con el servidor de la PC por la red local (el protocolo está implementado en `codigo-pc/servidor.py` y en la aplicación Android, que sirven de referencia).
- La conexión en iPhone sería **solo por Wi-Fi**: iOS no permite el Bluetooth clásico ni el USB que usa Android.
- Todo el código nuevo se publica bajo la misma licencia del proyecto (ver `LICENSE`).

**Qué hace falta**

- Una Mac con Xcode y conocimientos de Swift.
- Para distribuir la aplicación hará falta una cuenta del Apple Developer Program; ese paso se coordina con el autor del proyecto.

Si te interesa, abre un comentario en este issue contando tu experiencia con iOS. ¡Gracias!

## English

LICLICK organizes a photo studio's sessions and tracks their editing and delivery. The server (the PC) and the phone face already exist and work; on iPhone it is used today with the HTML in Documents by Readdle. One piece is missing: **a native iPhone app**.

**What the work involves**

- The LICLICK phone face is already a web page: the Android app is a WebView shell that loads it and adds the connection. The iPhone app would be the iOS equivalent: a Swift app that wraps the same face and talks to the PC server over the local network (the protocol is implemented in `codigo-pc/servidor.py` and in the Android app, which serve as reference).
- On iPhone the connection would be **Wi-Fi only**: iOS does not allow the classic Bluetooth or the USB link used on Android.
- All new code is published under the project's license (see `LICENSE`).

**What you need**

- A Mac with Xcode and Swift skills.
- Distributing the app will require an Apple Developer Program account; that step will be coordinated with the project author.

If you are interested, leave a comment on this issue telling us about your iOS experience. Thank you!
