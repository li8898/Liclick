# Se busca colaborador: aplicación de LICLICK para iPhone

## Español

LICLICK organiza las sesiones fotográficas de un estudio y controla su edición y entrega. El servidor (la PC) y la cara del teléfono ya existen y funcionan; en el iPhone hoy se usa con el HTML en Documents by Readdle. Falta una pieza: **una aplicación para iPhone**.

**En qué consiste el trabajo**

- La cara del teléfono de LICLICK ya es una página web: la aplicación de Android es una cáscara WebView que la carga y le añade la conexión. La aplicación de iPhone sería el equivalente en iOS: puede envolver la misma cara (como hace Android) o ser nativa (Swift, React Native u otra tecnología), hablando con el servidor de la PC por la red local (el protocolo está implementado en `codigo-pc/servidor.py` y en la aplicación Android, que sirven de referencia).
- La conexión en iPhone sería **solo por Wi-Fi**: iOS no permite el Bluetooth clásico ni el USB que usa Android.
- LICLICK no es código abierto, pero el colaborador de iOS tiene un permiso claro y por escrito, solo para la aplicación de iOS: [PERMISO-COLABORADOR-IOS.md](../PERMISO-COLABORADOR-IOS.md). Su código de iOS es suyo y queda publicado en este repositorio (carpeta `ios/`) para que otra persona pueda continuarlo si un día deja de mantenerlo.

**Qué hace falta**

- Una Mac con Xcode y conocimientos de Swift o React Native.
- Para distribuir la aplicación hará falta una cuenta del Apple Developer Program; ese paso se coordina con el autor del proyecto.

Si te interesa, abre un comentario en este issue contando tu experiencia con iOS. ¡Gracias!

## English

LICLICK organizes a photo studio's sessions and tracks their editing and delivery. The server (the PC) and the phone face already exist and work; on iPhone it is used today with the HTML in Documents by Readdle. One piece is missing: **an iPhone app**.

**What the work involves**

- The LICLICK phone face is already a web page: the Android app is a WebView shell that loads it and adds the connection. The iPhone app would be the iOS equivalent: it can wrap the same face (like Android does) or be native (Swift, React Native or another technology), talking to the PC server over the local network (the protocol is implemented in `codigo-pc/servidor.py` and in the Android app, which serve as reference).
- On iPhone the connection would be **Wi-Fi only**: iOS does not allow the classic Bluetooth or the USB link used on Android.
- LICLICK is not open source, but the iOS collaborator gets a clear written permission for the iOS app only: [PERMISO-COLABORADOR-IOS.md](../PERMISO-COLABORADOR-IOS.md). Their iOS code stays theirs and is published in this repository (`ios/` folder) so someone else can continue it if they ever stop maintaining it.

**What you need**

- A Mac with Xcode and Swift or React Native skills.
- Distributing the app will require an Apple Developer Program account; that step will be coordinated with the project author.

If you are interested, leave a comment on this issue telling us about your iOS experience. Thank you!
