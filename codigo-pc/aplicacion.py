# -*- coding: utf-8 -*-
"""
Ventana de la aplicación de sesiones y edición (nombre provisional: Liclick).
Creador: Liesky Vázquez · © 2026 Liesky Vázquez · Todos los derechos reservados.

Arranca el servidor local y abre la interfaz en una ventana propia
(pywebview / WebView2). Si la ventana no está disponible, abre el navegador.
Al cerrar la ventana, el programa termina.
"""
import os
import socket
import sys
import threading
import time
import webbrowser

# El intérprete embebido fija sys.path con python312._pth y NO incluye la
# carpeta de este script (la raíz de la aplicación): hay que añadirla a mano
# para que «import servidor» encuentre servidor.py junto a este archivo.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import servidor


def ip_local():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "localhost"


def _fijar_icono_ventana():
    """Icono de la ventana (v1.8): la aplicación corre sobre pythonw.exe
    y el icono.ico solo estaba en los accesos directos, así que la
    ventana enseñaba el icono de Python. Aquí se espera a que exista la
    ventana con el título de la aplicación, se carga el icono.ico de la
    carpeta del programa y se le fija con WM_SETICON (pequeño y
    grande). Solo Windows; cualquier fallo se ignora en silencio: la
    ventana funciona igual, solo cambia su icono."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        ruta_ico = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "icono.ico")
        if not os.path.isfile(ruta_ico):
            return
        IMAGE_ICON = 1
        LR_LOADFROMFILE = 0x0010
        WM_SETICON = 0x0080
        ICON_SMALL, ICON_BIG = 0, 1
        SM_CXSMICON, SM_CYSMICON = 49, 50
        SM_CXICON, SM_CYICON = 11, 12
        hwnd = 0
        for _ in range(100):  # hasta ~10 s esperando a que la ventana exista
            hwnd = user32.FindWindowW(None, servidor.APP_NAME)
            if hwnd:
                break
            time.sleep(0.1)
        if not hwnd:
            return
        grande = user32.LoadImageW(
            None, ruta_ico, IMAGE_ICON,
            user32.GetSystemMetrics(SM_CXICON),
            user32.GetSystemMetrics(SM_CYICON), LR_LOADFROMFILE)
        pequeno = user32.LoadImageW(
            None, ruta_ico, IMAGE_ICON,
            user32.GetSystemMetrics(SM_CXSMICON),
            user32.GetSystemMetrics(SM_CYSMICON), LR_LOADFROMFILE)
        if pequeno:
            user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, pequeno)
        if grande:
            user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, grande)
    except Exception:
        pass


class PuenteCarpetas:
    """Puente JS↔Python (v1.9): diálogos nativos para elegir la
    carpeta de una sesión, la carpeta de envíos y las fotos de un
    envío, y para abrir una carpeta en el Explorador. Solo existe
    dentro de la ventana propia de la PC (pywebview): es la interfaz
    local quien lo invoca, y devuelve rutas que el servidor procesa
    con su regla de seguridad (solo copiar y renombrar). Si la ventana
    no está disponible, la interfaz cae a escribir la ruta a mano y
    comprobarla contra el servidor."""

    def elegir_carpeta(self):
        # El diálogo nativo de Windows puede dejar el proceso con la
        # carpeta elegida como directorio actual; con el proceso
        # «dentro», Windows niega el renombre de esa carpeta
        # (WinError 5). Se guarda el directorio y se restaura siempre.
        cwd = os.getcwd()
        try:
            import webview
            ventana = webview.windows[0]
            r = ventana.create_file_dialog(webview.FOLDER_DIALOG)
            return r[0] if r else ""
        except Exception:
            return ""
        finally:
            try:
                os.chdir(cwd)
            except Exception:
                pass

    def elegir_archivos(self):
        cwd = os.getcwd()
        try:
            import webview
            ventana = webview.windows[0]
            r = ventana.create_file_dialog(webview.OPEN_DIALOG,
                                           allow_multiple=True)
            return list(r) if r else []
        except Exception:
            return []
        finally:
            try:
                os.chdir(cwd)
            except Exception:
                pass

    def abrir_carpeta(self, ruta):
        try:
            if ruta and os.path.isdir(ruta):
                if sys.platform == "win32":
                    os.startfile(ruta)  # noqa: S606
                elif sys.platform == "darwin":
                    import subprocess
                    subprocess.Popen(["open", ruta])
                else:
                    import subprocess
                    subprocess.Popen(["xdg-open", ruta])
                return True
        except Exception:
            pass
        return False


    def guardar_archivo(self, nombre, datos_b64):
        # Guardar un archivo generado por la interfaz (v1.9.5: la
        # factura o el comprobante de reserva en PDF/JPG): enseña el
        # diálogo «Guardar como» de Windows con el nombre propuesto
        # y escribe los bytes que llegan en base64. Devuelve la ruta
        # guardada, o "" si se canceló o algo falló. Como los demás
        # diálogos, restaura el directorio actual al terminar.
        cwd = os.getcwd()
        try:
            import base64

            import webview
            ventana = webview.windows[0]
            r = ventana.create_file_dialog(
                webview.SAVE_DIALOG, save_filename=nombre or "Liclick")
            if not r:
                return ""
            ruta = r if isinstance(r, str) else r[0]
            if not ruta:
                return ""
            with open(ruta, "wb") as f:
                f.write(base64.b64decode(datos_b64 or ""))
            return ruta
        except Exception:
            return ""
        finally:
            try:
                os.chdir(cwd)
            except Exception:
                pass


def _esperar_servidor(segundos=15):
    """Espera a que el servidor responda de verdad (v1.9.4): antes
    se dormía un tiempo fijo de 0,8 s y en una PC lenta la ventana
    podía abrir antes de que el servidor estuviera listo. Se
    pregunta a /api/ping hasta que conteste o se acabe el plazo;
    si no contesta, se abre igual, como antes."""
    import urllib.request
    url = f"http://localhost:{servidor.PUERTO}/api/ping"
    fin = time.time() + segundos
    while time.time() < fin:
        try:
            with urllib.request.urlopen(url, timeout=1) as r:
                if r.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(0.15)
    return False


def main():
    hilo = threading.Thread(target=servidor.main, daemon=True)
    hilo.start()
    _esperar_servidor()
    url = f"http://localhost:{servidor.PUERTO}"
    print(f"{servidor.APP_NAME} · abierto en {url}")
    print(f"Para sincronizar el teléfono usa esta dirección: {ip_local()}")
    try:
        import webview
        webview.create_window(servidor.APP_NAME, url, width=1240, height=820,
                              min_size=(980, 640), js_api=PuenteCarpetas())
        threading.Thread(target=_fijar_icono_ventana, daemon=True).start()
        # v1.9.14: la ventana NO puede abrir en modo privado.
        # webview.start() trae private_mode=True de fábrica y con
        # eso el perfil de WebView2 vive en memoria: el
        # localStorage de la cara (el tema oscuro/claro, la
        # sesión y el orden de columnas) se perdía al cerrar,
        # aunque la cara lo guardara bien. Con private_mode=False
        # y su carpeta propia dentro de los datos de Liclick,
        # el perfil queda guardado entre aperturas.
        datos_web = os.path.join(servidor.DIR_DATOS, "webview")
        os.makedirs(datos_web, exist_ok=True)
        webview.start(private_mode=False, storage_path=datos_web)
    except Exception:
        webbrowser.open(url)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
