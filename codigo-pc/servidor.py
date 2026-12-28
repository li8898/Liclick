# -*- coding: utf-8 -*-
"""
Servidor de PC de la aplicación de sesiones y edición (nombre provisional en APP_NAME).
Creador: Liesky Vázquez · © 2026 Liesky Vázquez · Todos los derechos reservados.

- Solo biblioteca estándar de Python (http.server + sqlite3).
- Los datos viven junto a este archivo (o en la ruta de la variable de entorno
  LICLICK_DATOS) en «datos.db».
- La PC es la base: aquí está la base de datos maestra y el teléfono se
  sincroniza con ella por la red local.
- Nada viene precargado con datos de nadie: la base nace vacía y cada
  fotógrafo crea sus estudios. Al crear un estudio se siembran unos tipos
  genéricos de fotografía, editables. Los estados de edición son fijos
  (v1.3): forman parte del programa y son los mismos para todos.
"""
import hashlib
import hmac
import json
import os
import re
import shutil
import sqlite3
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

APP_NAME = "Liclick"  # Nombre definitivo (Liclick, elegido por Liesky).
VERSION = "1.19"
PUERTO = 8935
# Segundos que una conexión espera si la base está ocupada por otra
# escritura antes de rendirse con «database is locked» (v1.9.1).
TIMEOUT_BD = 20

BASE = os.path.dirname(os.path.abspath(__file__))
DIR_DATOS = os.environ.get("LICLICK_DATOS", BASE)
RUTA_DB = os.path.join(DIR_DATOS, "datos.db")
DIR_STATIC = os.path.join(BASE, "static")
DIR_RESPALDOS = os.path.join(DIR_DATOS, "respaldos")
DIR_SALVAS = os.path.join(DIR_DATOS, "salvas")

# Cadena de edición FIJA (v1.3): parte del programa, igual para todos los
# estudios, con ids estables. Lo anterior a la cadena es «Agendada»: la
# sesión sin estado (estado_id NULL).
ESTADOS_FIJOS = [
    {"id": "por-editar", "nombre": "Por editar", "color": "#D97706"},
    {"id": "editando", "nombre": "Editando", "color": "#2563EB"},
    {"id": "para-revisar", "nombre": "Para revisar", "color": "#7C3AED"},
    {"id": "revisadas", "nombre": "Revisadas", "color": "#DB2777"},
    {"id": "enviado-impresion", "nombre": "Enviado a impresión", "color": "#0F766E"},
    {"id": "entregada", "nombre": "Entregada", "color": "#15803D"},
]
IDS_ESTADOS_FIJOS = {e["id"] for e in ESTADOS_FIJOS}
TIPOS_BASE = ["Quinceañera", "Bodas", "Niños", "Embarazadas", "Retrato", "Evento"]

# Monedas que se pueden elegir en Configuración (v1.9.28): la primera y
# la segunda moneda de la aplicación; por defecto, USD y CUP, que es
# como funcionaba hasta ahora. El símbolo es el que se enseña delante
# de la cifra; el código, detrás. La lista es la misma en la PC y en
# el teléfono (el teléfono la recibe al sincronizar, no la elige).
MONEDAS = [
    ("USD", "Dólar estadounidense", "$"),
    ("CUP", "Peso cubano", "$"),
    ("EUR", "Euro", "€"),
    ("MXN", "Peso mexicano", "$"),
    ("COP", "Peso colombiano", "$"),
    ("DOP", "Peso dominicano", "RD$"),
    ("ARS", "Peso argentino", "$"),
    ("CLP", "Peso chileno", "$"),
    ("PEN", "Sol peruano", "S/"),
    ("BRL", "Real brasileño", "R$"),
    ("GTQ", "Quetzal guatemalteco", "Q"),
    ("CRC", "Colón costarricense", "₡"),
    ("PAB", "Balboa panameño", "B/."),
    ("UYU", "Peso uruguayo", "$"),
    ("PYG", "Guaraní paraguayo", "₲"),
    ("BOB", "Boliviano", "Bs"),
]
MONEDAS_CODIGOS = {c for c, _, _ in MONEDAS}
MONEDAS_SIMBOLO = {c: s for c, _, s in MONEDAS}


def ahora_iso():
    return datetime.now().isoformat(timespec="seconds")


def nuevo_id():
    return uuid.uuid4().hex


# ---------------------------------------------------------------- base de datos
def conectar():
    conn = sqlite3.connect(RUTA_DB, timeout=TIMEOUT_BD)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def crear_esquema(conn):
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS ajustes (
            clave TEXT PRIMARY KEY,
            valor TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS estudios (
            id TEXT PRIMARY KEY,
            nombre TEXT NOT NULL,
            lugar TEXT NOT NULL DEFAULT '',
            hora TEXT NOT NULL DEFAULT '',
            meta_min INTEGER,
            meta_max INTEGER,
            logo TEXT NOT NULL DEFAULT '',
            orden INTEGER NOT NULL DEFAULT 0,
            creado TEXT NOT NULL,
            modificado TEXT NOT NULL,
            borrado INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS tipos (
            id TEXT PRIMARY KEY,
            estudio_id TEXT NOT NULL,
            nombre TEXT NOT NULL,
            orden INTEGER NOT NULL DEFAULT 0,
            modificado TEXT NOT NULL,
            borrado INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS estados (
            id TEXT PRIMARY KEY,
            estudio_id TEXT NOT NULL,
            nombre TEXT NOT NULL,
            color TEXT NOT NULL DEFAULT '#64748B',
            orden INTEGER NOT NULL DEFAULT 0,
            modificado TEXT NOT NULL,
            borrado INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS sesiones (
            id TEXT PRIMARY KEY,
            estudio_id TEXT NOT NULL,
            fecha TEXT NOT NULL,
            hora TEXT NOT NULL DEFAULT '',
            tipo TEXT NOT NULL DEFAULT '',
            cliente TEXT NOT NULL DEFAULT '',
            telefono TEXT NOT NULL DEFAULT '',
            telefonos TEXT NOT NULL DEFAULT '[]',
            notas TEXT NOT NULL DEFAULT '',
            estado_id TEXT,
            piezas TEXT NOT NULL DEFAULT '[]',
            ofertas_ids TEXT NOT NULL DEFAULT '[]',
            ofertas_detalle TEXT NOT NULL DEFAULT '[]',
            ofertas_cantidades TEXT NOT NULL DEFAULT '{}',
            precio_total REAL,
            precios_cliente TEXT NOT NULL DEFAULT '',
            historial TEXT NOT NULL DEFAULT '{}',
            reserva_cantidad REAL,
            reserva_moneda TEXT NOT NULL DEFAULT 'USD',
            reserva_pagada INTEGER NOT NULL DEFAULT 0,
            contrato_pagado INTEGER NOT NULL DEFAULT 0,
            fotos_editar INTEGER,
            factura_ref TEXT NOT NULL DEFAULT '',
            trabajadores TEXT NOT NULL DEFAULT '[]',
            carpeta TEXT NOT NULL DEFAULT '',
            carpeta_base TEXT NOT NULL DEFAULT '',
            carpeta_error TEXT NOT NULL DEFAULT '',
            portada TEXT NOT NULL DEFAULT '',
            foto_cliente TEXT,
            creado TEXT NOT NULL,
            modificado TEXT NOT NULL,
            borrado INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS ofertas (
            id TEXT PRIMARY KEY,
            estudio_id TEXT NOT NULL,
            nombre TEXT NOT NULL DEFAULT '',
            precio REAL,
            fotos INTEGER,
            items TEXT NOT NULL DEFAULT '[]',
            modificado TEXT NOT NULL,
            borrado INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS cosas (
            id TEXT PRIMARY KEY,
            nombre TEXT NOT NULL DEFAULT '',
            modificado TEXT NOT NULL,
            borrado INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS editores (
            id TEXT PRIMARY KEY,
            nombre TEXT NOT NULL DEFAULT '',
            modificado TEXT NOT NULL,
            borrado INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS trabajadores (
            id TEXT PRIMARY KEY,
            nombre TEXT NOT NULL DEFAULT '',
            rol TEXT NOT NULL DEFAULT '',
            forma TEXT NOT NULL DEFAULT 'foto',
            precio REAL,
            moneda TEXT NOT NULL DEFAULT 'USD',
            creado TEXT NOT NULL DEFAULT '',
            modificado TEXT NOT NULL,
            borrado INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS meta (
            clave TEXT PRIMARY KEY,
            valor TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS precios (
            id TEXT PRIMARY KEY,
            nombre TEXT NOT NULL DEFAULT '',
            precio REAL,
            moneda TEXT NOT NULL DEFAULT 'USD',
            modificado TEXT NOT NULL,
            borrado INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS envios (
            id TEXT PRIMARY KEY,
            fecha TEXT NOT NULL DEFAULT '',
            pagado INTEGER NOT NULL DEFAULT 0,
            mensajero_cantidad REAL,
            mensajero_moneda TEXT NOT NULL DEFAULT 'CUP',
            lineas TEXT NOT NULL DEFAULT '[]',
            numero INTEGER,
            extra TEXT NOT NULL DEFAULT '',
            copia_estado TEXT NOT NULL DEFAULT '',
            copia_modo TEXT NOT NULL DEFAULT 'auto',
            creado TEXT NOT NULL,
            modificado TEXT NOT NULL,
            borrado INTEGER NOT NULL DEFAULT 0
        );
        -- Tabla lateral SOLO de esta PC (v1.9.3): rutas de las fotos
        -- pedidas para cada envío. Son rutas locales de esta PC y no
        -- tienen sentido en ningún otro sitio: NUNCA entra en
        -- «fusionar», ni en la sincronización, ni en exportar/importar
        -- salva (no está en ninguna lista de tablas de salva).
        CREATE TABLE IF NOT EXISTS envio_fotos (
            id TEXT PRIMARY KEY,
            envio_id TEXT NOT NULL,
            sesion_id TEXT NOT NULL DEFAULT '',
            pieza TEXT NOT NULL DEFAULT '',
            nombre TEXT NOT NULL DEFAULT '',
            ruta TEXT NOT NULL,
            estado TEXT NOT NULL DEFAULT 'pendiente',
            motivo TEXT NOT NULL DEFAULT '',
            destino TEXT NOT NULL DEFAULT '',
            modificado TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_envio_fotos_envio
            ON envio_fotos (envio_id);
        CREATE TABLE IF NOT EXISTS actividad (
            id TEXT PRIMARY KEY,
            ts TEXT NOT NULL,
            origen TEXT NOT NULL DEFAULT 'pc',
            tipo TEXT NOT NULL DEFAULT 'sistema',
            texto TEXT NOT NULL DEFAULT '',
            accion TEXT NOT NULL DEFAULT '',
            registro TEXT NOT NULL DEFAULT '',
            cambio TEXT NOT NULL DEFAULT ''
        );
        -- Contadores del «seguido» de las copias (v1.9.4): el
        -- siguiente número de cada línea de cada envío vive aquí,
        -- guardado, y ya no se deduce contando los archivos de la
        -- carpeta de destino (contar era lo que duplicaba fotos al
        -- relanzar una copia). Solo de esta PC, como envio_fotos.
        CREATE TABLE IF NOT EXISTS envio_seguidos (
            envio_id TEXT NOT NULL,
            clave TEXT NOT NULL,
            siguiente INTEGER NOT NULL DEFAULT 1,
            PRIMARY KEY (envio_id, clave)
        );
        CREATE TABLE IF NOT EXISTS operaciones_carpetas (
            id TEXT PRIMARY KEY,
            sesion_id TEXT NOT NULL DEFAULT '',
            tipo TEXT NOT NULL DEFAULT '',
            origen TEXT NOT NULL DEFAULT '',
            destino TEXT NOT NULL DEFAULT '',
            estado TEXT NOT NULL DEFAULT 'pendiente',
            error TEXT NOT NULL DEFAULT '',
            creado TEXT NOT NULL DEFAULT '',
            modificado TEXT NOT NULL DEFAULT ''
        );
        """
    )
    # Migración suave para bases creadas con versiones anteriores (v1.0/v1.1):
    # se añaden las columnas nuevas sin tocar los datos que ya existen.
    columnas = {r[1] for r in conn.execute("PRAGMA table_info(sesiones)")}
    for nombre, tipo in (("piezas", "TEXT NOT NULL DEFAULT '[]'"),
                         ("ofertas_ids", "TEXT NOT NULL DEFAULT '[]'"),
                         ("ofertas_detalle", "TEXT NOT NULL DEFAULT '[]'"),
                         ("precio_total", "REAL"),
                         ("precios_cliente", "TEXT NOT NULL DEFAULT ''"),
                         ("historial", "TEXT NOT NULL DEFAULT '{}'"),
                         ("editor", "TEXT NOT NULL DEFAULT ''"),
                         ("telefono", "TEXT NOT NULL DEFAULT ''"),
                         ("telefonos", "TEXT NOT NULL DEFAULT '[]'"),
                         ("ofertas_cantidades", "TEXT NOT NULL DEFAULT '{}'"),
                         ("reserva_cantidad", "REAL"),
                         ("reserva_moneda", "TEXT NOT NULL DEFAULT 'USD'"),
                         ("reserva_pagada", "INTEGER NOT NULL DEFAULT 0"),
                         ("contrato_pagado", "INTEGER NOT NULL DEFAULT 0"),
                         ("fotos_editar", "INTEGER"),
                         ("factura_ref", "TEXT NOT NULL DEFAULT ''"),
                         ("carpeta", "TEXT NOT NULL DEFAULT ''"),
                         ("carpeta_base", "TEXT NOT NULL DEFAULT ''"),
                         ("carpeta_error", "TEXT NOT NULL DEFAULT ''"),
                         ("portada", "TEXT NOT NULL DEFAULT ''"),
                         ("foto_cliente", "TEXT"),
                         ("trabajadores", "TEXT NOT NULL DEFAULT '[]'")):
        if nombre not in columnas:
            conn.execute(f"ALTER TABLE sesiones ADD COLUMN {nombre} {tipo}")
    # Migración suave v1.9: el número de los envíos y el estado de su
    # copia de fotos (campos solo de la PC; no viajan en la mezcla).
    columnas_env = {r[1] for r in conn.execute("PRAGMA table_info(envios)")}
    for nombre, tipo in (("numero", "INTEGER"),
                         ("extra", "TEXT NOT NULL DEFAULT ''"),
                         ("copia_estado", "TEXT NOT NULL DEFAULT ''"),
                         ("copia_modo", "TEXT NOT NULL DEFAULT 'auto'")):
        if nombre not in columnas_env:
            conn.execute(f"ALTER TABLE envios ADD COLUMN {nombre} {tipo}")
    # Migración suave v1.7: el logo del estudio y las fotos que se
    # editan por oferta.
    for tabla, cols in (("estudios", (("logo", "TEXT NOT NULL DEFAULT ''"),)),
                        ("ofertas", (("fotos", "INTEGER"),))):
        existentes = {r[1] for r in conn.execute(f"PRAGMA table_info({tabla})")}
        for nombre, tipo in cols:
            if nombre not in existentes:
                conn.execute(f"ALTER TABLE {tabla} ADD COLUMN {nombre} {tipo}")
    # Migración suave v1.9.9: la Actividad detallada guarda, además de
    # la frase de siempre, la acción, el registro tocado y el cambio
    # (antes → después), como la auditoría de Cajalis.
    columnas_act = {r[1] for r in conn.execute("PRAGMA table_info(actividad)")}
    for nombre in ("accion", "registro", "cambio"):
        if nombre not in columnas_act:
            conn.execute(
                f"ALTER TABLE actividad ADD COLUMN {nombre}"
                " TEXT NOT NULL DEFAULT ''")
    # Migración suave v1.9.11: la marca de error de la Actividad y su
    # autor (con el sistema de usuarios), y las tablas de cuentas y de
    # sesiones de la ventana de la PC. Las cuentas viven en su propia
    # tabla, fuera de las salvas: restaurar datos nunca las toca.
    if "es_error" not in columnas_act:
        conn.execute(
            "ALTER TABLE actividad ADD COLUMN es_error"
            " INTEGER NOT NULL DEFAULT 0")
    if "autor" not in columnas_act:
        conn.execute(
            "ALTER TABLE actividad ADD COLUMN autor"
            " TEXT NOT NULL DEFAULT ''")
    conn.execute(
        "UPDATE actividad SET es_error=1"
        " WHERE es_error=0 AND accion LIKE 'Error%'")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS usuarios ("
        " id TEXT PRIMARY KEY,"
        " nombre TEXT NOT NULL DEFAULT '',"
        " usuario TEXT NOT NULL DEFAULT '',"
        " verificador TEXT NOT NULL DEFAULT '',"
        " permisos TEXT NOT NULL DEFAULT '{}',"
        " activo INTEGER NOT NULL DEFAULT 1,"
        " es_admin INTEGER NOT NULL DEFAULT 0,"
        " version_seguridad INTEGER NOT NULL DEFAULT 1,"
        " fallos INTEGER NOT NULL DEFAULT 0,"
        " bloqueo_hasta TEXT NOT NULL DEFAULT '',"
        " creado TEXT NOT NULL DEFAULT '',"
        " modificado TEXT NOT NULL DEFAULT '')")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS sesiones_pc ("
        " token TEXT PRIMARY KEY,"
        " usuario_id TEXT NOT NULL DEFAULT '',"
        " creado TEXT NOT NULL DEFAULT '')")
    conn.commit()


# Campos que en la base se guardan como texto JSON y viajan como listas.
CAMPOS_JSON = {"piezas", "ofertas_ids", "ofertas_detalle", "items", "lineas",
               "telefonos", "trabajadores"}


def _norm_telefonos(valor):
    """Los teléfonos de la sesión (v1.5 lista; v1.12 cada uno con su
    nombre): una lista de {nombre, numero}. Los textos viejos se
    normalizan a {nombre: "", numero: texto} sin perder nada, y el
    campo único anterior («telefono») migra como primer número."""
    salida = []
    if isinstance(valor, list):
        for t in valor:
            if isinstance(t, dict):
                nombre = str(t.get("nombre") or "").strip()
                numero = str(t.get("numero") or "").strip()
            else:
                nombre = ""
                numero = str(t or "").strip()
            if numero:
                salida.append({"nombre": nombre, "numero": numero})
    elif isinstance(valor, str) and valor.strip():
        salida.append({"nombre": "", "numero": valor.strip()})
    return salida


def _texto_telefonos(valor):
    """«Mamá · 52345678, Papá · 59876543» para la Actividad (v1.12)."""
    partes = []
    for t in _norm_telefonos(valor):
        partes.append(t["nombre"] + " · " + t["numero"]
                      if t["nombre"] else t["numero"])
    return ", ".join(partes)


def _norm_items(items):
    """Migración v1.2 → v1.2.1: las cosas de una oferta pasan de textos
    sueltos a {nombre, cantidad}; un texto se convierte con cantidad 1."""
    salida = []
    if not isinstance(items, list):
        return salida
    for it in items:
        if isinstance(it, str):
            salida.append({"nombre": it, "cantidad": 1})
        elif isinstance(it, dict):
            c = it.get("cantidad")
            if not isinstance(c, (int, float)) or isinstance(c, bool) or c <= 0:
                c = 1
            salida.append({"nombre": it.get("nombre", ""), "cantidad": c})
    return salida


def _norm_detalle(detalle):
    """El detalle de ofertas guardado en una sesión lleva los mismos items."""
    if not isinstance(detalle, list):
        return detalle
    salida = []
    for o in detalle:
        if isinstance(o, dict) and isinstance(o.get("items"), list):
            o = dict(o, items=_norm_items(o["items"]))
        salida.append(o)
    return salida


def _norm_piezas(piezas):
    """Las piezas de la v1.2 no llevaban cantidad: nace en 1.
    La marca «mia» («La hago yo», v1.9.3) solo se conserva si es
    exactamente True; cualquier otro valor la elimina del dict para
    no ensuciar los datos que viajan en la sincronización. Igual la
    marca «pagada» (v1.9.28, «Presupuesto de impresión»): solo True se
    conserva; ausente es no pagada, salvo sesión Entregada, que se
    cuenta pagada sin guardarlo en la pieza."""
    if not isinstance(piezas, list):
        return piezas
    salida = []
    for p in piezas:
        if isinstance(p, dict):
            p = dict(p)
            c = p.get("cantidad")
            if not isinstance(c, (int, float)) or isinstance(c, bool) or c <= 0:
                p["cantidad"] = 1
            if p.get("mia") is True:
                p["mia"] = True
            else:
                p.pop("mia", None)
            if p.get("pagada") is True:
                p["pagada"] = True
            else:
                p.pop("pagada", None)
        salida.append(p)
    return salida


def _pieza_mia(conn, linea):
    """True si la línea de un envío corresponde a una pieza marcada
    «La hago yo» («mia») en su sesión. La pieza se busca por su id
    (linea.pieza) y también por nombre: linea.pieza coincidiendo con
    el nombre de la pieza, y si linea.pieza viene vacío, por
    linea.nombre. Sin sesión o sin coincidencia, False."""
    if not isinstance(linea, dict):
        return False
    sesion_id = linea.get("sesion_id")
    if not sesion_id:
        return False
    fila = conn.execute(
        "SELECT * FROM sesiones WHERE id=?", (sesion_id,)).fetchone()
    if fila is None:
        return False
    ses = fila_a_dict(fila)
    piezas = ses.get("piezas") or []
    if not isinstance(piezas, list):
        return False
    pieza_ref = linea.get("pieza")
    # Primero la coincidencia directa: por id o por nombre igual a
    # linea.pieza; si linea.pieza viene vacío, manda linea.nombre.
    objetivos = []
    if pieza_ref:
        objetivos.append(pieza_ref)
    else:
        objetivos.append(linea.get("nombre") or "")
    for p in piezas:
        if not isinstance(p, dict) or p.get("mia") is not True:
            continue
        if pieza_ref and p.get("id") and p.get("id") == pieza_ref:
            return True
        if p.get("nombre") and p.get("nombre") in objetivos:
            return True
    # Respaldo para líneas cuyo «pieza» es el id: si ninguna pieza
    # coincidió arriba, se prueba con el nombre de la línea, que en
    # las líneas nacidas de una pieza es el nombre de esa pieza.
    if pieza_ref and linea.get("nombre"):
        for p in piezas:
            if isinstance(p, dict) and p.get("mia") is True \
                    and p.get("nombre") and p.get("nombre") == linea.get("nombre"):
                return True
    return False


def _norm_historial(h):
    """Fechas de paso por estado de una sesión (v1.4): mapa estado → fecha
    ISO (YYYY-MM-DD) en que entró; «agendada» es la clave de sin estado.
    Solo se conservan claves conocidas con una fecha con forma válida;
    lo demás se descarta: jamás se inventa una fecha."""
    if not isinstance(h, dict):
        return {}
    claves = {"agendada"} | {e["id"] for e in ESTADOS_FIJOS}
    salida = {}
    for k, v in h.items():
        if k in claves and isinstance(v, str) and len(v) == 10 \
                and v[4] == "-" and v[7] == "-":
            salida[k] = v
    return salida


def _norm_cantidades(valor):
    """Cantidades contratadas por oferta (reedición v1.5): mapa
    oferta_id → cuántas veces se contrató esa oferta en la sesión.
    Solo se conservan claves de texto con enteros de 1 en adelante;
    lo demás se descarta. Sin mapa (sesiones de la 1.4/1.5 primera
    edición) vale {}: cada oferta marcada cuenta una vez."""
    if not isinstance(valor, dict):
        return {}
    salida = {}
    for k, v in valor.items():
        if not isinstance(k, str) or not k:
            continue
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
            continue
        salida[k] = int(v)
    return salida


def _norm_entero_no_neg(v):
    """Entero de 0 en adelante o None (v1.7): sirve para «fotos» de una
    oferta y «fotos_editar» de una sesión. Lo mal formado se descarta a
    None (sin valor puesto), nunca se inventa un número."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    if v < 0:
        return None
    return int(v)


FORMAS_TRABAJADOR = ("foto", "sesion", "mes")


def _norm_forma(f):
    return f if f in FORMAS_TRABAJADOR else "foto"


def _norm_asignaciones(valor):
    """Asignaciones de trabajadores de una sesión (v1.8): lista de
    {tid, fotos, importe} y, desde la 1.12, «moneda» opcional (la
    moneda elegida para el salario de esa sesión sola; sin ella vale
    la del trabajador). «fotos» es el número de fotos de ese
    trabajador en esa sesión (None = vale el de la sesión) e «importe»
    su salario propio de esa sesión (None = vale el de Configuración).
    Lo mal formado se descarta o se corrige a lo seguro."""
    if not isinstance(valor, list):
        return []
    salida = []
    for a in valor:
        if not isinstance(a, dict):
            continue
        tid = a.get("tid")
        if not isinstance(tid, str) or not tid:
            continue
        fotos = _norm_entero_no_neg(a.get("fotos"))
        imp = a.get("importe")
        if isinstance(imp, bool) or not isinstance(imp, (int, float)) or imp < 0:
            imp = None
        asig = {"tid": tid, "fotos": fotos, "importe": imp}
        if a.get("moneda") in MONEDAS_CODIGOS:
            asig["moneda"] = a["moneda"]
        salida.append(asig)
    # Un trabajador no puede estar dos veces en la misma sesión: si la
    # lista trajera duplicados, manda la última aparición.
    vistos = {}
    for a in salida:
        vistos[a["tid"]] = a
    return list(vistos.values())


def _norm_moneda(m):
    """Moneda válida de la lista de Configuración (v1.9.28); lo demás
    cae a USD, como antes caía lo que no era USD ni CUP."""
    return m if m in MONEDAS_CODIGOS else "USD"


def _norm_numero(v, defecto=0):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return defecto
    return v


def _norm_lineas(lineas):
    """Líneas de un envío (v1.5): cada una {sesion_id, pieza, nombre,
    precio, moneda, cantidad}. «pieza» es el id de la pieza de la sesión
    (o None en las líneas añadidas a mano); la moneda es un código
    de MONEDAS (v1.9.28) y
    la cantidad, un entero de 1 en adelante. Lo mal formado se descarta
    o se corrige a lo seguro, sin inventar datos."""
    if not isinstance(lineas, list):
        return []
    salida = []
    for ln in lineas:
        if not isinstance(ln, dict):
            continue
        c = ln.get("cantidad")
        if not isinstance(c, (int, float)) or isinstance(c, bool) or c <= 0:
            c = 1
        salida.append({
            "sesion_id": ln.get("sesion_id") if isinstance(ln.get("sesion_id"), str) else None,
            "pieza": ln.get("pieza") if isinstance(ln.get("pieza"), str) else None,
            "nombre": ln.get("nombre") if isinstance(ln.get("nombre"), str) else "",
            "precio": _norm_numero(ln.get("precio"), 0),
            "moneda": _norm_moneda(ln.get("moneda")),
            "cantidad": int(c),
        })
    return salida


# Foto del cliente (v1.16): data URL JPEG reducida (~400x400, decenas
# de KB) o None. El tope es del texto completo del data URL: por
# encima se descarta (None), nunca se guarda truncada ni enorme.
MAX_FOTO_CLIENTE = 220000


def _norm_foto_cliente(valor):
    # La marca "sin-foto" (v1.16 corregida): foto quitada a propósito
    # en «Foto del cliente»; el calendario enseña iniciales aunque la
    # sesión conserve su portada para la lista.
    if valor == "sin-foto":
        return valor
    if isinstance(valor, str) and valor.startswith("data:image/") \
            and len(valor) <= MAX_FOTO_CLIENTE:
        return valor
    return None


def _a_db(campo, valor):
    """Convierte un valor entrante al formato de la base de datos."""
    if campo == "forma":
        return _norm_forma(valor)
    if campo in ("fotos", "fotos_editar"):
        return _norm_entero_no_neg(valor)
    if campo == "factura_ref":
        return valor if isinstance(valor, str) else ""
    if campo == "foto_cliente":
        return _norm_foto_cliente(valor)
    if campo in ("logo", "portada"):
        # El logo del estudio (v1.7) y la foto de portada de la sesión
        # (v1.9) viajan como data URL de imagen. Se acepta solo si
        # parece una imagen y no es desmedido.
        if isinstance(valor, str) and valor.startswith("data:image/") \
                and len(valor) <= 900000:
            return valor
        return ""
    if campo == "historial":
        return json.dumps(_norm_historial(valor), ensure_ascii=False)
    if campo == "ofertas_cantidades":
        return json.dumps(_norm_cantidades(valor), ensure_ascii=False)
    if campo == "lineas":
        return json.dumps(_norm_lineas(valor), ensure_ascii=False)
    if campo in ("pagado", "reserva_pagada", "contrato_pagado"):
        return 1 if valor else 0
    if campo in ("moneda", "mensajero_moneda", "reserva_moneda"):
        return _norm_moneda(valor)
    if campo in CAMPOS_JSON:
        if valor is None:
            return "[]"
        if isinstance(valor, str):
            return valor
        if campo == "items":
            valor = _norm_items(valor)
        elif campo == "trabajadores":
            valor = _norm_asignaciones(valor)
        elif campo == "telefonos":
            valor = _norm_telefonos(valor)
        elif campo == "ofertas_detalle":
            valor = _norm_detalle(valor)
        elif campo == "piezas":
            valor = _norm_piezas(valor)
        return json.dumps(valor, ensure_ascii=False)
    if valor is None and campo == "orden":
        return 0   # columna NOT NULL: un registro sin orden entra con 0
    if valor is None and campo not in ("precio", "precio_total", "meta_min",
                                       "meta_max", "estado_id",
                                       "mensajero_cantidad", "reserva_cantidad",
                                       "fotos", "fotos_editar"):
        return ""
    return valor


def fila_a_dict(fila):
    d = {k: fila[k] for k in fila.keys()}
    for c in CAMPOS_JSON:
        if c in d and isinstance(d[c], str):
            try:
                d[c] = json.loads(d[c]) if d[c] else []
            except ValueError:
                d[c] = []
    # Migración al vuelo de datos escritos por la v1.2 (items como textos,
    # piezas sin cantidad): lo que sale del servidor ya va en formato nuevo.
    if "items" in d:
        d["items"] = _norm_items(d["items"])
    if "ofertas_detalle" in d:
        d["ofertas_detalle"] = _norm_detalle(d["ofertas_detalle"])
    if "piezas" in d:
        d["piezas"] = _norm_piezas(d["piezas"])
    # Las líneas de un envío (v1.5) viajan normalizadas, y «pagado»
    # sale como booleano aunque en la base vive como 0/1.
    if "lineas" in d:
        d["lineas"] = _norm_lineas(d["lineas"])
    # Los teléfonos de la sesión (v1.5) viajan como lista; si solo hay
    # el campo único anterior, pasa a ser el primer número. El campo
    # «telefono» sale derivado (el primer número) por compatibilidad.
    if "telefonos" in d:
        tels = _norm_telefonos(d["telefonos"])
        if not tels and d.get("telefono"):
            tels = [{"nombre": "", "numero": str(d["telefono"]).strip()}]
        d["telefonos"] = tels
        d["telefono"] = tels[0]["numero"] if tels else ""
    if "pagado" in d:
        d["pagado"] = bool(d["pagado"])
    # La reserva de la sesión (v1.6): «reserva_pagada» sale como
    # booleano y la moneda es un código de MONEDAS.
    if "reserva_pagada" in d:
        d["reserva_pagada"] = bool(d["reserva_pagada"])
    # Contrato pagado (v1.14): sale como booleano.
    if "contrato_pagado" in d:
        d["contrato_pagado"] = bool(d["contrato_pagado"])
    if "reserva_moneda" in d:
        d["reserva_moneda"] = _norm_moneda(d.get("reserva_moneda"))
    # Fotos que se editan (v1.7): enteros de 0 en adelante o None;
    # la referencia de factura y el logo salen siempre como texto.
    if "fotos" in d:
        d["fotos"] = _norm_entero_no_neg(d.get("fotos"))
    if "fotos_editar" in d:
        d["fotos_editar"] = _norm_entero_no_neg(d.get("fotos_editar"))
    if "factura_ref" in d:
        d["factura_ref"] = d["factura_ref"] if isinstance(d.get("factura_ref"), str) else ""
    if "logo" in d:
        d["logo"] = d["logo"] if isinstance(d.get("logo"), str) else ""
    # Campos solo de la PC (v1.9): la carpeta enlazada de la sesión y
    # su último error de renombre, la portada ligera, y en los envíos
    # el número inmutable con su rótulo y el estado de la copia.
    if "portada" in d:
        d["portada"] = d["portada"] if isinstance(d.get("portada"), str) else ""
    # Foto del cliente (v1.16): data URL reducida o None; una sesión
    # vieja sin el campo sale con None, sin romper nada.
    if "foto_cliente" in d or "cliente" in d:
        d["foto_cliente"] = _norm_foto_cliente(d.get("foto_cliente"))
    if "carpeta" in d:
        d["carpeta"] = d["carpeta"] if isinstance(d.get("carpeta"), str) else ""
    if "carpeta_base" in d:
        d["carpeta_base"] = d["carpeta_base"] if isinstance(d.get("carpeta_base"), str) else ""
    if "carpeta_error" in d:
        d["carpeta_error"] = d["carpeta_error"] if isinstance(d.get("carpeta_error"), str) else ""
    if "numero" in d and "lineas" in d:
        n = d.get("numero")
        d["numero"] = int(n) if isinstance(n, (int, float)) \
            and not isinstance(n, bool) else None
        d["rotulo"] = _rotulo_envio(d["numero"], d.get("fecha")) \
            if d["numero"] else ""
    if "copia_estado" in d:
        d["copia_estado"] = d["copia_estado"] \
            if d.get("copia_estado") in ("pendiente", "hecha", "parcial") else ""
    if "copia_modo" in d:
        d["copia_modo"] = d["copia_modo"] \
            if d.get("copia_modo") in ("auto", "manual") else "auto"
    if "mensajero_cantidad" in d and d["mensajero_cantidad"] is None:
        d["mensajero_cantidad"] = 0
    # Las asignaciones de trabajadores de la sesión (v1.8) viajan
    # normalizadas: solo {tid, fotos, importe} con valores seguros.
    if "trabajadores" in d and "estudio_id" in d:
        d["trabajadores"] = _norm_asignaciones(d["trabajadores"])
    if "forma" in d:
        d["forma"] = _norm_forma(d.get("forma"))
    # Las cantidades por oferta viajan como mapa, no como lista.
    if "ofertas_cantidades" in d:
        c = d["ofertas_cantidades"]
        if isinstance(c, str):
            try:
                c = json.loads(c) if c else {}
            except ValueError:
                c = {}
        d["ofertas_cantidades"] = _norm_cantidades(c)
    # El historial de pasos viaja como mapa, no como lista (v1.4).
    if "historial" in d:
        h = d["historial"]
        if isinstance(h, str):
            try:
                h = json.loads(h) if h else {}
            except ValueError:
                h = {}
        d["historial"] = _norm_historial(h)
    return d


# ------------------------------------------------------------------ actividad
# Registro de sucesos (v1.6): la PC lo guarda completo (con poda a los
# últimos 1000) y lo enseña en su vista «Actividad»; el teléfono guarda
# el suyo y lo manda al sincronizar, pero nunca lo recibe de vuelta.
TIPOS_ACTIVIDAD = {"sesiones", "envios", "precios", "sincronizacion", "sistema"}
ORIGENES_ACTIVIDAD = {"pc", "telefono"}
MAX_ACTIVIDAD = 1000
_MESES_CORTOS = ["ene", "feb", "mar", "abr", "may", "jun",
                 "jul", "ago", "sep", "oct", "nov", "dic"]


# El autor del suceso en curso (v1.9.11): el manejador lo pone al
# empezar cada petición de la ventana de la PC según la sesión
# iniciada; en los hilos sin sesión queda vacío, como antes.
_AUTOR_ACT = threading.local()


def registrar_actividad(conn, origen, tipo, texto, accion="", registro="",
                        cambio="", autor=None, es_error=None):
    """Anota un suceso hecho en la PC. El llamante hace el commit.
    Desde la v1.9.9 el suceso puede llevar su detalle estructurado:
    la acción («Sesión editada»), el registro («Sesión de Manuela») y
    el cambio con el antes y el después, para la tabla de Actividad.
    Desde la v1.9.11 lleva además su marca de error — nace en el dato:
    es error si la acción empieza por «Error» o si el llamante lo
    marca a propósito — y su autor, con el sistema de usuarios."""
    if autor is None:
        autor = getattr(_AUTOR_ACT, "autor", "") or ""
    if es_error is None:
        es_error = 1 if str(accion or "").startswith("Error") else 0
    conn.execute(
        "INSERT OR IGNORE INTO actividad"
        " (id, ts, origen, tipo, texto, accion, registro, cambio,"
        " es_error, autor)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (nuevo_id(), ahora_iso(), origen, tipo, str(texto)[:400],
         str(accion or "")[:80], str(registro or "")[:120],
         str(cambio or "")[:600], 1 if es_error else 0,
         str(autor or "")[:80]),
    )
    conn.execute(
        "DELETE FROM actividad WHERE rowid NOT IN ("
        " SELECT rowid FROM actividad ORDER BY ts DESC, rowid DESC LIMIT ?)",
        (MAX_ACTIVIDAD,),
    )


def _val_act(v):
    """Un valor para la columna Cambio: lo vacío se lee «(vacío)»."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return "(vacío)"
    return str(v)


def _reserva_txt_act(s):
    """La reserva de una sesión como texto corto para la Actividad."""
    c = s.get("reserva_cantidad")
    if not c:
        return "(sin reserva)"
    base = _fmt_moneda(c, s.get("reserva_moneda") or "USD")
    return base + (", pagada" if s.get("reserva_pagada") else ", pendiente")


def _diff_sesion_act(conn, antes, despues, con_piezas=True):
    """Los cambios entre dos versiones de una sesión (dicts de
    fila_a_dict), como frases «campo: antes → después» unidas luego
    con «; ». Solo campos que el usuario toca; el historial interno
    y la carpeta (con sus propios sucesos) no cuentan."""
    cambios = []

    def cmp_txt(campo, rotulo, fmt=None):
        a, b = antes.get(campo), despues.get(campo)
        a = "" if a is None else a
        b = "" if b is None else b
        if a != b:
            fa = fmt(a) if fmt else _val_act(a)
            fb = fmt(b) if fmt else _val_act(b)
            cambios.append(f"{rotulo}: {fa} → {fb}")

    cmp_txt("cliente", "cliente")
    cmp_txt("tipo", "tipo")
    if (antes.get("estudio_id") or "") != (despues.get("estudio_id") or ""):
        def _nom_est(eid):
            if not eid:
                return "(sin estudio)"
            f = conn.execute("SELECT nombre FROM estudios WHERE id=?",
                             (eid,)).fetchone()
            return f["nombre"] if f else "(sin estudio)"
        cambios.append("estudio: " + _nom_est(antes.get("estudio_id")) +
                       " → " + _nom_est(despues.get("estudio_id")))
    cmp_txt("fecha", "fecha", lambda v: _fecha_corta(v) if v else "(sin fecha)")
    cmp_txt("hora", "hora")
    if (antes.get("estado_id") or None) != (despues.get("estado_id") or None):
        cambios.append("estado: " + _nombre_estado(antes.get("estado_id")) +
                       " → " + _nombre_estado(despues.get("estado_id")))
    cmp_txt("editor", "editor")
    tels_a = _texto_telefonos(antes.get("telefonos")) or (antes.get("telefono") or "")
    tels_b = _texto_telefonos(despues.get("telefonos")) or (despues.get("telefono") or "")
    if tels_a != tels_b:
        cambios.append(f"teléfonos: {_val_act(tels_a)} → {_val_act(tels_b)}")
    ra, rb = _reserva_txt_act(antes), _reserva_txt_act(despues)
    if ra != rb:
        cambios.append(f"reserva: {ra} → {rb}")
    if bool(antes.get("contrato_pagado")) != bool(despues.get("contrato_pagado")):
        cambios.append("contrato pagado" if despues.get("contrato_pagado")
                       else "contrato sin pagar")
    if (antes.get("precio_total") or None) != (despues.get("precio_total") or None):
        def _tot(v):
            return "(sin total)" if v is None else _fmt_moneda(v, "USD")
        cambios.append("total: " + _tot(antes.get("precio_total")) +
                       " → " + _tot(despues.get("precio_total")))
    if (antes.get("precios_cliente") or "") != (despues.get("precios_cliente") or ""):
        def _tasa(v):
            return "encendida" if v == "AMBOS" else "apagada"
        cambios.append("tasa del día: " + _tasa(antes.get("precios_cliente")) +
                       " → " + _tasa(despues.get("precios_cliente")))
    # Lo contratado: ofertas que entran, salen o cambian de cantidad.
    def _det(s):
        out = {}
        for x in s.get("ofertas_detalle") or []:
            if isinstance(x, dict) and x.get("nombre"):
                out[x["nombre"]] = x.get("cantidad") or 1
        return out
    da, db = _det(antes), _det(despues)
    for n in db:
        if n not in da:
            cambios.append(f"«{n}» añadida" + (f" ×{db[n]}" if db[n] > 1 else ""))
        elif da[n] != db[n]:
            cambios.append(f"«{n}»: ×{da[n]} → ×{db[n]}")
    for n in da:
        if n not in db:
            cambios.append(f"«{n}» quitada")
    if con_piezas:
        pa = antes.get("piezas") or []
        pb = despues.get("piezas") or []
        if len(pa) != len(pb):
            cambios.append(f"piezas: {len(pa)} → {len(pb)}")
        else:
            por_id = {p.get("id"): p for p in pa if isinstance(p, dict)}
            trans = sum(
                1 for p in pb if isinstance(p, dict)
                and p.get("id") in por_id
                and (por_id[p["id"]].get("estado") or "Pendiente")
                != (p.get("estado") or "Pendiente"))
            if trans:
                cambios.append(
                    "1 pieza cambió de estado" if trans == 1
                    else f"{trans} piezas cambiaron de estado")
    def _nombres_trab(s):
        out = []
        for t in s.get("trabajadores") or []:
            if isinstance(t, dict):
                out.append(t.get("nombre") or t.get("trabajador") or "")
            elif t:
                out.append(str(t))
        return sorted(x for x in out if x)
    ta, tb = _nombres_trab(antes), _nombres_trab(despues)
    if ta != tb:
        cambios.append("trabajadores: " + (", ".join(ta) or "(ninguno)") +
                       " → " + (", ".join(tb) or "(ninguno)"))
    if (antes.get("fotos_editar") or None) != (despues.get("fotos_editar") or None):
        cambios.append("fotos a editar: " + _val_act(antes.get("fotos_editar")) +
                       " → " + _val_act(despues.get("fotos_editar")))
    if (antes.get("notas") or "") != (despues.get("notas") or ""):
        cambios.append("notas editadas")
    if bool(antes.get("portada")) != bool(despues.get("portada")):
        cambios.append("portada puesta" if despues.get("portada")
                       else "portada quitada")
    def _tiene_foto(v):
        return isinstance(v, str) and v.startswith("data:image/")
    if _tiene_foto(antes.get("foto_cliente")) != _tiene_foto(despues.get("foto_cliente")):
        cambios.append("foto del cliente puesta"
                       if _tiene_foto(despues.get("foto_cliente"))
                       else "foto del cliente quitada")
    elif _tiene_foto(antes.get("foto_cliente")) and \
            antes.get("foto_cliente") != despues.get("foto_cliente"):
        cambios.append("foto del cliente cambiada")
    return cambios


def _fusionar_actividad(conn, entrante):
    """Une el registro que llega (del teléfono o de una salva) con el de
    la PC: por id, sin duplicados, y la mezcla en sí no genera sucesos."""
    for ev in entrante.get("actividad") or []:
        if not isinstance(ev, dict):
            continue
        eid, ts = ev.get("id"), ev.get("ts")
        if not (isinstance(eid, str) and eid and isinstance(ts, str)
                and len(ts) >= 10):
            continue
        origen = ev.get("origen") if ev.get("origen") in ORIGENES_ACTIVIDAD \
            else "telefono"
        tipo = ev.get("tipo") if ev.get("tipo") in TIPOS_ACTIVIDAD else "sistema"
        conn.execute(
            "INSERT OR IGNORE INTO actividad"
            " (id, ts, origen, tipo, texto, accion, registro, cambio,"
            " es_error, autor)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (eid, ts, origen, tipo, str(ev.get("texto") or "")[:400],
             str(ev.get("accion") or "")[:80],
             str(ev.get("registro") or "")[:120],
             str(ev.get("cambio") or "")[:600],
             1 if (ev.get("es_error") or
                   str(ev.get("accion") or "").startswith("Error")) else 0,
             str(ev.get("autor") or "")[:80]),
        )
    conn.execute(
        "DELETE FROM actividad WHERE rowid NOT IN ("
        " SELECT rowid FROM actividad ORDER BY ts DESC, rowid DESC LIMIT ?)",
        (MAX_ACTIVIDAD,),
    )


# ------------------------------------------------------- v1.9: envíos numerados
def _fecha_dma(fecha):
    """«9.11.26» desde un «2026-11-09»: día sin cero inicial, mes y
    año a dos dígitos, separados por puntos (el formato de Liesky)."""
    try:
        a, m, d = str(fecha).split("-")
        return f"{int(d)}.{int(m):02d}.{int(a) % 100:02d}"
    except (ValueError, IndexError):
        return ""


def _rotulo_envio(numero, fecha):
    """El nombre de un envío en toda la aplicación: «Envío 12 - 9.11.26»."""
    dma = _fecha_dma(fecha)
    return f"Envío {numero} - {dma}" if dma else f"Envío {numero}"


def migrar_numeros_envios(conn):
    """Migración v1.9: los envíos que ya existían reciben su número
    por orden de creación (el más viejo, el 1) y el contador queda en
    el mayor. Idempotente: si todos tienen número, no toca nada."""
    filas = conn.execute(
        "SELECT id, numero FROM envios ORDER BY creado, rowid").fetchall()
    if not filas:
        return 0
    mayor = 0
    for f in filas:
        if isinstance(f["numero"], int) and f["numero"] > mayor:
            mayor = f["numero"]
    if all(isinstance(f["numero"], int) for f in filas):
        if int(_ajuste(conn, "envio_contador", "0") or 0) < mayor:
            _poner_ajuste(conn, "envio_contador", str(mayor))
            conn.commit()
        return 0
    asignados = 0
    for f in filas:
        if isinstance(f["numero"], int):
            continue
        mayor += 1
        conn.execute("UPDATE envios SET numero=? WHERE id=?", (mayor, f["id"]))
        asignados += 1
    _poner_ajuste(conn, "envio_contador", str(mayor))
    conn.commit()
    return asignados


def _siguiente_numero_envio(conn):
    """El número que toca al crear un envío: el contador solo sube,
    sin saltos; por seguridad se contrasta con el mayor ya usado."""
    try:
        contador = int(_ajuste(conn, "envio_contador", "0") or 0)
    except (TypeError, ValueError):
        contador = 0
    fila = conn.execute("SELECT MAX(numero) AS m FROM envios").fetchone()
    mayor = fila["m"] if fila and isinstance(fila["m"], int) else 0
    n = max(contador, mayor) + 1
    _poner_ajuste(conn, "envio_contador", str(n))
    return n


def _rotulo_envio_de_sesion(conn, sesion_id):
    """El rótulo del envío vivo (no borrado) que tiene piezas de la
    sesión; si hay varios, el creado más tarde. None si no hay."""
    filas = conn.execute(
        "SELECT numero, fecha, lineas FROM envios WHERE borrado=0"
        " ORDER BY creado").fetchall()
    rotulo = None
    for f in filas:
        if not isinstance(f["numero"], int):
            continue
        try:
            lineas = json.loads(f["lineas"] or "[]")
        except ValueError:
            lineas = []
        if any(isinstance(l, dict) and l.get("sesion_id") == sesion_id
               and l.get("pieza") for l in lineas):
            rotulo = _rotulo_envio(f["numero"], f["fecha"])
    return rotulo


# ------------------------------------------- v1.9: carpetas y copia de fotos
# REGLA MÁXIMA DE SEGURIDAD (Liesky, 2026-11-11): este código SOLO
# copia y renombra. Jamás borra, sobrescribe ni hace copia+borrado de
# originales. La única «mudanza» es el paso a «Terminadas», un renombre
# dentro del mismo volumen (os.rename); entre volúmenes, se detiene y
# avisa. Ninguna copia sobrescribe: nombre ocupado, sufijo numérico.
# Cada operación se verifica tras hacerse y queda en la Actividad; ante
# cualquier fallo se detiene, se deja todo como estaba y el error se
# devuelve para enseñarlo (nada en silencio). Solo se tocan carpetas
# enlazadas o elegidas por él en la PC.
_INVALIDOS_FS = '<>:"/\\|?*'
CLAVES_SOLO_PC = {"carpetas_estado", "portadas", "copia_envios",
                  "carpeta_envios", "estructura_nombres", "envio_contador",
                  "usuarios_on", "salva_segunda", "salva_segunda_carpeta",
                  "moneda_1", "moneda_2"}
PIEZAS_ESTRUCTURA = {"fecha", "tamano", "sesion", "envio", "seguido",
                     "original"}
SEPARADORES_ESTRUCTURA = {" · ", " - ", "_", " "}


# Nombres que Windows reserva para dispositivos: un archivo o carpeta
# no puede llamarse así (ni siquiera con extensión: «CON.txt» también
# está prohibido, manda el tallo antes del primer punto).
_RESERVADOS_WIN = {"CON", "PRN", "AUX", "NUL"} | \
    {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}


def _nombre_fs(txt):
    """Un texto seguro como nombre de carpeta o archivo en Windows:
    sin caracteres inválidos ni de control, sin espacios ni puntos al
    final, sin nombres reservados del sistema y con un largo máximo."""
    s = "".join("-" if (c in _INVALIDOS_FS or ord(c) < 32) else c
                for c in str(txt or ""))
    s = re.sub(r"\s+", " ", s).strip().rstrip(". ")
    if not s:
        return "Sin nombre"
    if s.split(".")[0].strip().upper() in _RESERVADOS_WIN:
        # Se marca el tallo («aux» → «aux_») conservando la extensión.
        tallo, sep, resto = s.partition(".")
        s = tallo + "_" + (sep + resto if sep else "")
    if len(s) > 120:
        s = s[:120].rstrip(". ") or "Sin nombre"
    return s


def _sha256(ruta):
    """Huella SHA-256 de un archivo, leído por bloques."""
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1024 * 256), b""):
            h.update(bloque)
    return h.hexdigest()


def _sufijo_estado(nombre_carpeta):
    """Si el nombre de una carpeta ya lleva el sufijo de un estado
    («Nombre (Editando)»), devuelve (nombre limpio, sufijo); si no,
    (nombre, ''). Sirve al enlazar una carpeta ya renombrada."""
    m = re.match(r"^(.*) \(([^()]*)\)\s*$", nombre_carpeta or "")
    if not m:
        return (nombre_carpeta or ""), ""
    suf = m.group(2)
    nombres = {e["nombre"] for e in ESTADOS_FIJOS} | {"Agendada"}
    if suf in nombres or suf.startswith("Enviado a impresión · Envío "):
        return m.group(1).strip(), suf
    return (nombre_carpeta or ""), ""


def _error_carpeta(conn, ses, texto):
    """Deja el error de carpeta visible en la sesión y en la Actividad."""
    msg = str(texto)[:300]
    conn.execute("UPDATE sesiones SET carpeta_error=? WHERE id=?",
                 (msg, ses["id"]))
    registrar_actividad(conn, "pc", "sesiones",
                        "No se pudo con la carpeta de " +
                        _desc_sesion(conn, ses) + " · " + msg)
    conn.commit()
    return {"ok": False, "error": msg}


def _portada_error(datos):
    """Validación visible de la portada en los guardados directos
    (POST/PUT de sesiones): una portada que no es una imagen ligera
    se rechaza con error, no se descarta en silencio. En la mezcla
    manda _a_db, como con el logo."""
    if "portada" not in datos:
        return None
    v = datos.get("portada")
    if v in ("", None):
        return None
    if not isinstance(v, str) or not v.startswith("data:image/"):
        return "la foto de portada no es una imagen válida"
    if len(v) > 900000:
        return "la foto de portada es demasiado grande; elige otra más ligera"
    return None


def _foto_cliente_error(datos):
    """Validación visible de la foto del cliente (v1.16) en los
    guardados directos (POST/PUT de sesiones): si no es una imagen
    reducida se rechaza con error, no se descarta en silencio. En la
    mezcla (sincronización) manda _a_db: lo enorme o inválido entra
    como None y no revienta la base."""
    if "foto_cliente" not in datos:
        return None
    v = datos.get("foto_cliente")
    if v in ("", None, "sin-foto"):
        return None
    if not isinstance(v, str) or not v.startswith("data:image/"):
        return "la foto del cliente no es una imagen válida"
    if len(v) > MAX_FOTO_CLIENTE:
        return ("la foto del cliente es demasiado grande; "
                "elige otra más ligera")
    return None


def _op_carpeta_iniciar(conn, sesion_id, tipo, origen, destino):
    """Diario de operaciones de carpetas (v1.9.1): antes de renombrar
    una carpeta se anota la operación como «pendiente», para poder
    detectar al arrancar si un cierre inesperado la dejó a medias."""
    oid = nuevo_id()
    t = ahora_iso()
    conn.execute(
        "INSERT INTO operaciones_carpetas (id, sesion_id, tipo, origen,"
        " destino, estado, creado, modificado)"
        " VALUES (?, ?, ?, ?, ?, 'pendiente', ?, ?)",
        (oid, sesion_id or "", tipo, origen, destino, t, t))
    conn.commit()
    return oid


def _op_carpeta_marcar(conn, oid, estado, error=""):
    if not oid:
        return
    conn.execute(
        "UPDATE operaciones_carpetas SET estado=?, error=?,"
        " modificado=? WHERE id=?",
        (estado, str(error or "")[:300], ahora_iso(), oid))
    conn.commit()


def recuperar_operaciones_carpetas(conn):
    """Al arrancar: una operación que quedó «pendiente» o «ejecutada»
    sin llegar a «finalizada» es de un cierre inesperado. Nunca se
    rehace a ciegas: se comprueba dónde está de verdad la carpeta, se
    reconcilia la ruta guardada solo si la realidad es clara (está en
    el destino y ya no en el origen), y el aviso queda visible en la
    sesión (carpeta_error) y en la Actividad. Devuelve cuántas había."""
    try:
        pendientes = conn.execute(
            "SELECT * FROM operaciones_carpetas"
            " WHERE estado IN ('pendiente', 'ejecutada')").fetchall()
    except sqlite3.Error:
        return 0
    for op in pendientes:
        en_origen = os.path.isdir(op["origen"])
        en_destino = os.path.isdir(op["destino"])
        if en_destino and not en_origen:
            detalle = "la carpeta quedó ya con su nombre nuevo"
        elif en_origen and not en_destino:
            detalle = "la carpeta quedó con su nombre anterior"
        elif en_origen and en_destino:
            detalle = ("existen la carpeta anterior y la nueva;"
                       " no se toca nada")
        else:
            detalle = ("la carpeta no aparece ni con el nombre"
                       " anterior ni con el nuevo")
        _op_carpeta_marcar(
            conn, op["id"], "interrumpida",
            f"{detalle} · «{op['origen']}» → «{op['destino']}»")
        if op["sesion_id"]:
            fila = conn.execute(
                "SELECT * FROM sesiones WHERE id=?",
                (op["sesion_id"],)).fetchone()
            if fila is not None:
                ses = fila_a_dict(fila)
                if en_destino and not en_origen and \
                        (ses.get("carpeta") or "") == op["origen"]:
                    conn.execute(
                        "UPDATE sesiones SET carpeta=? WHERE id=?",
                        (op["destino"], op["sesion_id"]))
                conn.execute(
                    "UPDATE sesiones SET carpeta_error=? WHERE id=?",
                    ("al cerrarse la aplicación quedó un renombre de"
                     " carpeta a medias: " + detalle, op["sesion_id"]))
                conn.commit()
                registrar_actividad(
                    conn, "pc", "sesiones",
                    "Renombre de carpeta interrumpido · " +
                    _desc_sesion(conn, ses) + " · " + detalle)
                conn.commit()
    return len(pendientes)


def _renombrar_con_reintentos(ruta, destino):
    """os.rename reintentando SOLO ante PermissionError (o un OSError
    con errno 5/13): hasta 6 intentos con esperas cortas crecientes.
    Windows puede negar el renombre un instante porque un programa
    (o el propio proceso, tras un diálogo) está «dentro» de la
    carpeta (WinError 5). Devuelve None si lo logra o el último
    OSError (el de un error no reintentable se devuelve al momento)."""
    esperas = (0.25, 0.5, 0.8, 1.2, 1.8)
    ultimo = None
    for intento in range(6):
        try:
            os.rename(ruta, destino)
            return None
        except PermissionError as e:
            ultimo = e
        except OSError as e:
            if e.errno not in (5, 13):
                return e
            ultimo = e
        if intento < len(esperas):
            time.sleep(esperas[intento])
    return ultimo


def _sincronizar_nombre_carpeta(conn, sesion_id):
    """Deja la carpeta enlazada de la sesión con el nombre que manda
    su estado: «Base (Estado)»; en «Enviado a impresión», con el
    rótulo del envío vivo de la sesión; en «Entregada», se renombra a
    la carpeta hermana «Terminadas» con el nombre base limpio. Solo
    actúa si el interruptor está encendido y hay carpeta enlazada.
    Nunca lanza: devuelve {ok} o {ok: False, error} y lo registra."""
    try:
        if _ajuste(conn, "carpetas_estado") != "1":
            return {"ok": True, "omitido": True}
        fila = conn.execute(
            "SELECT * FROM sesiones WHERE id=? AND borrado=0",
            (sesion_id,)).fetchone()
        if fila is None:
            return {"ok": True}
        ses = fila_a_dict(fila)
        ruta = (ses.get("carpeta") or "").strip()
        base = (ses.get("carpeta_base") or "").strip()
        if not ruta or not base:
            return {"ok": True}
        estado = ses.get("estado_id")
        padre = os.path.dirname(ruta)
        en_terminadas = os.path.basename(padre).lower() == "terminadas"
        if estado == "entregada":
            dir_destino = padre if en_terminadas else os.path.join(padre, "Terminadas")
            nombre = base
        else:
            suf = _nombre_estado(estado) if estado else "Agendada"
            if estado == "enviado-impresion":
                rot = _rotulo_envio_de_sesion(conn, sesion_id)
                if rot:
                    suf = f"Enviado a impresión · {rot}"
            nombre = f"{base} ({suf})"
            dir_destino = os.path.dirname(padre) if en_terminadas else padre
        destino = os.path.join(dir_destino, nombre)
        if os.path.normcase(os.path.normpath(destino)) == \
                os.path.normcase(os.path.normpath(ruta)):
            if ses.get("carpeta_error"):
                conn.execute(
                    "UPDATE sesiones SET carpeta_error='' WHERE id=?",
                    (sesion_id,))
                conn.commit()
            return {"ok": True, "ruta": ruta}
        if not os.path.isdir(ruta):
            return _error_carpeta(
                conn, ses,
                f"la carpeta enlazada ya no está en «{ruta}»; vuelve a"
                " elegirla o quita el enlace")
        if estado == "entregada" and not os.path.isdir(dir_destino):
            try:
                os.makedirs(dir_destino)
                registrar_actividad(
                    conn, "pc", "sesiones",
                    f"Carpeta «Terminadas» creada en «{padre}»")
            except OSError as e:
                return _error_carpeta(
                    conn, ses, f"no se pudo crear la carpeta"
                    f" «Terminadas»: {e}")
        # La mudanza a «Terminadas» es un renombre dentro del mismo
        # volumen: entre unidades distintas, se detiene y avisa.
        if os.path.splitdrive(dir_destino)[0].lower() != \
                os.path.splitdrive(padre)[0].lower() or \
                (os.path.isdir(dir_destino) and os.path.isdir(padre)
                 and os.stat(dir_destino).st_dev != os.stat(padre).st_dev):
            return _error_carpeta(
                conn, ses, "la carpeta «Terminadas» está en otra unidad"
                " de disco; el paso no se hace copiando")
        if os.path.exists(destino):
            return _error_carpeta(
                conn, ses, f"ya existe «{nombre}» en su carpeta; no se"
                " sobrescribe nada")
        oid = _op_carpeta_iniciar(conn, sesion_id, "renombre-estado",
                                  ruta, destino)
        e = _renombrar_con_reintentos(ruta, destino)
        if e is not None:
            _op_carpeta_marcar(conn, oid, "error", str(e))
            return _error_carpeta(
                conn, ses, "Windows no dejó renombrar la carpeta"
                " de esta sesión. Suele pasar cuando un programa"
                " la tiene abierta: Photoshop con una foto de"
                " dentro, o el Explorador de Windows en esa"
                " carpeta. Cierra lo que la tenga abierta y pulsa"
                " «Reintentar»: el estado ya cambió y la carpeta"
                " conserva su nombre anterior mientras tanto.")
        _op_carpeta_marcar(conn, oid, "ejecutada")
        if not os.path.isdir(destino) or os.path.exists(ruta):
            _op_carpeta_marcar(
                conn, oid, "error",
                "el renombre no se pudo comprobar tras hacerlo")
            return _error_carpeta(
                conn, ses, "el renombre no se pudo comprobar; la"
                " carpeta no quedó como se esperaba")
        conn.execute(
            "UPDATE sesiones SET carpeta=?, carpeta_error='' WHERE id=?",
            (destino, sesion_id))
        registrar_actividad(
            conn, "pc", "sesiones",
            f"Carpeta renombrada · «{ruta}» → «{destino}»")
        conn.commit()
        _op_carpeta_marcar(conn, oid, "finalizada")
        return {"ok": True, "ruta": destino}
    except Exception as e:  # nunca romper la petición por una carpeta
        try:
            fila = conn.execute(
                "SELECT * FROM sesiones WHERE id=?", (sesion_id,)).fetchone()
            if fila is not None:
                return _error_carpeta(conn, fila_a_dict(fila),
                                      f"error inesperado: {e}")
        except Exception:
            pass
        return {"ok": False, "error": str(e)}


def _reintentar_renombres_pendientes(conn):
    """Al arrancar (v1.9.5): las sesiones cuyo renombre de carpeta
    quedó con error se reintentan UNA vez. Para entonces el programa
    que tenía la carpeta abierta suele estar cerrado, y el renombre
    se completa solo; si sigue negado, el aviso se queda como está.
    Reutiliza _sincronizar_nombre_carpeta, que verifica el resultado
    y limpia el error cuando el nombre ya coincide."""
    try:
        filas = conn.execute(
            "SELECT id FROM sesiones WHERE borrado=0"
            " AND carpeta != '' AND carpeta_error != ''").fetchall()
    except Exception:
        return 0
    hechos = 0
    for f in filas:
        try:
            res = _sincronizar_nombre_carpeta(conn, f["id"])
            if res.get("ok") and not res.get("omitido"):
                hechos += 1
        except Exception:
            pass
    return hechos


def _estructura_nombres(conn):
    """La estructura elegida por Liesky para nombrar las copias de
    los envíos: piezas ordenadas y separador; por defecto, la de la
    maqueta aprobada (Fecha · Tamaño · Nombre original)."""
    defecto = {"piezas": ["fecha", "tamano", "original"],
               "separador": " · "}
    try:
        e = json.loads(_ajuste(conn, "estructura_nombres", "") or "")
    except ValueError:
        e = None
    if not isinstance(e, dict):
        return defecto
    piezas = [p for p in e.get("piezas") or [] if p in PIEZAS_ESTRUCTURA]
    if not piezas:
        piezas = defecto["piezas"]
    sep = e.get("separador")
    if sep not in SEPARADORES_ESTRUCTURA:
        sep = defecto["separador"]
    return {"piezas": piezas, "separador": sep}


def _nombre_copia(conn, est, envio, linea, ses, origen, seguidos):
    """El nombre de archivo de una copia según la estructura elegida."""
    partes = []
    for p in est["piezas"]:
        if p == "fecha":
            partes.append(_fecha_dma(envio.get("fecha")) or "sin-fecha")
        elif p == "tamano":
            partes.append(_nombre_fs(linea.get("nombre")))
        elif p == "sesion":
            if ses and (ses.get("carpeta_base") or "").strip():
                partes.append(_nombre_fs(ses["carpeta_base"]))
            elif ses:
                nom = (ses.get("cliente") or "").strip() or \
                    (ses.get("tipo") or "").strip() or "Sesión"
                partes.append(_nombre_fs(nom))
            else:
                partes.append("Sesión")
        elif p == "envio":
            partes.append(f"Envío {envio.get('numero')}" if
                          envio.get("numero") else "Envío")
        elif p == "seguido":
            partes.append(f"{seguidos:03d}")
        elif p == "original":
            partes.append(os.path.splitext(
                os.path.basename(origen))[0] or "foto")
    nombre = _nombre_fs(est["separador"].join(x for x in partes if x))
    return nombre


def _fotos_guardadas(conn, envio_id):
    """Las filas de envio_fotos de un envío (lista de dicts)."""
    try:
        filas = conn.execute(
            "SELECT * FROM envio_fotos WHERE envio_id=? ORDER BY rowid",
            (envio_id,)).fetchall()
    except Exception:
        return []
    return [dict(r) for r in filas]


def _guardar_rutas_envio(conn, envio_id, lineas):
    """Sincroniza en envio_fotos las rutas pedidas en «lineas»
    [{sesion_id, pieza, nombre, rutas:[...]}]: añade las rutas nuevas
    como 'pendiente', conserva estado/destino/motivo de las que ya
    estaban y elimina las FILAS (solo filas de la tabla, jamás
    archivos) de cada línea cuya ruta ya no viene. Devuelve las
    filas del envío. El llamante hace el commit."""
    if not isinstance(lineas, list):
        return _fotos_guardadas(conn, envio_id)
    for linea in lineas:
        if not isinstance(linea, dict):
            continue
        sesion_id = linea.get("sesion_id") if isinstance(linea.get("sesion_id"), str) else ""
        pieza = linea.get("pieza") if isinstance(linea.get("pieza"), str) else ""
        nombre = linea.get("nombre") if isinstance(linea.get("nombre"), str) else ""
        rutas = []
        for r in linea.get("rutas") or []:
            if isinstance(r, str) and r.strip() and r not in rutas:
                rutas.append(r)
        existentes = conn.execute(
            "SELECT * FROM envio_fotos WHERE envio_id=? AND sesion_id=?"
            " AND pieza=? AND nombre=?",
            (envio_id, sesion_id, pieza, nombre)).fetchall()
        por_ruta = {r["ruta"]: r for r in existentes}
        for fila in existentes:
            if fila["ruta"] not in rutas:
                conn.execute("DELETE FROM envio_fotos WHERE id=?",
                             (fila["id"],))
        for ruta in rutas:
            if ruta not in por_ruta:
                conn.execute(
                    "INSERT INTO envio_fotos (id, envio_id, sesion_id,"
                    " pieza, nombre, ruta, estado, motivo, destino,"
                    " modificado) VALUES (?, ?, ?, ?, ?, ?, 'pendiente',"
                    " '', '', ?)",
                    (nuevo_id(), envio_id, sesion_id, pieza, nombre,
                     ruta, ahora_iso()))
    return _fotos_guardadas(conn, envio_id)


def _refrescar_copia_estado(conn, envio_id):
    """Recalcula copia_estado desde envio_fotos: sin filas no toca
    nada; todas 'copiada' → 'hecha'; alguna 'copiada' → 'parcial';
    ninguna copiada pero alguna 'fallida' → 'parcial'; todas
    'pendiente' → 'pendiente'. Update directo, sin tocar
    «modificado» (campo solo-PC). Devuelve el estado resultante."""
    filas = _fotos_guardadas(conn, envio_id)
    if not filas:
        fila = conn.execute(
            "SELECT copia_estado FROM envios WHERE id=?",
            (envio_id,)).fetchone()
        return (fila["copia_estado"] or "") if fila is not None else ""
    estados = [f.get("estado") or "pendiente" for f in filas]
    if all(e == "copiada" for e in estados):
        nuevo = "hecha"
    elif any(e == "copiada" for e in estados):
        nuevo = "parcial"
    elif any(e == "fallida" for e in estados):
        nuevo = "parcial"
    else:
        nuevo = "pendiente"
    conn.execute("UPDATE envios SET copia_estado=? WHERE id=?",
                 (nuevo, envio_id))
    return nuevo


def _actualizar_foto_envio(conn, envio_id, linea, ruta, estado, motivo,
                           destino):
    """Pone al día la fila de envio_fotos de una foto (o la crea si
    aún no estaba guardada): estado, motivo y destino."""
    sesion_id = linea.get("sesion_id") if isinstance(linea.get("sesion_id"), str) else ""
    pieza = linea.get("pieza") if isinstance(linea.get("pieza"), str) else ""
    nombre = linea.get("nombre") if isinstance(linea.get("nombre"), str) else ""
    cur = conn.execute(
        "UPDATE envio_fotos SET estado=?, motivo=?, destino=?,"
        " modificado=? WHERE envio_id=? AND sesion_id=? AND pieza=?"
        " AND nombre=? AND ruta=?",
        (estado, motivo or "", destino or "", ahora_iso(), envio_id,
         sesion_id, pieza, nombre, ruta))
    if cur.rowcount == 0:
        conn.execute(
            "INSERT INTO envio_fotos (id, envio_id, sesion_id, pieza,"
            " nombre, ruta, estado, motivo, destino, modificado)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (nuevo_id(), envio_id, sesion_id, pieza, nombre, ruta,
             estado, motivo or "", destino or "", ahora_iso()))


def _copiar_fotos_envio(conn, envio, pedidas):
    """Copia las fotos pedidas de un envío a la carpeta de envíos:
    «Envío N - d.mm.aa» / tipo de foto / nombre según la estructura.
    Solo copias verificadas por tamaño y por huella SHA-256, vía
    archivo temporal en la misma carpeta (nunca se escribe directo
    al nombre final ni se sobrescribe). Si el destino calculado ya
    guarda una copia idéntica (misma huella), cuenta como ya copiada
    y no se duplica: así una copia interrumpida se reanuda sin
    repetir lo hecho (v1.9.1). Desde la v1.9.3 NO se detiene ante
    una foto fallida: la anota en envio_fotos como 'fallida' con su
    motivo y sigue con la siguiente. Devuelve (copiadas, fallos,
    destinos), donde fallos es una lista de dicts
    {'ruta', 'motivo'} (ruta '' en los fallos globales o de línea)."""
    raiz = (_ajuste(conn, "carpeta_envios", "") or "").strip()
    if not raiz:
        return 0, [{"ruta": "", "motivo": "no hay carpeta de envíos puesta en Configuración"}], []
    if not os.path.isdir(raiz):
        return 0, [{"ruta": "", "motivo": f"la carpeta de envíos «{raiz}» no existe"}], []
    rotulo = envio.get("rotulo") or _rotulo_envio(envio.get("numero"),
                                                  envio.get("fecha"))
    dir_envio = os.path.join(raiz, _nombre_fs(rotulo))
    est = _estructura_nombres(conn)
    copiadas, fallos, destinos = 0, [], []
    envio_id = envio.get("id") or ""
    for ped in pedidas or []:
        if not isinstance(ped, dict):
            fallos.append({"ruta": "", "motivo": "una línea pedida ya no está en el envío"})
            continue
        linea_db = None
        for l in envio.get("lineas") or []:
            if (l.get("sesion_id") or None) == (ped.get("sesion_id") or None) \
                    and (l.get("pieza") or None) == (ped.get("pieza") or None) \
                    and (l.get("nombre") or "") == (ped.get("nombre") or ""):
                linea_db = l
                break
        if linea_db is None:
            fallos.append({"ruta": "", "motivo": "una línea pedida ya no está en el envío"})
            continue
        if _pieza_mia(conn, linea_db):
            fallos.append({"ruta": "", "motivo": "esa pieza es «La hago yo»: no entra en envíos"})
            continue
        ses = None
        if linea_db.get("sesion_id"):
            f = conn.execute(
                "SELECT * FROM sesiones WHERE id=?",
                (linea_db["sesion_id"],)).fetchone()
            if f is not None:
                ses = fila_a_dict(f)
        dir_tipo = os.path.join(dir_envio,
                                _nombre_fs(linea_db.get("nombre")))
        rutas = [r for r in (ped.get("rutas") or [])
                 if isinstance(r, str) and r.strip()]
        if not rutas:
            continue
        try:
            os.makedirs(dir_tipo, exist_ok=True)
            # Temporales de una copia cortada (v1.9.4): se retiran
            # antes de contar ni de copiar; son medias copias de la
            # propia aplicación, nunca originales.
            for _x in os.listdir(dir_tipo):
                if _x.startswith(".liclick-"):
                    try:
                        os.remove(os.path.join(dir_tipo, _x))
                    except OSError:
                        pass
            en_carpeta = len([x for x in os.listdir(dir_tipo)
                              if os.path.isfile(os.path.join(dir_tipo, x))])
        except OSError as e:
            fallos.append({"ruta": "", "motivo": f"error con las carpetas de copia: {e}"})
            continue
        # Contador «seguido» (v1.9.4): el siguiente número vive
        # guardado por envío y línea en envio_seguidos. Sin fila
        # guardada (copias de versiones anteriores), se siembra
        # contando lo que ya hay en la carpeta, como hasta ahora.
        usa_seguido = "seguido" in est["piezas"]
        _sid_c = linea_db.get("sesion_id") \
            if isinstance(linea_db.get("sesion_id"), str) else ""
        _pieza_c = linea_db.get("pieza") \
            if isinstance(linea_db.get("pieza"), str) else ""
        _nombre_c = linea_db.get("nombre") \
            if isinstance(linea_db.get("nombre"), str) else ""
        clave_seg = "|".join([_sid_c, _pieza_c, _nombre_c])
        seguidos = en_carpeta
        if usa_seguido and envio_id:
            fila_seg = conn.execute(
                "SELECT siguiente FROM envio_seguidos"
                " WHERE envio_id=? AND clave=?",
                (envio_id, clave_seg)).fetchone()
            if fila_seg is not None:
                seguidos = int(fila_seg["siguiente"]) - 1

        def _consumir_seguido():
            if usa_seguido and envio_id:
                conn.execute(
                    "INSERT INTO envio_seguidos (envio_id, clave,"
                    " siguiente) VALUES (?, ?, ?)"
                    " ON CONFLICT(envio_id, clave) DO UPDATE"
                    " SET siguiente=excluded.siguiente",
                    (envio_id, clave_seg, seguidos + 1))

        for origen in rutas:
            # Ruta sanada (v1.9.8): si la ruta guardada ya no existe
            # —la carpeta de la sesión se renombra sola con cada
            # cambio de estado, y las fotos pudieron elegirse antes
            # de ese cambio—, se busca el archivo por su nombre
            # dentro de la carpeta ACTUAL de la sesión. Solo si hay
            # exactamente uno se copia de ahí y la ruta guardada
            # queda reparada; con cero o con dos o más, no se toca
            # nada y el fallo sigue su curso de siempre.
            if not os.path.isfile(origen) and _sid_c:
                _fs = conn.execute(
                    "SELECT carpeta FROM sesiones WHERE id=?",
                    (_sid_c,)).fetchone()
                _carp = ((_fs["carpeta"] or "").strip()
                         if _fs is not None else "")
                if _carp and os.path.isdir(_carp):
                    _base_o = os.path.basename(origen)
                    _halladas = []
                    for _bd, _ds, _as in os.walk(_carp):
                        if _base_o in _as:
                            _halladas.append(os.path.join(_bd, _base_o))
                    if len(_halladas) == 1:
                        conn.execute(
                            "UPDATE envio_fotos SET ruta=? WHERE"
                            " envio_id=? AND sesion_id=? AND pieza=?"
                            " AND nombre=? AND ruta=?",
                            (_halladas[0], envio_id, _sid_c, _pieza_c,
                             _nombre_c, origen))
                        registrar_actividad(
                            conn, "pc", "envios",
                            f"Ruta reparada · {rotulo}:"
                            f" «{_base_o}» estaba en"
                            f" «{_halladas[0]}»",
                            accion="Ruta reparada", registro=rotulo,
                            cambio=f"«{_base_o}» se encontró en la"
                            " carpeta actual de la sesión")
                        origen = _halladas[0]
            if not os.path.isfile(origen):
                motivo = "ya no está en su sitio"
                fallos.append({"ruta": origen, "motivo": motivo})
                _actualizar_foto_envio(conn, envio_id, linea_db, origen,
                                       "fallida", motivo, "")
                continue
            ext = os.path.splitext(origen)[1]
            try:
                hash_origen = _sha256(origen)
            except OSError:
                # Reintento único (v1.9.8): un acceso momentáneo
                # —disco dormido, archivo agarrado un instante— no
                # debe tumbar la copia a la primera.
                time.sleep(0.4)
                try:
                    hash_origen = _sha256(origen)
                except OSError as e:
                    motivo = f"no se pudo leer: {e}"
                    fallos.append({"ruta": origen, "motivo": motivo})
                    _actualizar_foto_envio(conn, envio_id, linea_db, origen,
                                           "fallida", motivo, "")
                    continue
            # Reanudación firme (v1.9.4): si esta foto ya quedó
            # registrada como copiada en envio_fotos y su copia
            # sigue en su sitio con la misma huella, ya está hecho:
            # no se vuelve a copiar ni gasta número «seguido».
            fila_prev = conn.execute(
                "SELECT destino FROM envio_fotos WHERE envio_id=?"
                " AND sesion_id=? AND pieza=? AND nombre=? AND ruta=?"
                " AND estado='copiada'",
                (envio_id, _sid_c, _pieza_c, _nombre_c,
                 origen)).fetchone()
            if fila_prev is not None and fila_prev["destino"] and \
                    os.path.isfile(fila_prev["destino"]):
                try:
                    if _sha256(fila_prev["destino"]) == hash_origen:
                        copiadas += 1
                        destinos.append(fila_prev["destino"])
                        continue
                except OSError:
                    pass
            seguidos += 1
            nombre = _nombre_copia(conn, est, envio, linea_db, ses,
                                   origen, seguidos)
            # Reanudación (v1.9.1): si el destino calculado —o uno
            # con sufijo— ya guarda una copia idéntica (misma
            # huella), esta foto ya está copiada: no se duplica.
            destino = os.path.join(dir_tipo, nombre + ext)
            k = 2
            ya = None
            while os.path.exists(destino):
                try:
                    if os.path.isfile(destino) and \
                            _sha256(destino) == hash_origen:
                        ya = destino
                        break
                except OSError:
                    pass
                destino = os.path.join(dir_tipo,
                                       f"{nombre} ({k}){ext}")
                k += 1
            if ya is not None:
                copiadas += 1
                destinos.append(ya)
                _consumir_seguido()
                _actualizar_foto_envio(conn, envio_id, linea_db, origen,
                                       "copiada", "", ya)
                registrar_actividad(
                    conn, "pc", "envios",
                    f"Copia ya hecha · {rotulo}:"
                    f" «{os.path.basename(origen)}» ya estaba"
                    f" en «{ya}»")
                continue
            tmp = os.path.join(
                dir_tipo, ".liclick-" + nuevo_id()[:12] + ext)
            # Reintento único (v1.9.8): si la copia falla por un
            # acceso momentáneo, se intenta una segunda vez antes de
            # dar la foto por fallida; el temporal se limpia en cada
            # intento, como siempre.
            _copia_ok = False
            _ultimo_error = None
            for _intento in range(2):
                try:
                    shutil.copyfile(origen, tmp)
                    if os.path.getsize(tmp) != os.path.getsize(origen) \
                            or _sha256(tmp) != hash_origen:
                        raise OSError("la copia no coincide con el"
                                      " original (tamaño o huella)")
                    os.rename(tmp, destino)
                    _copia_ok = True
                    break
                except OSError as e:
                    _ultimo_error = e
                    try:
                        if os.path.exists(tmp):
                            os.remove(tmp)
                    except OSError:
                        pass
                    if _intento == 0:
                        time.sleep(0.4)
            if not _copia_ok:
                motivo = f"no se pudo copiar: {_ultimo_error}"
                fallos.append({"ruta": origen, "motivo": motivo})
                _actualizar_foto_envio(conn, envio_id, linea_db, origen,
                                       "fallida", motivo, "")
                continue
            try:
                verificada = os.path.isfile(destino) and \
                    os.path.getsize(destino) == os.path.getsize(origen) and \
                    _sha256(destino) == hash_origen
            except OSError:
                verificada = False
            if not verificada:
                motivo = "la copia no se pudo comprobar"
                fallos.append({"ruta": origen, "motivo": motivo})
                _actualizar_foto_envio(conn, envio_id, linea_db, origen,
                                       "fallida", motivo, "")
                continue
            copiadas += 1
            destinos.append(destino)
            _consumir_seguido()
            _actualizar_foto_envio(conn, envio_id, linea_db, origen,
                                   "copiada", "", destino)
            registrar_actividad(
                conn, "pc", "envios",
                f"Foto copiada · {rotulo}:"
                f" «{os.path.basename(origen)}» → «{destino}»")
    if copiadas:
        registrar_actividad(
            conn, "pc", "envios",
            f"Fotos copiadas · {rotulo}: {copiadas} foto"
            f"{'s' if copiadas != 1 else ''} a «{dir_envio}»",
            accion="Fotos copiadas", registro=rotulo,
            cambio=f"{copiadas} foto{'s' if copiadas != 1 else ''}"
            f" a «{dir_envio}»")
    if fallos:
        primero = fallos[0].get("motivo") or ""
        registrar_actividad(
            conn, "pc", "envios",
            f"Error al copiar fotos · {rotulo}: {len(fallos)}"
            f" foto{'s' if len(fallos) != 1 else ''} fallaron"
            f" · {primero}",
            accion="Error al copiar fotos", registro=rotulo,
            cambio=f"{len(fallos)} foto"
            f"{'s' if len(fallos) != 1 else ''} fallaron · {primero}")
    conn.commit()
    return copiadas, fallos, destinos


def _limpiar_temporales_copia(conn):
    """Al arrancar (v1.9.4): retira los archivos temporales
    «.liclick-*» que una copia cortada (corte de luz, cierre a
    mitad) haya dejado en la carpeta de envíos. Son medias copias
    creadas por la propia aplicación; jamás un original. Queda
    registrado en la Actividad. Devuelve cuántos se retiraron."""
    raiz = (_ajuste(conn, "carpeta_envios", "") or "").strip()
    if not raiz or not os.path.isdir(raiz):
        return 0
    quitados = 0
    for base, _dirs, archivos in os.walk(raiz):
        for nombre in archivos:
            if nombre.startswith(".liclick-"):
                try:
                    os.remove(os.path.join(base, nombre))
                    quitados += 1
                except OSError:
                    pass
    if quitados:
        registrar_actividad(
            conn, "pc", "sistema",
            "Limpieza al arrancar · se retiraron "
            f"{quitados} archivos temporales de copias"
            " interrumpidas de la carpeta de envíos")
        conn.commit()
    return quitados


def _fmt_usd(n):
    """Espejo del fmtUSD de las interfaces: entero tal cual; con
    decimales, redondeo a dos y coma decimal."""
    v = float(n or 0)
    if v == int(v):
        return f"{int(v)} USD"
    return f"{round(v * 100) / 100}".replace(".", ",") + " USD"


def _fmt_moneda(n, moneda):
    """Espejo del fmtMoneda: los CUP se redondean y separan los miles
    con espacio; los USD van como _fmt_usd; las demás monedas, símbolo
    + cifra con hasta dos decimales y su código (v1.9.28)."""
    if moneda == "CUP":
        entero = int(round(float(n or 0)))
        return f"{entero:,}".replace(",", " ") + " CUP"
    if moneda == "USD":
        return _fmt_usd(n)
    simbolo = MONEDAS_SIMBOLO.get(moneda, "$")
    v = float(n or 0)
    txt = f"{int(v)}" if v == int(v) else f"{round(v * 100) / 100}".replace(".", ",")
    return f"{simbolo}{txt} {moneda}"


def _txt_importe_envio(lineas):
    """El importe de un envío para el registro: totales por moneda sin
    sumarlos jamás; si mezcla monedas, se nombran las que trae."""
    tot = {}
    for ln in _norm_lineas(lineas):
        tot[ln["moneda"]] = tot.get(ln["moneda"], 0) + ln["precio"] * ln["cantidad"]
    if not tot:
        return "sin importe"
    if len(tot) == 1:
        moneda, total = next(iter(tot.items()))
        return f"{_fmt_moneda(total, moneda)} de impresión"
    return "importes en " + " y ".join(tot.keys())


def _desc_sesion(conn, ses):
    """«Quince años de Camila — Estudio Luna»: tipo, cliente y estudio."""
    tipo = (ses.get("tipo") or "").strip()
    cliente = (ses.get("cliente") or "").strip()
    base = f"{tipo} de {cliente}" if tipo and cliente else \
        (f"Sesión de {cliente}" if cliente else "Sesión sin cliente")
    fila = conn.execute("SELECT nombre FROM estudios WHERE id=?",
                        (ses.get("estudio_id") or "",)).fetchone()
    if fila:
        base += f" — {fila['nombre']}"
    return base


def _nombre_estado(estado_id):
    if not estado_id:
        return "Agendada"
    for e in ESTADOS_FIJOS:
        if e["id"] == estado_id:
            return e["nombre"]
    return estado_id


def _pos_estado(estado_id):
    """Posición en la cadena: None (Agendada) es 0 y cada estado fijo
    suma uno; sirve para decir «pasó a» o «volvió a»."""
    if not estado_id:
        return 0
    for i, e in enumerate(ESTADOS_FIJOS):
        if e["id"] == estado_id:
            return i + 1
    return 0


def _fecha_corta(fecha):
    """«9 nov 2026» desde un «2026-11-09»; si no cuadra, tal cual."""
    try:
        a, m, d = str(fecha).split("-")
        return f"{int(d)} {_MESES_CORTOS[int(m) - 1]} {a}"
    except (ValueError, IndexError):
        return str(fecha or "")


def _mapa_estados_viejos(lista):
    """Mapa id viejo → id fijo: primero por nombre; si no coincide, por la
    posición del estado en la lista vieja de su estudio."""
    por_nombre = {e["nombre"].strip().lower(): e["id"] for e in ESTADOS_FIJOS}
    listas = {}
    for x in lista:
        if not x.get("borrado"):
            listas.setdefault(x.get("estudio_id"), []).append(x)
    for k in listas:
        listas[k].sort(key=lambda x: (x.get("orden") or 0))
    mapa = {}
    for x in lista:
        if not x.get("id"):
            continue
        por_nom = por_nombre.get((x.get("nombre") or "").strip().lower())
        if por_nom:
            mapa[x["id"]] = por_nom
            continue
        lst = listas.get(x.get("estudio_id"), [])
        for i, y in enumerate(lst):
            if y.get("id") == x["id"]:
                mapa[x["id"]] = ESTADOS_FIJOS[min(i, len(ESTADOS_FIJOS) - 1)]["id"]
                break
    return mapa


def _estado_fijo(estado_id, mapa):
    """El estado_id que debe guardarse: el fijo tal cual, el mapeado con
    el mapa dado, o None si no se reconoce (la sesión queda agendada)."""
    if not estado_id:
        return None
    if estado_id in IDS_ESTADOS_FIJOS:
        return estado_id
    return mapa.get(estado_id)


def migrar_estados_fijos(conn):
    """Pasa a la cadena fija los estado_id guardados por versiones
    anteriores (eran estados propios de cada estudio). Idempotente: si no
    hay nada que mapear, no toca nada."""
    pendientes = conn.execute(
        "SELECT COUNT(*) AS n FROM sesiones WHERE estado_id IS NOT NULL"
        " AND estado_id NOT IN (%s)" % ",".join("?" * len(IDS_ESTADOS_FIJOS)),
        tuple(IDS_ESTADOS_FIJOS),
    ).fetchone()["n"]
    if not pendientes:
        return 0
    viejos = [dict(r) for r in conn.execute("SELECT * FROM estados").fetchall()]
    mapa = _mapa_estados_viejos(viejos)
    cambios = 0
    for r in conn.execute(
            "SELECT id, estado_id FROM sesiones WHERE estado_id IS NOT NULL").fetchall():
        nuevo = _estado_fijo(r["estado_id"], mapa)
        if nuevo != r["estado_id"]:
            conn.execute("UPDATE sesiones SET estado_id=? WHERE id=?",
                         (nuevo, r["id"]))
            cambios += 1
    conn.commit()
    return cambios


# ---------------------------------------------------------------- meta (v1.8)
# Datos internos del servidor que NO viajan en la sincronización ni en
# la salva: hoy, la fecha/hora local de la última sincronización que el
# teléfono hizo con esta PC (la enseña la interfaz de la PC).
def _meta(conn, clave, defecto=""):
    fila = conn.execute(
        "SELECT valor FROM meta WHERE clave=?", (clave,)
    ).fetchone()
    return fila["valor"] if fila else defecto


def _poner_meta(conn, clave, valor):
    conn.execute(
        "INSERT INTO meta (clave, valor) VALUES (?, ?)"
        " ON CONFLICT(clave) DO UPDATE SET valor=excluded.valor",
        (clave, valor),
    )


# ------------------------------------------------------- trabajadores (v1.8)
def _slug_trabajador(nombre):
    """Id determinista de la migración: «te-» + el nombre en minúsculas
    con todo lo que no sea letra o dígito como guion. El teléfono hace
    la misma cuenta con la misma regla, así las dos migraciones (PC y
    teléfono) crean el MISMO trabajador y al sincronizar no se duplica."""
    s = re.sub(r"[^a-z0-9]+", "-", (nombre or "").strip().lower()).strip("-")
    return s or "sin-nombre"


def migrar_trabajadores(conn):
    """Migración v1.8: el catálogo de editores y la tarifa global del
    editor (ajustes editor_precio/editor_moneda) se convierten en
    trabajadores con rol «Editor» y cobro por foto, y las sesiones que
    tenían editor quedan asignadas a su trabajador conservando sus
    fotos a editar (la asignación sin fotos propias vale las de la
    sesión). Solo corre si la tabla de trabajadores está vacía del
    todo (ni siquiera borrados): si ya hay trabajadores, no toca nada.
    No cambia el «modificado» de las sesiones: es una migración, no una
    edición, y no debe ganar ni perder mezclas por ello."""
    total = conn.execute("SELECT COUNT(*) AS n FROM trabajadores").fetchone()["n"]
    if total:
        return 0
    tarifa_txt = _ajuste(conn, "editor_precio", "")
    try:
        tarifa = float(str(tarifa_txt).replace(",", "."))
        if tarifa < 0:
            tarifa = None
    except (TypeError, ValueError):
        tarifa = None
    moneda = _norm_moneda(_ajuste(conn, "editor_moneda", ""))
    nombres = {}
    for r in conn.execute(
            "SELECT nombre FROM editores WHERE borrado=0").fetchall():
        n = (r["nombre"] or "").strip()
        if n:
            nombres.setdefault(n.lower(), n)
    for r in conn.execute(
            "SELECT DISTINCT editor FROM sesiones WHERE editor != ''").fetchall():
        n = (r["editor"] or "").strip()
        if n:
            nombres.setdefault(n.lower(), n)
    if not nombres:
        return 0
    t = ahora_iso()
    usados = set()
    por_nombre = {}
    creados = 0
    for clave in sorted(nombres):
        nombre = nombres[clave]
        base = "te-" + _slug_trabajador(nombre)
        tid, k = base, 2
        while tid in usados:
            tid = f"{base}-{k}"
            k += 1
        usados.add(tid)
        conn.execute(
            "INSERT INTO trabajadores (id, nombre, rol, forma, precio,"
            " moneda, creado, modificado) VALUES (?, ?, 'Editor', 'foto',"
            " ?, ?, ?, ?)",
            (tid, nombre, tarifa, moneda, t, t),
        )
        por_nombre[clave] = tid
        creados += 1
    for r in conn.execute(
            "SELECT id, editor, trabajadores FROM sesiones").fetchall():
        n = (r["editor"] or "").strip().lower()
        if not n or n not in por_nombre:
            continue
        try:
            actuales = json.loads(r["trabajadores"] or "[]")
        except ValueError:
            actuales = []
        if actuales:
            continue
        conn.execute(
            "UPDATE sesiones SET trabajadores=? WHERE id=?",
            (json.dumps([{"tid": por_nombre[n], "fotos": None,
                          "importe": None}], ensure_ascii=False), r["id"]),
        )
    conn.commit()
    return creados


def estado_completo(conn, con_actividad=False):
    """Todo el estado en un solo JSON: lo usan la interfaz y la
    sincronización. La actividad solo viaja cuando se pide a propósito
    (interfaz de la PC y salva): jamás en la respuesta de sincronizar,
    porque el teléfono registra pero no la enseña."""
    migrar_estados_fijos(conn)
    migrar_trabajadores(conn)
    migrar_numeros_envios(conn)
    ajustes = {
        r["clave"]: r["valor"]
        for r in conn.execute("SELECT clave, valor FROM ajustes").fetchall()
    }
    estudios = [
        fila_a_dict(r)
        for r in conn.execute(
            "SELECT * FROM estudios WHERE borrado=0 ORDER BY orden, creado"
        ).fetchall()
    ]
    tipos = [
        fila_a_dict(r)
        for r in conn.execute(
            "SELECT * FROM tipos WHERE borrado=0 ORDER BY orden, nombre"
        ).fetchall()
    ]
    # Los estados ya no salen de la base: la cadena es fija (v1.3).
    estados = [dict(e, orden=i) for i, e in enumerate(ESTADOS_FIJOS)]
    sesiones = [
        fila_a_dict(r)
        for r in conn.execute(
            "SELECT * FROM sesiones WHERE borrado=0 ORDER BY fecha, hora"
        ).fetchall()
    ]
    ofertas = [
        fila_a_dict(r)
        for r in conn.execute(
            "SELECT * FROM ofertas WHERE borrado=0 ORDER BY nombre"
        ).fetchall()
    ]
    cosas = [
        fila_a_dict(r)
        for r in conn.execute(
            "SELECT * FROM cosas WHERE borrado=0 ORDER BY nombre"
        ).fetchall()
    ]
    editores = [
        fila_a_dict(r)
        for r in conn.execute(
            "SELECT * FROM editores WHERE borrado=0 ORDER BY nombre"
        ).fetchall()
    ]
    # Catálogo de precios de impresión y envíos (v1.5): listas globales,
    # como cosas y editores; viajan en la sincronización y en la salva.
    precios = [
        fila_a_dict(r)
        for r in conn.execute(
            "SELECT * FROM precios WHERE borrado=0 ORDER BY nombre"
        ).fetchall()
    ]
    envios = [
        fila_a_dict(r)
        for r in conn.execute(
            "SELECT * FROM envios WHERE borrado=0 ORDER BY creado"
        ).fetchall()
    ]
    # Trabajadores (v1.8): la lista global de personas con su rol, su
    # forma de cobro y su salario; viaja en la sincronización y la salva.
    trabajadores = [
        fila_a_dict(r)
        for r in conn.execute(
            "SELECT * FROM trabajadores WHERE borrado=0 ORDER BY nombre"
        ).fetchall()
    ]
    estado = {
        "aplicacion": APP_NAME,
        "version": VERSION,
        "ajustes": ajustes,
        "estudios": estudios,
        "tipos": tipos,
        "estados": estados,
        "sesiones": sesiones,
        "ofertas": ofertas,
        "cosas": cosas,
        "editores": editores,
        "trabajadores": trabajadores,
        "precios": precios,
        "envios": envios,
    }
    if con_actividad:
        # Solo para la interfaz de la PC: cuándo sincronizó el teléfono
        # por última vez (hora local de esta PC). No viaja al teléfono.
        estado["ultima_sync_telefono"] = _meta(conn, "ultima_sync_telefono")
        estado["actividad"] = [
            dict(r)
            for r in conn.execute(
                "SELECT id, ts, origen, tipo, texto, accion, registro,"
                " cambio, es_error, autor FROM actividad"
                " ORDER BY ts DESC, rowid DESC"
            ).fetchall()
        ]
    return estado


def sembrar_estudio(conn, estudio_id):
    """Tipos genéricos al crear un estudio. Los estados de edición son
    fijos desde la v1.3: no se siembran por estudio."""
    t = ahora_iso()
    for i, nombre in enumerate(TIPOS_BASE):
        conn.execute(
            "INSERT INTO tipos (id, estudio_id, nombre, orden, modificado)"
            " VALUES (?, ?, ?, ?, ?)",
            (nuevo_id(), estudio_id, nombre, i, t),
        )


def _respaldo_valido(ruta):
    """True si un archivo de respaldo abre como base de SQLite y
    pasa la comprobación de integridad completa."""
    try:
        c = sqlite3.connect(f"file:{ruta}?mode=ro", uri=True)
        try:
            fila = c.execute("PRAGMA integrity_check").fetchone()
            return bool(fila) and fila[0] == "ok"
        finally:
            c.close()
    except sqlite3.Error:
        return False


def respaldo_db(motivo):
    """Copia de la base antes de un cambio grande (sincronizar o
    importar). Desde la v1.9.1 se hace con la API oficial de SQLite
    (Connection.backup), que produce una copia consistente aunque
    la base esté en modo WAL y haya datos aún sin volcar al archivo
    principal — con la copia de archivo anterior esos datos podían
    faltar en el respaldo —. La copia nueva se verifica (apertura e
    integrity_check) y solo entonces entra en la rotación: se
    conservan las últimas 10 copias VÁLIDAS y ninguna anterior se
    borra antes de verificar la nueva. Nunca lanza: si algo falla,
    devuelve None y la operación principal sigue."""
    try:
        if not os.path.exists(RUTA_DB):
            return None
        os.makedirs(DIR_RESPALDOS, exist_ok=True)
        sello = datetime.now().strftime("%Y%m%d-%H%M%S")
        destino = os.path.join(DIR_RESPALDOS,
                               f"datos-{sello}-{motivo}.db")
        if os.path.exists(destino):
            destino = os.path.join(
                DIR_RESPALDOS,
                f"datos-{sello}-{motivo}-{nuevo_id()[:6]}.db")
        origen = sqlite3.connect(RUTA_DB, timeout=TIMEOUT_BD)
        try:
            destino_conn = sqlite3.connect(destino)
            try:
                origen.backup(destino_conn)
            finally:
                destino_conn.close()
        finally:
            origen.close()
        if not _respaldo_valido(destino):
            try:
                os.remove(destino)
            except OSError:
                pass
            return None
        # Rotación (v1.9.4): cada copia se verificó al crearse (la
        # nueva, justo aquí arriba), así que ya no se re-verifican
        # las diez en cada llamada — era un coste que crecía con
        # cada sincronización —. Se conservan las 10 más recientes.
        copias = sorted(
            f for f in os.listdir(DIR_RESPALDOS)
            if f.startswith("datos-") and f.endswith(".db"))
        for vieja in copias[:-10]:  # se conservan las últimas 10 buenas
            try:
                os.remove(os.path.join(DIR_RESPALDOS, vieja))
            except OSError:
                pass
        return destino
    except Exception:
        return None


# ------------------------------------------------------- mantenimiento (v1.9.1)
def _fecha_corte_meses(meses):
    """Fecha (YYYY-MM-DD) de hace «meses» meses: una sesión con fecha
    anterior se considera antigua para el mantenimiento de portadas."""
    hoy = datetime.now().date()
    total = hoy.year * 12 + (hoy.month - 1) - int(meses)
    anio, mes0 = divmod(total, 12)
    mes = mes0 + 1
    if mes == 12:
        primero_siguiente = datetime(anio + 1, 1, 1).date()
    else:
        primero_siguiente = datetime(anio, mes + 1, 1).date()
    ultimo = (primero_siguiente - timedelta(days=1)).day
    return datetime(anio, mes, min(hoy.day, ultimo)).date().isoformat()


def _portadas_antiguas(conn, meses):
    """Sesiones entregadas, con portada y de fecha anterior al corte:
    (corte, [(id, largo_del_data_url), ...])."""
    corte = _fecha_corte_meses(meses)
    filas = conn.execute(
        "SELECT id, LENGTH(portada) AS n FROM sesiones"
        " WHERE borrado=0 AND estado_id='entregada'"
        " AND portada != '' AND fecha != '' AND fecha < ?",
        (corte,)).fetchall()
    return corte, [(f["id"], f["n"] or 0) for f in filas]


def _meses_mantenimiento(datos):
    """La antigüedad elegida en el selector: 6, 12 o 24 meses."""
    try:
        meses = int(datos.get("meses", 12))
    except (TypeError, ValueError):
        return None
    return meses if meses in (6, 12, 24) else None


# ------------------------------------------------------------- salva automática
def _ajuste(conn, clave, defecto=""):
    fila = conn.execute(
        "SELECT valor FROM ajustes WHERE clave=?", (clave,)
    ).fetchone()
    return fila["valor"] if fila else defecto


def _poner_ajuste(conn, clave, valor):
    conn.execute(
        "INSERT INTO ajustes (clave, valor) VALUES (?, ?)"
        " ON CONFLICT(clave) DO UPDATE SET valor=excluded.valor",
        (clave, valor),
    )


def hacer_salva_auto(conn):
    """Escribe el estado completo en la carpeta «salvas» y deja las últimas 10."""
    paquete = estado_completo(conn, con_actividad=True)
    paquete["formato"] = "paquete-sesiones"
    paquete["exportado"] = ahora_iso()
    os.makedirs(DIR_SALVAS, exist_ok=True)
    sello = datetime.now().strftime("%Y-%m-%d-%H%M")
    ruta = os.path.join(DIR_SALVAS, f"Liclick-salva-auto-{sello}.json")
    # Escritura atómica (v1.9.4): primero a un temporal hermano y
    # después el renombre; si la luz se va a mitad, la salva
    # anterior queda intacta y ninguna a medias con el nombre bueno.
    ruta_tmp = ruta + ".tmp"
    with open(ruta_tmp, "w", encoding="utf-8") as f:
        json.dump(paquete, f, ensure_ascii=False, indent=1)
    os.replace(ruta_tmp, ruta)
    copias = sorted(
        x for x in os.listdir(DIR_SALVAS)
        if x.startswith("Liclick-salva-auto-") and x.endswith(".json")
    )
    for vieja in copias[:-10]:  # se conservan las últimas 10
        try:
            os.remove(os.path.join(DIR_SALVAS, vieja))
        except OSError:
            pass
    # Segunda copia fuera de esta PC (v1.9.11): con su deslizador
    # encendido y una carpeta elegida, la misma salva se copia
    # también allí (un pendrive, una carpeta que se sincroniza
    # sola), con la misma rotación de 10. Si la carpeta no está, la
    # salva buena ya está hecha: el fallo se anota en la tarjeta y
    # en la Actividad, nunca bloquea la salva principal. Allí solo
    # se tocan las salvas propias; ningún otro archivo.
    if _ajuste(conn, "salva_segunda") == "1":
        carpeta2 = (_ajuste(conn, "salva_segunda_carpeta", "")
                    or "").strip()
        if carpeta2:
            try:
                os.makedirs(carpeta2, exist_ok=True)
                destino = os.path.join(
                    carpeta2, os.path.basename(ruta))
                if os.path.abspath(destino) != os.path.abspath(ruta):
                    shutil.copyfile(ruta, destino)
                    if os.path.getsize(destino) != os.path.getsize(ruta):
                        raise OSError(
                            "la copia no coincide con la salva")
                    copias2 = sorted(
                        x for x in os.listdir(carpeta2)
                        if x.startswith("Liclick-salva-auto-")
                        and x.endswith(".json"))
                    for vieja in copias2[:-10]:
                        try:
                            os.remove(os.path.join(carpeta2, vieja))
                        except OSError:
                            pass
                _poner_ajuste(conn, "salva_segunda_estado",
                              "bien · " + ahora_iso())
                _poner_ajuste(conn, "salva_segunda_error", "")
            except OSError as e:
                _poner_ajuste(conn, "salva_segunda_estado",
                              "fallo · " + ahora_iso())
                _poner_ajuste(conn, "salva_segunda_error",
                              str(e)[:200])
                registrar_actividad(
                    conn, "pc", "sistema",
                    "La segunda copia de la salva no se pudo hacer"
                    f" · {carpeta2}: {e}",
                    accion="Error en la segunda copia",
                    registro="Salva automática",
                    cambio=str(e)[:200])
        else:
            _poner_ajuste(conn, "salva_segunda_estado", "sin carpeta")
    _poner_ajuste(conn, "ultima_salva_auto", ahora_iso())
    conn.commit()
    return ruta


def comprobar_salva_auto():
    """Si la salva automática está encendida y ya toca, la hace. Devuelve
    True si escribió una salva nueva."""
    conn = conectar()
    try:
        if _ajuste(conn, "salva_auto") != "1":
            return False
        try:
            horas = int(_ajuste(conn, "salva_cada_horas", "24") or 24)
        except (TypeError, ValueError):
            horas = 24
        if horas <= 0:
            horas = 24
        ultima = _ajuste(conn, "ultima_salva_auto")
        toca = True
        if ultima:
            try:
                dt = datetime.fromisoformat(ultima)
                toca = (datetime.now() - dt).total_seconds() >= horas * 3600
            except ValueError:
                toca = True
        if not toca:
            return False
        hacer_salva_auto(conn)
        return True
    finally:
        conn.close()


def hilo_salva_auto():
    """Comprueba al arrancar y después cada minuto si toca hacer la salva."""
    while True:
        try:
            comprobar_salva_auto()
        except Exception:
            pass
        time.sleep(60)


# ------------------------------------------------------------- restauración
def restaurar_salva(conn, datos):
    """Restauración DE VERDAD de una salva (v1.9.4): sustituye los
    datos actuales por los de la salva, en una sola transacción
    (si algo falla, el llamante deshace y no se aplica nada).
    Hasta la 1.9.3, «importar» mezclaba con fusionar aunque la
    interfaz ya dijera «Salva restaurada». El llamante hace ANTES
    el respaldo obligatorio de lo actual y solo llama si salió
    bien, así que siempre hay vuelta atrás.
    Lo que no viaja en la salva y se reinicia: las rutas de fotos
    de los envíos (envio_fotos, solo de esta PC) y los contadores
    «seguido»; los envíos restaurados quedan sin copia registrada
    (sus archivos ya copiados en el disco NO se tocan). El diario
    de operaciones de carpetas tampoco se toca: es la historia
    real de lo que pasó en el disco. Devuelve el conteo por tabla."""
    if not isinstance(datos, dict) or \
            datos.get("formato") != "paquete-sesiones":
        raise ValueError("ese archivo no es una salva de Liclick")
    tablas = ["estudios", "tipos", "sesiones", "ofertas", "cosas",
              "editores", "trabajadores", "precios", "envios"]
    conteo = {}
    for tabla in tablas:
        columnas = [r[1] for r in
                    conn.execute(f"PRAGMA table_info({tabla})")]
        conn.execute(f"DELETE FROM {tabla}")
        n = 0
        for reg in datos.get(tabla) or []:
            if not isinstance(reg, dict) or not reg.get("id"):
                continue
            cols = [c for c in columnas if c in reg]
            valores = [_a_db(c, reg.get(c)) for c in cols]
            conn.execute(
                f"INSERT INTO {tabla} ({', '.join(cols)})"
                f" VALUES ({', '.join('?' * len(cols))})", valores)
            n += 1
        conteo[tabla] = n
    # Ajustes: los de la salva; los solo-PC que la salva no traiga
    # (una salva hecha desde el teléfono no los conoce) se conservan.
    ajustes_salva = datos.get("ajustes") or {}
    previos_pc = {c: _ajuste(conn, c) for c in CLAVES_SOLO_PC}
    conn.execute("DELETE FROM ajustes")
    for clave, valor in ajustes_salva.items():
        _poner_ajuste(conn, clave, valor)
    for clave, valor in previos_pc.items():
        if valor and clave not in ajustes_salva:
            _poner_ajuste(conn, clave, valor)
    # Los usuarios encendidos no se apagan restaurando una salva
    # (v1.9.11): apagarlos es una decisión del administrador en
    # Configuración, no un efecto de restaurar datos del negocio.
    if previos_pc.get("usuarios_on") == "1":
        _poner_ajuste(conn, "usuarios_on", "1")
    # El contador de envíos nunca queda por debajo del mayor
    # número restaurado.
    fila = conn.execute("SELECT MAX(numero) AS m FROM envios").fetchone()
    if fila and fila["m"]:
        try:
            contador = int(_ajuste(conn, "envio_contador", "0") or 0)
        except (TypeError, ValueError):
            contador = 0
        if fila["m"] > contador:
            _poner_ajuste(conn, "envio_contador", str(fila["m"]))
    # Actividad: la de la salva (la restauración misma la anota el
    # llamante después de confirmar).
    conn.execute("DELETE FROM actividad")
    for reg in datos.get("actividad") or []:
        if not isinstance(reg, dict) or not reg.get("id"):
            continue
        conn.execute(
            "INSERT INTO actividad"
            " (id, ts, origen, tipo, texto, accion, registro, cambio,"
            " es_error, autor)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (reg["id"], reg.get("ts") or "",
             reg.get("origen") or "pc", reg.get("tipo") or "sistema",
             reg.get("texto") or "", reg.get("accion") or "",
             reg.get("registro") or "", reg.get("cambio") or "",
             1 if reg.get("es_error") else 0,
             str(reg.get("autor") or "")[:80]))
    conn.execute("DELETE FROM envio_fotos")
    conn.execute("DELETE FROM envio_seguidos")
    conn.execute("UPDATE envios SET copia_estado=''")
    _subir_generacion_datos(conn)
    return conteo


# ------------------------------------------------------------------- mezcla sync
def _generacion_datos(conn):
    """Generación de los datos (v1.9.5): un número que sube
    cuando los datos se sustituyen en bloque (restaurar una
    salva). La sincronización por cambios lo compara: si el
    teléfono trae otra generación, recibe el estado entero."""
    try:
        return int(_meta(conn, "generacion_datos") or "1")
    except (TypeError, ValueError):
        return 1


def _subir_generacion_datos(conn):
    _poner_meta(conn, "generacion_datos",
                str(_generacion_datos(conn) + 1))


def estado_desde(conn, desde):
    """Estado PARCIAL para la sincronización por cambios
    (v1.9.5): solo los registros con «modificado» posterior a
    la marca que trae el teléfono, INCLUIDAS las tumbas
    (borrado=1), para que los borrados también viajen. Los
    ajustes y la cadena de estados van enteros (son pequeños).
    Misma forma que estado_completo."""
    migrar_estados_fijos(conn)
    migrar_trabajadores(conn)
    migrar_numeros_envios(conn)
    ajustes = {
        r["clave"]: r["valor"]
        for r in conn.execute(
            "SELECT clave, valor FROM ajustes").fetchall()
    }
    estados = [dict(e, orden=i)
               for i, e in enumerate(ESTADOS_FIJOS)]

    def _desde(tabla, orden):
        return [
            fila_a_dict(r)
            for r in conn.execute(
                f"SELECT * FROM {tabla} WHERE modificado > ?"
                f" ORDER BY {orden}", (desde,)).fetchall()
        ]

    return {
        "aplicacion": APP_NAME,
        "version": VERSION,
        "ajustes": ajustes,
        "estudios": _desde("estudios", "orden, creado"),
        "tipos": _desde("tipos", "orden, nombre"),
        "estados": estados,
        "sesiones": _desde("sesiones", "fecha, hora"),
        "ofertas": _desde("ofertas", "nombre"),
        "cosas": _desde("cosas", "nombre"),
        "editores": _desde("editores", "nombre"),
        "trabajadores": _desde("trabajadores", "nombre"),
        "precios": _desde("precios", "nombre"),
        "envios": _desde("envios", "creado"),
    }

def fusionar(conn, entrante, origen):
    """
    Mezcla el estado que llega (del teléfono) con el de la PC.
    Regla: por cada registro manda la fecha «modificado» más reciente.
    Si ambos lados cambiaron el mismo registro desde la última vez, cuenta
    como conflicto y gana el más reciente (queda registrado en el resumen).
    Devuelve el resumen de cambios aplicados.
    """
    resumen = {
        "estudios_nuevos": 0, "estudios_cambiados": 0,
        "sesiones_nuevas": 0, "sesiones_cambiadas": 0,
        "config_cambios": 0, "conflictos": 0,
        # Desglose para la Actividad (v1.9.8): los contadores de
        # siempre no cambian; estos se suman en paralelo para poder
        # contar en la Actividad qué trajo la sincronización.
        "envios_nuevos": 0, "envios_cambiados": 0,
        "catalogo_nuevos": 0, "catalogo_cambiados": 0,
        "sesiones_borradas": 0,
        "rechazados": 0,
    }
    _CATALOGO = ("tipos", "ofertas", "cosas", "editores",
                 "trabajadores", "precios")
    tablas = [
        ("estudios", ["nombre", "lugar", "hora", "meta_min", "meta_max", "logo", "orden"]),
        ("tipos", ["estudio_id", "nombre", "orden"]),
        ("ofertas", ["estudio_id", "nombre", "precio", "fotos", "items"]),
        ("cosas", ["nombre"]),
        ("editores", ["nombre"]),
        ("trabajadores", ["nombre", "rol", "forma", "precio", "moneda"]),
        ("precios", ["nombre", "precio", "moneda"]),
        ("envios", ["fecha", "pagado", "mensajero_cantidad",
                    "mensajero_moneda", "lineas"]),
        ("sesiones", ["estudio_id", "fecha", "hora", "tipo", "cliente",
                      "telefono", "telefonos", "notas", "estado_id", "editor",
                      "piezas", "ofertas_ids", "ofertas_detalle",
                      "ofertas_cantidades", "precio_total",
                      "precios_cliente", "historial", "reserva_cantidad",
                      "reserva_moneda", "reserva_pagada", "contrato_pagado",
                      "fotos_editar",
                      "factura_ref", "trabajadores", "portada", "foto_cliente"]),
    ]
    # Carpetas enlazadas antes de la mezcla (v1.9): si el cambio de
    # estado de una sesión llega en esta sincronización, al final se
    # renombra su carpeta guardada en el servidor. El payload jamás
    # trae rutas: «carpeta» y «carpeta_base» ni siquiera están en la
    # lista de campos de la mezcla.
    _antes_carpetas = {
        r["id"]: r["estado_id"]
        for r in conn.execute(
            "SELECT id, estado_id FROM sesiones"
            " WHERE carpeta != '' AND borrado=0").fetchall()
    }
    # Los estado_id que trae el teléfono pueden ser de la cadena vieja
    # (estados propios por estudio, editables): se traducen a la cadena
    # fija con la lista de estados que el propio teléfono manda. La tabla
    # «estados» ya no se fusiona: la cadena es fija y vive en el programa.
    # Marca de la última sincronización con el teléfono (hora
    # local de la PC): separa «lo tocó un solo lado» de «lo tocaron
    # los dos» para contar los conflictos de verdad (v1.9.4).
    marca_sync = _meta(conn, "ultima_sync_telefono") or ""

    def _difiere(campo, entra_raw, actual_raw):
        a = _a_db(campo, entra_raw)
        b = actual_raw
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return float(a) != float(b)
        if campo == "foto_cliente":
            return a != _norm_foto_cliente(b)
        if campo in CAMPOS_JSON:
            try:
                return json.loads(a or "null") != json.loads(b or "null")
            except (ValueError, TypeError):
                pass
        return str(a) != str(b if b is not None else "")

    mapa_sync = _mapa_estados_viejos(entrante.get("estados") or [])
    _usr_on = _ajuste(conn, "usuarios_on") == "1"
    _cache_usr = {}
    rechazados_detalle = {}
    for tabla, campos in tablas:
        for reg in entrante.get(tabla, []):
            if tabla == "sesiones" and "trabajadores" not in reg:
                # Un teléfono aún en la 1.7 no conoce las asignaciones:
                # su lista de campos no debe pisar las que la migración
                # de la PC ya puso en la sesión.
                campos_reg = [c for c in campos if c != "trabajadores"]
            else:
                campos_reg = campos
            if tabla == "sesiones" and "portada" not in reg:
                # Un teléfono aún en la 1.8 no conoce la portada (v1.9):
                # su copia de la sesión no debe borrar la que haya.
                campos_reg = [c for c in campos_reg if c != "portada"]
            if tabla == "sesiones" and "foto_cliente" not in reg:
                # Un teléfono aún en la 1.15 no conoce la foto del
                # cliente (v1.16): su copia no debe borrar la que haya.
                campos_reg = [c for c in campos_reg if c != "foto_cliente"]
            if tabla == "sesiones" and reg.get("estado_id"):
                reg = dict(reg, estado_id=_estado_fijo(reg["estado_id"], mapa_sync))
            if tabla == "sesiones" and ("telefono" in reg or "telefonos" in reg):
                # Teléfonos de la sesión (v1.5): la lista manda; el campo
                # único viaja derivado. Si solo viene el campo único,
                # pasa a ser el primer (y único) número de la lista.
                reg = dict(reg)
                tels = _norm_telefonos(reg.get("telefonos"))
                if not tels and reg.get("telefono"):
                    tels = [{"nombre": "",
                             "numero": str(reg["telefono"]).strip()}]
                reg["telefonos"] = tels
                reg["telefono"] = tels[0]["numero"] if tels else ""
            rid = reg.get("id")
            if not rid:
                continue
            actual = conn.execute(
                f"SELECT * FROM {tabla} WHERE id=?", (rid,)
            ).fetchone()
            # Revalidación de permisos (v1.9.11): con los usuarios
            # encendidos, un cambio del teléfono firmado por una
            # cuenta sin el permiso que toca NO se aplica: la PC
            # conserva su versión y le devuelve el registro con
            # sello nuevo para que el teléfono lo recupere; el
            # rechazo queda contado y anotado como error.
            if _usr_on and tabla in SECCION_DE_TABLA:
                _autor_id = reg.get("_autor")
                _fu = None
                if _autor_id:
                    if _autor_id not in _cache_usr:
                        _cache_usr[_autor_id] = _fila_usuario(
                            conn, _autor_id)
                    _fu = _cache_usr[_autor_id]
                _aplicaria = actual is None or \
                    str(reg.get("modificado") or "") > \
                    str(actual["modificado"] or "")
                if _fu is not None and not _fu["es_admin"] \
                        and _aplicaria:
                    if actual is None:
                        _nec = "crear"
                    elif reg.get("borrado") and not actual["borrado"]:
                        _nec = "borrar"
                    else:
                        _nec = "editar"
                    if not _puede(_fu, SECCION_DE_TABLA[tabla], _nec):
                        if actual is not None:
                            conn.execute(
                                f"UPDATE {tabla} SET modificado=?"
                                " WHERE id=?", (ahora_iso(), rid))
                        resumen["rechazados"] += 1
                        rechazados_detalle.setdefault(
                            tabla, []).append(rid)
                        registrar_actividad(
                            conn, "pc",
                            tabla if tabla in TIPOS_ACTIVIDAD
                            else "sistema",
                            f"Cambio rechazado por permisos · "
                            f"{_fu['nombre']} intentó {_nec} sin "
                            f"permiso",
                            accion="Cambio rechazado",
                            registro=str(reg.get("cliente") or
                                         reg.get("nombre") or tabla),
                            cambio=f"Cuenta «{_fu['usuario']}», sin "
                                   f"permiso de {_nec} en "
                                   f"{SECCION_DE_TABLA[tabla]}",
                            autor=_fu["nombre"], es_error=1)
                        continue
            if actual is None:
                cols = ["id"] + campos_reg + ["creado", "modificado", "borrado"] \
                    if tabla in ("estudios", "sesiones", "envios", "trabajadores") else \
                    ["id"] + campos_reg + ["modificado", "borrado"]
                valores = []
                for c in cols:
                    if c == "id":
                        valores.append(rid)
                    elif c == "borrado":
                        valores.append(1 if reg.get("borrado") else 0)
                    else:
                        valores.append(_a_db(c, reg.get(c)))
                conn.execute(
                    f"INSERT INTO {tabla} ({', '.join(cols)})"
                    f" VALUES ({', '.join('?' * len(cols))})",
                    valores,
                )
                if tabla == "envios":
                    # Número del envío (v1.9): si el que llega no trae
                    # número o el suyo ya lo tiene otro envío (creados
                    # a la vez sin conexión en la PC y en el teléfono),
                    # el servidor le da el siguiente libre; el choque
                    # queda registrado. Y si la copia de fotos está
                    # encendida, el envío nacido fuera de la PC queda
                    # con la copia pendiente de completar en la PC.
                    n_reg = reg.get("numero")
                    n_ok = isinstance(n_reg, int) \
                        and not isinstance(n_reg, bool) and n_reg > 0
                    if n_ok:
                        choque = conn.execute(
                            "SELECT COUNT(*) AS n FROM envios"
                            " WHERE numero=? AND id != ?",
                            (n_reg, rid)).fetchone()["n"]
                        n_ok = not choque
                    if n_ok:
                        conn.execute(
                            "UPDATE envios SET numero=? WHERE id=?",
                            (n_reg, rid))
                        try:
                            _cont = int(_ajuste(conn, "envio_contador", "0") or 0)
                        except (TypeError, ValueError):
                            _cont = 0
                        if n_reg > _cont:
                            _poner_ajuste(conn, "envio_contador", str(n_reg))
                    else:
                        n_nuevo = _siguiente_numero_envio(conn)
                        conn.execute(
                            "UPDATE envios SET numero=? WHERE id=?",
                            (n_nuevo, rid))
                        if isinstance(n_reg, int) \
                                and not isinstance(n_reg, bool):
                            registrar_actividad(
                                conn, "pc", "envios",
                                f"Número de envío reasignado · dos envíos"
                                f" traían el {n_reg}; el creado después"
                                f" queda como {_rotulo_envio(n_nuevo, reg.get('fecha'))}")
                    if _ajuste(conn, "copia_envios") == "1" and \
                            (_ajuste(conn, "carpeta_envios", "") or "").strip():
                        conn.execute(
                            "UPDATE envios SET copia_estado='pendiente'"
                            " WHERE id=?", (rid,))
                if tabla == "estudios":
                    resumen["estudios_nuevos"] += 1
                elif tabla == "sesiones":
                    resumen["sesiones_nuevas"] += 1
                    if reg.get("borrado"):
                        resumen["sesiones_borradas"] += 1
                elif tabla == "envios":
                    resumen["envios_nuevos"] += 1
                    resumen["config_cambios"] += 1
                elif tabla in _CATALOGO:
                    resumen["catalogo_nuevos"] += 1
                    resumen["config_cambios"] += 1
                else:
                    resumen["config_cambios"] += 1
                continue
            mod_entra = reg.get("modificado", "")
            mod_actual = actual["modificado"]
            # Conflicto de verdad (v1.9.4): ambos lados tocaron el
            # registro desde la última sincronización y el contenido
            # difiere. Hasta la 1.9.3 el contador «conflictos» del
            # resumen existía pero jamás se incrementaba. Gane quien
            # gane por «modificado», el conflicto queda contado.
            if marca_sync and mod_entra > marca_sync and \
                    mod_actual > marca_sync and \
                    any(_difiere(c, reg.get(c), actual[c])
                        for c in campos_reg):
                resumen["conflictos"] += 1
            if mod_entra > mod_actual:
                sets = ", ".join(f"{c}=?" for c in campos_reg)
                valores = [_a_db(c, reg.get(c)) for c in campos_reg]
                valores += [mod_entra, 1 if reg.get("borrado") else 0, rid]
                conn.execute(
                    f"UPDATE {tabla} SET {sets}, modificado=?, borrado=? WHERE id=?",
                    valores,
                )
                if tabla == "envios" and "lineas" in campos_reg \
                        and actual["copia_estado"] == "hecha" \
                        and _a_db("lineas", reg.get("lineas")) != (actual["lineas"] or "[]"):
                    # Las líneas cambiaron tras la copia: las fotos
                    # copiadas ya no son las del envío; vuelve a
                    # pendiente para rehacerla en la PC.
                    conn.execute(
                        "UPDATE envios SET copia_estado='pendiente'"
                        " WHERE id=?", (rid,))
                if tabla == "estudios":
                    resumen["estudios_cambiados"] += 1
                elif tabla == "sesiones":
                    resumen["sesiones_cambiadas"] += 1
                    if reg.get("borrado") and not actual["borrado"]:
                        resumen["sesiones_borradas"] += 1
                elif tabla == "envios":
                    resumen["envios_cambiados"] += 1
                    resumen["config_cambios"] += 1
                elif tabla in _CATALOGO:
                    resumen["catalogo_cambiados"] += 1
                    resumen["config_cambios"] += 1
                else:
                    resumen["config_cambios"] += 1
    ajustes_entran = entrante.get("ajustes", {})
    if ajustes_entran:
        for clave, valor in ajustes_entran.items():
            if clave in CLAVES_SOLO_PC:
                # Configuración solo de la PC (v1.9): lo que el
                # teléfono traiga de estas claves se ignora; la PC
                # manda y su contador de envíos jamás retrocede.
                continue
            conn.execute(
                "INSERT INTO ajustes (clave, valor) VALUES (?, ?)"
                " ON CONFLICT(clave) DO UPDATE SET valor=excluded.valor",
                (clave, valor),
            )
    # La actividad (v1.6) se une por id, sin contar como cambio de datos.
    _fusionar_actividad(conn, entrante)
    migrar_estados_fijos(conn)
    # Carpetas tras la mezcla (v1.9): las sesiones cuyo estado cambió
    # en esta sincronización renombran su carpeta enlazada, y las que
    # están en «Enviado a impresión» refrescan el rótulo del envío (por
    # si el envío llegó en esta misma mezcla). El renombre solo usa la
    # ruta guardada en el servidor, nunca una del payload.
    for _sid, _est_antes in _antes_carpetas.items():
        _f = conn.execute(
            "SELECT estado_id FROM sesiones WHERE id=?", (_sid,)).fetchone()
        if _f is not None and _f["estado_id"] != _est_antes:
            _sincronizar_nombre_carpeta(conn, _sid)
    for _r in conn.execute(
            "SELECT id FROM sesiones WHERE carpeta != ''"
            " AND estado_id='enviado-impresion' AND borrado=0").fetchall():
        _sincronizar_nombre_carpeta(conn, _r["id"])
    if rechazados_detalle:
        resumen["rechazados_detalle"] = rechazados_detalle
    conn.commit()
    return resumen



# ------------------------------------------------- usuarios (v1.9.11)
# El sistema de usuarios y permisos del diseño cerrado: nace
# apagado (ajuste «usuarios_on») y, apagado, Liclick se comporta
# exactamente como siempre. Las cuentas se crean solo desde la PC;
# las contraseñas se guardan como verificador PBKDF2-HMAC-SHA256
# con sal por cuenta — formato «pbkdf2-sha256$iteraciones$sal$hash»
# en hexadecimal, el mismo que comprueba el teléfono en JavaScript
# — y nunca viajan en claro. La PC es el juez: comprueba el permiso
# en cada operación y revalida lo que llega en la sincronización.
ITER_PBKDF2 = 60000
SECCIONES_USUARIOS = ["panel", "sesiones", "edicion", "revision",
                      "impresion", "cierre", "actividad",
                      "configuracion"]
ACCIONES_USUARIO = ["ver", "crear", "editar", "borrar"]
SECCION_DE_ESTADO = {None: "sesiones", "por-editar": "edicion",
                     "editando": "edicion", "para-revisar": "revision",
                     "revisadas": "revision",
                     "enviado-impresion": "impresion",
                     "entregada": "impresion"}
SECCION_DE_TABLA = {"sesiones": "sesiones", "envios": "impresion",
                    "estudios": "configuracion",
                    "tipos": "configuracion",
                    "ofertas": "configuracion",
                    "cosas": "configuracion",
                    "editores": "configuracion",
                    "trabajadores": "configuracion",
                    "precios": "configuracion"}


def _verificador(contrasena, iteraciones=ITER_PBKDF2):
    sal = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", str(contrasena).encode("utf-8"),
                             sal, int(iteraciones))
    return f"pbkdf2-sha256${int(iteraciones)}${sal.hex()}${dk.hex()}"


def _comprobar_verificador(contrasena, guardado):
    try:
        algo, iters, sal_hex, dk_hex = str(guardado).split("$")
        if algo != "pbkdf2-sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256",
                                 str(contrasena).encode("utf-8"),
                                 bytes.fromhex(sal_hex), int(iters))
        return hmac.compare_digest(dk.hex(), dk_hex)
    except (ValueError, TypeError):
        return False


def _permisos_norm(permisos, es_admin=False):
    """La matriz completa y coherente: crear, editar o borrar
    exigen ver; sin ver, lo demás se apaga solo. El administrador
    lo tiene todo siempre."""
    salida = {}
    base = permisos if isinstance(permisos, dict) else {}
    for sec in SECCIONES_USUARIOS:
        p = base.get(sec) or {}
        fila = {a: bool(p.get(a)) for a in ACCIONES_USUARIO}
        if es_admin:
            fila = {a: True for a in ACCIONES_USUARIO}
        elif fila["crear"] or fila["editar"] or fila["borrar"]:
            # Crear, editar o borrar exigen ver: si alguno viene
            # encendido, ver se enciende con él (la misma cascada
            # que hacen los deslizadores en la PC y el teléfono).
            fila["ver"] = True
        salida[sec] = fila
    return salida


def _usuario_publico(fila, con_verificador=False):
    d = {
        "id": fila["id"], "nombre": fila["nombre"],
        "usuario": fila["usuario"], "activo": bool(fila["activo"]),
        "es_admin": bool(fila["es_admin"]),
        "permisos": _permisos_norm(
            json.loads(fila["permisos"] or "{}"),
            bool(fila["es_admin"])),
        "version_seguridad": fila["version_seguridad"],
    }
    if con_verificador:
        d["verificador"] = fila["verificador"]
    return d


def _usuario_norm(usuario):
    """El nombre de usuario no distingue mayúsculas: se compara
    siempre en minúsculas (el guardado conserva lo escrito)."""
    return str(usuario or "").strip().casefold()


def _fila_por_usuario(conn, usuario):
    return conn.execute(
        "SELECT * FROM usuarios WHERE LOWER(usuario)=?",
        (_usuario_norm(usuario),)).fetchone()


def _usuario_ocupado(conn, usuario, excluir_id=None):
    if excluir_id:
        return conn.execute(
            "SELECT COUNT(*) AS n FROM usuarios"
            " WHERE LOWER(usuario)=? AND id<>?",
            (_usuario_norm(usuario), excluir_id)
        ).fetchone()["n"] > 0
    return conn.execute(
        "SELECT COUNT(*) AS n FROM usuarios WHERE LOWER(usuario)=?",
        (_usuario_norm(usuario),)).fetchone()["n"] > 0


def _cuantos_admins(conn):
    return conn.execute(
        "SELECT COUNT(*) AS n FROM usuarios WHERE es_admin=1"
    ).fetchone()["n"]


def _fila_usuario(conn, usuario_id):
    if not usuario_id:
        return None
    return conn.execute("SELECT * FROM usuarios WHERE id=?",
                        (usuario_id,)).fetchone()


def _admin_usuario(conn):
    return conn.execute(
        "SELECT * FROM usuarios WHERE es_admin=1 ORDER BY creado"
    ).fetchone()


def _puede(fila, seccion, accion):
    if fila is None or not fila["activo"]:
        return False
    if fila["es_admin"]:
        return True
    perms = _permisos_norm(json.loads(fila["permisos"] or "{}"))
    return bool(perms.get(seccion, {}).get(accion))


def _usuarios_sync(conn):
    """Lo que viaja al teléfono en la sincronización con los
    usuarios encendidos: la cuenta, su verificador (nunca la
    contraseña), sus permisos y su versión de seguridad."""
    return [
        _usuario_publico(r, con_verificador=True)
        for r in conn.execute(
            "SELECT * FROM usuarios ORDER BY creado").fetchall()
    ]


def _cerrar_sesiones_pc_de(conn, usuario_id):
    conn.execute("DELETE FROM sesiones_pc WHERE usuario_id=?",
                 (usuario_id,))
    for tk in [k for k, v in Manejador._TOKENS_MEM.items()
               if v == usuario_id]:
        del Manejador._TOKENS_MEM[tk]


# ----------------------------------------------------------------------- servidor
class Manejador(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def end_headers(self):
        # CORS (2ª reedición de la v1.3): la aplicación del teléfono es una
        # página file:// (origen «null») y su sincronización es un fetch que
        # exige «Access-Control-Allow-Origin» en TODAS las respuestas; sin
        # la cabecera, el webview bloquea la respuesta aunque el servidor
        # conteste bien (el ping en el navegador sí se veía, porque una
        # navegación GET no pasa por CORS). Se añade aquí, en el único
        # punto por el que salen todas las respuestas, sin duplicarla si
        # quien responde ya la puso (caso de do_OPTIONS).
        if not any(h.startswith(b"Access-Control-Allow-Origin")
                   for h in self._headers_buffer):
            self.send_header("Access-Control-Allow-Origin", "*")
        super().end_headers()

    def do_OPTIONS(self):
        # Preflight del fetch del teléfono (POST con Content-Type
        # application/json desde file://): el webview manda antes un
        # OPTIONS y, si no recibe estos permisos, ni siquiera manda la
        # petición de verdad — la sincronización moría aquí en silencio.
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Liclick-Sesion")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _es_local(self):
        """True si la petición viene de esta misma PC. Las rutas que
        tocan carpetas y archivos (v1.9) solo se atienden desde la
        interfaz local de la PC: el teléfono sincroniza datos, jamás
        rutas, y nunca puede disparar copias ni renombres directos."""
        try:
            return self.client_address[0] in ("127.0.0.1", "::1")
        except Exception:
            return False


    # ----- Sesión de la ventana y puerta de permisos (v1.9.11)
    _TOKENS_MEM = {}

    def _usuario_actual(self, conn):
        """La cuenta con la sesión iniciada en esta ventana, por la
        cabecera X-Liclick-Sesion: el token vive en la tabla
        sesiones_pc si la sesión se dejó iniciada, o en memoria si
        es solo de esta vez (al cerrar el programa, se acaba)."""
        token = (self.headers.get("X-Liclick-Sesion") or "").strip()
        if not token:
            return None
        uid = None
        fila = conn.execute(
            "SELECT usuario_id FROM sesiones_pc WHERE token=?",
            (token,)).fetchone()
        if fila:
            uid = fila["usuario_id"]
        elif token in Manejador._TOKENS_MEM:
            uid = Manejador._TOKENS_MEM[token]
        usr = _fila_usuario(conn, uid) if uid else None
        if usr is not None and not usr["activo"]:
            usr = None
        if usr is not None:
            _AUTOR_ACT.autor = usr["nombre"]
        return usr

    def _admin_actual(self, conn):
        usr = self._usuario_actual(conn)
        if usr is None or not usr["es_admin"]:
            self._json({"error": "Solo el administrador puede "
                                 "hacer eso", "sin_permiso": True},
                       403)
            return None
        return usr

    def _puerta(self, conn, metodo, ruta, datos):
        """El juez de la PC (v1.9.11): con los usuarios apagados no
        frena nada; encendidos, cada escritura exige la sesión
        iniciada y el permiso que toca, comprobado aquí, en el
        servidor, operación a operación. True = puede seguir."""
        _AUTOR_ACT.autor = ""
        if ruta.startswith("/api/usuarios") or \
                ruta in ("/api/ping", "/api/sincronizar") or \
                ruta.startswith("/api/fs/"):
            return True
        if _ajuste(conn, "usuarios_on") != "1":
            return True
        usr = self._usuario_actual(conn)
        if usr is None:
            self._json({"error": "Inicia sesión para hacer "
                                 "cambios", "sin_sesion": True}, 403)
            return False
        if usr["es_admin"]:
            return True
        datos = datos or {}
        seccion = accion = None
        if ruta == "/api/sesiones" and metodo == "POST":
            seccion, accion = "sesiones", "crear"
        elif ruta.startswith("/api/sesiones/"):
            seccion, accion = "sesiones", (
                "borrar" if metodo == "DELETE" else "editar")
            if metodo == "PUT" and "estado_id" in datos:
                rid = ruta.split("/")[3]
                fila = conn.execute(
                    "SELECT estado_id FROM sesiones WHERE id=?",
                    (rid,)).fetchone()
                if fila is not None and \
                        fila["estado_id"] != datos.get("estado_id"):
                    seccion = SECCION_DE_ESTADO.get(
                        datos.get("estado_id"), "sesiones")
        elif ruta.startswith("/api/envios"):
            seccion, accion = "impresion", {
                "POST": "crear", "DELETE": "borrar"}.get(
                metodo, "editar")
        elif ruta == "/api/ajustes" and metodo == "PUT":
            seccion, accion = "configuracion", "editar"
        elif ruta == "/api/importar" or \
                ruta.startswith("/api/mantenimiento/"):
            seccion, accion = "configuracion", "editar"
        elif ruta == "/api/exportar":
            seccion, accion = "configuracion", "ver"
        elif metodo in ("POST", "PUT", "DELETE"):
            seccion, accion = "configuracion", {
                "POST": "crear", "DELETE": "borrar"}.get(
                metodo, "editar")
        if seccion and not _puede(usr, seccion, accion):
            self._json(
                {"error": f"Tu cuenta no tiene permiso de {accion}"
                          f" en {seccion}", "sin_permiso": True},
                403)
            return False
        return True

    def _json(self, datos, codigo=200):
        cuerpo = json.dumps(datos, ensure_ascii=False).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def _leer_json(self):
        largo = int(self.headers.get("Content-Length", 0))
        if not largo:
            return {}
        try:
            return json.loads(self.rfile.read(largo).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return {}

    def do_GET(self):
        ruta = urlparse(self.path).path
        if ruta.startswith("/api/") and \
                ruta not in ("/api/ping", "/api/sincronizar") and \
                not self._es_local():
            # v1.9.4: lo que el teléfono no usa (solo llama a
            # /api/ping y /api/sincronizar) se atiende únicamente
            # desde esta PC: ver el estado entero, exportar y el
            # resto de la API ya no están abiertos a la red local.
            self._json({"error": "solo desde la PC"}, 403)
            return
        if ruta.startswith("/api/envios/") and \
                ruta.endswith("/fotos"):
            # Rutas guardadas de un envío (v1.9.3): solo desde la PC.
            if not self._es_local():
                self._json({"error": "solo desde la PC"}, 403)
                return
            rid = ruta.split("/")[3]
            conn = conectar()
            try:
                fila = conn.execute(
                    "SELECT id FROM envios WHERE id=? AND borrado=0",
                    (rid,)).fetchone()
                if fila is None:
                    self._json({"error": "envío no encontrado"}, 404)
                    return
                self._json({"fotos": _fotos_guardadas(conn, rid)})
            finally:
                conn.close()
            return
        if ruta == "/api/usuarios":
            conn = conectar()
            try:
                if _ajuste(conn, "usuarios_on") != "1":
                    self._json({
                        "usuarios_on": False,
                        "hay_cuentas": bool(conn.execute(
                            "SELECT COUNT(*) AS n FROM usuarios"
                        ).fetchone()["n"]),
                        "usuarios": []})
                    return
                if self._admin_actual(conn) is None:
                    return
                self._json({
                    "usuarios_on": True,
                    "usuarios": [
                        _usuario_publico(r)
                        for r in conn.execute(
                            "SELECT * FROM usuarios ORDER BY creado"
                        ).fetchall()],
                })
            finally:
                conn.close()
            return
        if ruta == "/api/estado":
            conn = conectar()
            try:
                self._json(estado_completo(conn, con_actividad=True))
            finally:
                conn.close()
            return
        if ruta == "/api/ping":
            import socket
            ip = ""
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                s.connect(("8.8.8.8", 80))
                ip = s.getsockname()[0]
                s.close()
            except OSError:
                ip = ""
            self._json({"ok": True, "aplicacion": APP_NAME, "version": VERSION,
                        "ip": ip, "puerto": PUERTO})
            return
        if ruta == "/api/exportar":
            conn = conectar()
            try:
                if not self._puerta(conn, "GET", ruta, None):
                    return
                paquete = estado_completo(conn, con_actividad=True)
            finally:
                conn.close()
            paquete["formato"] = "paquete-sesiones"
            paquete["exportado"] = ahora_iso()
            cuerpo = json.dumps(paquete, ensure_ascii=False, indent=1).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header(
                "Content-Disposition",
                f'attachment; filename="Liclick-salva-v{VERSION}.json"',
            )
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)
            return
        # Archivos de la interfaz
        if ruta == "/":
            ruta = "/index.html"
        destino = os.path.normpath(os.path.join(DIR_STATIC, ruta.lstrip("/")))
        try:
            dentro_static = os.path.commonpath(
                [destino, DIR_STATIC]) == os.path.normpath(DIR_STATIC)
        except ValueError:
            dentro_static = False
        if dentro_static and os.path.isfile(destino):
            tipos_mime = {
                ".html": "text/html; charset=utf-8",
                ".css": "text/css; charset=utf-8",
                ".js": "application/javascript; charset=utf-8",
                ".png": "image/png", ".jpg": "image/jpeg", ".svg": "image/svg+xml",
            }
            ext = os.path.splitext(destino)[1].lower()
            with open(destino, "rb") as f:
                cuerpo = f.read()
            self.send_response(200)
            self.send_header("Content-Type", tipos_mime.get(ext, "application/octet-stream"))
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)
            return
        self._json({"error": "no encontrado"}, 404)

    def do_POST(self):
        ruta = urlparse(self.path).path
        if ruta.startswith("/api/") and \
                ruta not in ("/api/ping", "/api/sincronizar") and \
                not self._es_local():
            # v1.9.4: mismo cierre que en do_GET.
            self._json({"error": "solo desde la PC"}, 403)
            return
        datos = self._leer_json()
        conn = conectar()
        try:
            if not self._puerta(conn, "POST", ruta, datos):
                return
            # -------------------------------------- usuarios (v1.9.11)
            if ruta == "/api/usuarios/activar":
                if _ajuste(conn, "usuarios_on") == "1":
                    self._json({"error": "Los usuarios ya están"
                                         " activados"}, 400)
                    return
                nombre = str(datos.get("nombre") or "").strip()
                usuario = str(datos.get("usuario") or "").strip()
                contra = str(datos.get("contrasena") or "")
                if not nombre or not usuario or len(contra) < 4:
                    self._json({"error": "Pon tu nombre, un usuario"
                                         " y una contraseña de al"
                                         " menos 4 caracteres"}, 400)
                    return
                if _usuario_ocupado(conn, usuario):
                    self._json({"error": "Ese usuario ya existe"},
                               400)
                    return
                uid = nuevo_id()
                t = ahora_iso()
                conn.execute(
                    "INSERT INTO usuarios (id, nombre, usuario,"
                    " verificador, permisos, activo, es_admin,"
                    " version_seguridad, creado, modificado)"
                    " VALUES (?, ?, ?, ?, '{}', 1, 1, 1, ?, ?)",
                    (uid, nombre, usuario, _verificador(contra),
                     t, t))
                _poner_ajuste(conn, "usuarios_on", "1")
                token = uuid.uuid4().hex + uuid.uuid4().hex
                if datos.get("mantener"):
                    conn.execute(
                        "INSERT OR REPLACE INTO sesiones_pc"
                        " (token, usuario_id, creado)"
                        " VALUES (?, ?, ?)", (token, uid, t))
                else:
                    Manejador._TOKENS_MEM[token] = uid
                registrar_actividad(
                    conn, "pc", "sistema",
                    f"Usuarios activados · administrador {nombre}",
                    accion="Usuarios activados", registro=nombre,
                    autor=nombre)
                conn.commit()
                self._json({"token": token, "usuario":
                            _usuario_publico(_fila_usuario(conn, uid))})
                return
            if ruta == "/api/usuarios/entrar":
                if _ajuste(conn, "usuarios_on") != "1":
                    self._json({"error": "Los usuarios están"
                                         " apagados"})
                    return
                fila = _fila_por_usuario(
                    conn, datos.get("usuario") or "")
                if fila is None or not fila["activo"]:
                    self._json({"error": "Usuario o contraseña"
                                         " incorrectos"}, 401)
                    return
                ahora = datetime.now()
                if fila["bloqueo_hasta"]:
                    try:
                        hasta = datetime.fromisoformat(
                            fila["bloqueo_hasta"])
                    except ValueError:
                        hasta = None
                    if hasta is not None and hasta > ahora:
                        self._json(
                            {"error": "Cuenta bloqueada por "
                                      "intentos fallidos",
                             "bloqueado_seg": int(
                                 (hasta - ahora).total_seconds()) + 1},
                            403)
                        return
                if not _comprobar_verificador(
                        datos.get("contrasena") or "",
                        fila["verificador"]):
                    fallos = (fila["fallos"] or 0) + 1
                    bloqueo = ""
                    if fallos >= 3:
                        bloqueo = (ahora + timedelta(minutes=5)
                                   ).isoformat(timespec="seconds")
                    conn.execute(
                        "UPDATE usuarios SET fallos=?,"
                        " bloqueo_hasta=? WHERE id=?",
                        (fallos, bloqueo, fila["id"]))
                    registrar_actividad(
                        conn, "pc", "sistema",
                        f"Intento de entrada fallido · "
                        f"{fila['nombre']}" +
                        (" · cuenta bloqueada 5 minutos"
                         if bloqueo else ""),
                        accion="Intento de entrada fallido",
                        registro=fila["nombre"],
                        cambio=f"Fallo {fallos} de 3",
                        autor=fila["nombre"],
                        es_error=1 if bloqueo else 0)
                    conn.commit()
                    if bloqueo:
                        self._json(
                            {"error": "Cuenta bloqueada por "
                                      "intentos fallidos",
                             "bloqueado_seg": 300}, 403)
                    elif fallos == 2:
                        self._json(
                            {"error": "Contraseña incorrecta. Te"
                                      " queda 1 intento antes del"
                                      " bloqueo.",
                             "queda_uno": True}, 401)
                    else:
                        self._json({"error": "Contraseña "
                                             "incorrecta"}, 401)
                    return
                conn.execute(
                    "UPDATE usuarios SET fallos=0, bloqueo_hasta=''"
                    " WHERE id=?", (fila["id"],))
                token = uuid.uuid4().hex + uuid.uuid4().hex
                if datos.get("mantener"):
                    conn.execute(
                        "INSERT OR REPLACE INTO sesiones_pc"
                        " (token, usuario_id, creado)"
                        " VALUES (?, ?, ?)",
                        (token, fila["id"], ahora_iso()))
                else:
                    Manejador._TOKENS_MEM[token] = fila["id"]
                conn.commit()
                self._json({"token": token,
                            "usuario": _usuario_publico(fila)})
                return
            if ruta == "/api/usuarios/yo":
                usr = self._usuario_actual(conn)
                self._json({
                    "usuarios_on":
                        _ajuste(conn, "usuarios_on") == "1",
                    "usuario": _usuario_publico(usr) if usr else None,
                })
                return
            if ruta == "/api/usuarios/salir":
                token = (self.headers.get("X-Liclick-Sesion")
                         or "").strip()
                if token:
                    conn.execute(
                        "DELETE FROM sesiones_pc WHERE token=?",
                        (token,))
                    Manejador._TOKENS_MEM.pop(token, None)
                    conn.commit()
                self._json({"ok": True})
                return
            if ruta == "/api/usuarios/rescate":
                # El rescate del diseño: desde la propia ventana de
                # la PC (esta ruta solo se atiende en local, como
                # toda la API), sin saber la contraseña vieja, y
                # anotado. Nunca deja al dueño fuera.
                if _ajuste(conn, "usuarios_on") != "1":
                    self._json({"error": "Los usuarios están"
                                         " apagados"})
                    return
                adm = _admin_usuario(conn)
                nueva = str(datos.get("nueva") or "")
                if adm is None or len(nueva) < 4:
                    self._json({"error": "Pon una contraseña nueva"
                                         " de al menos 4 caracteres"},
                               400)
                    return
                conn.execute(
                    "UPDATE usuarios SET verificador=?, fallos=0,"
                    " bloqueo_hasta='',"
                    " version_seguridad=version_seguridad+1,"
                    " modificado=? WHERE id=?",
                    (_verificador(nueva), ahora_iso(), adm["id"]))
                _cerrar_sesiones_pc_de(conn, adm["id"])
                registrar_actividad(
                    conn, "pc", "sistema",
                    "Contraseña del administrador restablecida "
                    "desde esta PC (rescate)",
                    accion="Rescate del administrador",
                    registro=adm["nombre"], autor=adm["nombre"])
                conn.commit()
                self._json({"ok": True})
                return
            if ruta == "/api/usuarios/reactivar":
                if _ajuste(conn, "usuarios_on") == "1":
                    self._json({"error": "Los usuarios ya están"
                                         " activados"}, 400)
                    return
                if _admin_usuario(conn) is None:
                    self._json({"error": "Todavía no hay cuentas"},
                               400)
                    return
                _poner_ajuste(conn, "usuarios_on", "1")
                registrar_actividad(
                    conn, "pc", "sistema", "Usuarios reactivados",
                    accion="Usuarios reactivados")
                conn.commit()
                self._json({"ok": True})
                return
            if ruta == "/api/usuarios/desactivar":
                if self._admin_actual(conn) is None:
                    return
                _poner_ajuste(conn, "usuarios_on", "0")
                registrar_actividad(
                    conn, "pc", "sistema",
                    "Usuarios desactivados · las cuentas se "
                    "conservan",
                    accion="Usuarios desactivados")
                conn.commit()
                self._json({"ok": True})
                return
            if ruta == "/api/usuarios":
                if self._admin_actual(conn) is None:
                    return
                nombre = str(datos.get("nombre") or "").strip()
                usuario = str(datos.get("usuario") or "").strip()
                contra = str(datos.get("contrasena") or "")
                if not nombre or not usuario or len(contra) < 4:
                    self._json({"error": "Pon el nombre, un usuario"
                                         " y una contraseña de al"
                                         " menos 4 caracteres"}, 400)
                    return
                if _usuario_ocupado(conn, usuario):
                    self._json({"error": "Ese usuario ya existe"},
                               400)
                    return
                es_admin_nuevo = 1 if datos.get("es_admin") else 0
                uid = nuevo_id()
                t = ahora_iso()
                conn.execute(
                    "INSERT INTO usuarios (id, nombre, usuario,"
                    " verificador, permisos, activo, es_admin,"
                    " version_seguridad, creado, modificado)"
                    " VALUES (?, ?, ?, ?, ?, 1, ?, 1, ?, ?)",
                    (uid, nombre, usuario, _verificador(contra),
                     json.dumps(_permisos_norm(
                         datos.get("permisos"),
                         bool(es_admin_nuevo))),
                     es_admin_nuevo, t, t))
                registrar_actividad(
                    conn, "pc", "sistema",
                    f"Cuenta creada · {nombre} ({usuario})" +
                    (" · administrador" if es_admin_nuevo else ""),
                    accion="Cuenta creada", registro=nombre)
                conn.commit()
                self._json({"id": uid, "usuario":
                            _usuario_publico(_fila_usuario(conn, uid))})
                return
            if ruta.startswith("/api/usuarios/") and \
                    ruta.endswith("/contrasena"):
                uid = ruta.split("/")[3]
                destino = _fila_usuario(conn, uid)
                if destino is None:
                    self._json({"error": "cuenta no encontrada"},
                               404)
                    return
                pide = self._usuario_actual(conn)
                if pide is None or not (pide["es_admin"]
                                        or pide["id"] == uid):
                    self._json({"error": "Solo el administrador o"
                                         " la propia cuenta",
                                "sin_permiso": True}, 403)
                    return
                nueva = str(datos.get("nueva") or "")
                if len(nueva) < 4:
                    self._json({"error": "La contraseña nueva debe"
                                         " tener al menos 4"
                                         " caracteres"}, 400)
                    return
                conn.execute(
                    "UPDATE usuarios SET verificador=?, fallos=0,"
                    " bloqueo_hasta='',"
                    " version_seguridad=version_seguridad+1,"
                    " modificado=? WHERE id=?",
                    (_verificador(nueva), ahora_iso(), uid))
                _cerrar_sesiones_pc_de(conn, uid)
                registrar_actividad(
                    conn, "pc", "sistema",
                    f"Contraseña restablecida · {destino['nombre']}",
                    accion="Contraseña restablecida",
                    registro=destino["nombre"])
                conn.commit()
                self._json({"ok": True})
                return
            if ruta == "/api/estudios":
                t = ahora_iso()
                eid = nuevo_id()
                conn.execute(
                    "INSERT INTO estudios (id, nombre, lugar, hora, meta_min,"
                    " meta_max, logo, orden, creado, modificado)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (eid, datos.get("nombre", "Mi estudio"),
                     datos.get("lugar", ""), datos.get("hora", ""),
                     datos.get("meta_min"), datos.get("meta_max"),
                     _a_db("logo", datos.get("logo")),
                     datos.get("orden", 0), t, t),
                )
                sembrar_estudio(conn, eid)
                registrar_actividad(conn, "pc", "sistema",
                                    f"Estudio creado · {datos.get('nombre', 'Mi estudio')}")
                conn.commit()
                self._json({"id": eid})
                return
            if ruta == "/api/tipos":
                tid = nuevo_id()
                conn.execute(
                    "INSERT INTO tipos (id, estudio_id, nombre, orden, modificado)"
                    " VALUES (?, ?, ?, ?, ?)",
                    (tid, datos["estudio_id"], datos.get("nombre", ""),
                     datos.get("orden", 0), ahora_iso()),
                )
                conn.commit()
                self._json({"id": tid})
                return
            if ruta == "/api/estados":
                eid2 = nuevo_id()
                conn.execute(
                    "INSERT INTO estados (id, estudio_id, nombre, color, orden,"
                    " modificado) VALUES (?, ?, ?, ?, ?, ?)",
                    (eid2, datos["estudio_id"], datos.get("nombre", ""),
                     datos.get("color", "#64748B"), datos.get("orden", 0),
                     ahora_iso()),
                )
                conn.commit()
                self._json({"id": eid2})
                return
            if ruta == "/api/ofertas":
                oid = nuevo_id()
                conn.execute(
                    "INSERT INTO ofertas (id, estudio_id, nombre, precio,"
                    " fotos, items, modificado)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (oid, datos["estudio_id"], datos.get("nombre", ""),
                     datos.get("precio"),
                     _a_db("fotos", datos.get("fotos")),
                     _a_db("items", datos.get("items")),
                     ahora_iso()),
                )
                registrar_actividad(
                    conn, "pc", "sistema",
                    "Oferta creada · " + (datos.get("nombre") or ""),
                    accion="Oferta creada",
                    registro=datos.get("nombre") or "",
                    cambio=("precio: " + _fmt_moneda(datos["precio"], "USD"))
                    if datos.get("precio") is not None else "")
                conn.commit()
                self._json({"id": oid})
                return
            if ruta == "/api/cosas":
                cid = nuevo_id()
                conn.execute(
                    "INSERT INTO cosas (id, nombre, modificado)"
                    " VALUES (?, ?, ?)",
                    (cid, datos.get("nombre", ""), ahora_iso()),
                )
                conn.commit()
                self._json({"id": cid})
                return
            if ruta == "/api/editores":
                eid3 = nuevo_id()
                conn.execute(
                    "INSERT INTO editores (id, nombre, modificado)"
                    " VALUES (?, ?, ?)",
                    (eid3, datos.get("nombre", ""), ahora_iso()),
                )
                conn.commit()
                self._json({"id": eid3})
                return
            if ruta == "/api/trabajadores":
                t = ahora_iso()
                tid = nuevo_id()
                conn.execute(
                    "INSERT INTO trabajadores (id, nombre, rol, forma,"
                    " precio, moneda, creado, modificado)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (tid, datos.get("nombre", ""), datos.get("rol", ""),
                     _a_db("forma", datos.get("forma")),
                     datos.get("precio"),
                     _a_db("moneda", datos.get("moneda")), t, t),
                )
                registrar_actividad(
                    conn, "pc", "sistema",
                    "Trabajador añadido · " + (datos.get("nombre") or ""),
                    accion="Trabajador añadido",
                    registro=datos.get("nombre") or "",
                    cambio=(datos.get("rol") or "")
                    + ((" · " + _fmt_moneda(datos["precio"],
                                            datos.get("moneda") or "USD"))
                       if datos.get("precio") is not None else ""))
                conn.commit()
                self._json({"id": tid})
                return
            if ruta == "/api/precios":
                pid = nuevo_id()
                conn.execute(
                    "INSERT INTO precios (id, nombre, precio, moneda,"
                    " modificado) VALUES (?, ?, ?, ?, ?)",
                    (pid, datos.get("nombre", ""), datos.get("precio"),
                     _a_db("moneda", datos.get("moneda")), ahora_iso()),
                )
                registrar_actividad(
                    conn, "pc", "precios",
                    f"Precio añadido · {datos.get('nombre', '')}: "
                    f"{_fmt_moneda(datos.get('precio') or 0, datos.get('moneda') or 'USD')}",
                    accion="Precio añadido",
                    registro=datos.get('nombre', ''),
                    cambio=_fmt_moneda(datos.get('precio') or 0,
                                       datos.get('moneda') or 'USD'))
                conn.commit()
                self._json({"id": pid})
                return
            if ruta == "/api/envios":
                t = ahora_iso()
                vid = nuevo_id()
                # Piezas «La hago yo» (v1.9.3): no entran en envíos.
                _ln_todas = _norm_lineas(datos.get("lineas"))
                _ln = [l for l in _ln_todas if not _pieza_mia(conn, l)]
                _descartadas = len(_ln_todas) - len(_ln)
                if _ln_todas and _descartadas == len(_ln_todas):
                    self._json({"error": "las piezas marcadas «La hago"
                                " yo» no entran en los envíos"}, 400)
                    return
                # Modo de copia (v1.9.3, solo PC): 'auto'|'manual'.
                copia_modo = datos.get("copia_modo") \
                    if datos.get("copia_modo") in ("auto", "manual") else "auto"
                # Número del envío (v1.9): lo asigna el servidor al
                # crearse, consecutivo y para siempre; el cliente no
                # lo propone. Si la copia de fotos está encendida, el
                # envío nace con la copia pendiente hasta copiarla;
                # en modo manual nace sin pendiente.
                numero = _siguiente_numero_envio(conn)
                copia_ini = "" if copia_modo == "manual" else (
                    "pendiente" if (
                        _ajuste(conn, "copia_envios") == "1" and
                        (_ajuste(conn, "carpeta_envios", "") or "").strip()) else "")
                conn.execute(
                    "INSERT INTO envios (id, fecha, pagado,"
                    " mensajero_cantidad, mensajero_moneda, lineas, numero,"
                    " extra, copia_estado, copia_modo, creado, modificado)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (vid, datos.get("fecha", ""),
                     _a_db("pagado", datos.get("pagado")),
                     datos.get("mensajero_cantidad"),
                     _a_db("mensajero_moneda", datos.get("mensajero_moneda")),
                     _a_db("lineas", _ln), numero,
                     (datos.get("extra") or "").strip(),
                     copia_ini, copia_modo, t, t),
                )
                registrar_actividad(
                    conn, "pc", "envios",
                    f"Envío creado · {_rotulo_envio(numero, datos.get('fecha'))}"
                    f" · {len(_ln)} línea{'s' if len(_ln) != 1 else ''}"
                    f" — {_txt_importe_envio(_ln)}",
                    accion="Envío creado",
                    registro=_rotulo_envio(numero, datos.get('fecha')),
                    cambio=f"{len(_ln)} línea{'s' if len(_ln) != 1 else ''}"
                    f" — {_txt_importe_envio(_ln)}")
                if _descartadas:
                    registrar_actividad(
                        conn, "pc", "envios",
                        f"Piezas «La hago yo» fuera del envío · "
                        f"{_rotulo_envio(numero, datos.get('fecha'))}: "
                        f"{_descartadas} línea"
                        f"{'s' if _descartadas != 1 else ''} no"
                        f" entr{'aron' if _descartadas != 1 else 'ó'}"
                        " porque las haces tú")
                conn.commit()
                # El rótulo del envío nuevo entra en el paréntesis de
                # las carpetas de sus sesiones (v1.9).
                for _l in _ln:
                    if _l.get("sesion_id"):
                        _sincronizar_nombre_carpeta(conn, _l["sesion_id"])
                self._json({"id": vid, "numero": numero,
                            "rotulo": _rotulo_envio(numero, datos.get("fecha"))})
                return
            if ruta == "/api/sesiones":
                err_p = _portada_error(datos) or _foto_cliente_error(datos)
                if err_p:
                    self._json({"error": err_p}, 400)
                    return
                t = ahora_iso()
                sid = nuevo_id()
                conn.execute(
                    "INSERT INTO sesiones (id, estudio_id, fecha, hora, tipo,"
                    " cliente, telefono, telefonos, notas, estado_id, editor,"
                    " piezas, ofertas_ids, ofertas_detalle, ofertas_cantidades,"
                    " precio_total,"
                    " precios_cliente, historial, reserva_cantidad,"
                    " reserva_moneda, reserva_pagada, contrato_pagado,"
                    " fotos_editar,"
                    " factura_ref, trabajadores, portada, foto_cliente, creado, modificado)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (sid, datos["estudio_id"], datos.get("fecha", ""),
                     datos.get("hora", ""), datos.get("tipo", ""),
                     datos.get("cliente", ""), datos.get("telefono", ""),
                     _a_db("telefonos", datos.get("telefonos") or
                           ([datos["telefono"]] if datos.get("telefono") else [])),
                     datos.get("notas", ""),
                     _estado_fijo(datos.get("estado_id"), {}),
                     datos.get("editor", ""),
                     _a_db("piezas", datos.get("piezas")),
                     _a_db("ofertas_ids", datos.get("ofertas_ids")),
                     _a_db("ofertas_detalle", datos.get("ofertas_detalle")),
                     _a_db("ofertas_cantidades", datos.get("ofertas_cantidades")),
                     datos.get("precio_total"),
                     datos.get("precios_cliente", ""),
                     _a_db("historial", datos.get("historial")),
                     _a_db("reserva_cantidad", datos.get("reserva_cantidad")),
                     _a_db("reserva_moneda", datos.get("reserva_moneda")),
                     _a_db("reserva_pagada", datos.get("reserva_pagada")),
                     _a_db("contrato_pagado", datos.get("contrato_pagado")),
                     _a_db("fotos_editar", datos.get("fotos_editar")),
                     _a_db("factura_ref", datos.get("factura_ref")),
                     _a_db("trabajadores", datos.get("trabajadores")),
                     _a_db("portada", datos.get("portada")),
                     _a_db("foto_cliente", datos.get("foto_cliente")), t, t),
                )
                _res_c = []
                if datos.get("estado_id"):
                    _res_c.append("nace en " +
                                  _nombre_estado(datos.get("estado_id")))
                if datos.get("reserva_cantidad"):
                    _res_c.append("reserva " + _reserva_txt_act(datos))
                if datos.get("contrato_pagado"):
                    _res_c.append("contrato pagado")
                _n_of = len(datos.get("ofertas_detalle") or [])
                if _n_of:
                    _res_c.append(f"{_n_of} oferta"
                                  f"{'s' if _n_of != 1 else ''} contratada"
                                  f"{'s' if _n_of != 1 else ''}")
                registrar_actividad(
                    conn, "pc", "sesiones",
                    "Sesión creada · " + _desc_sesion(conn, datos),
                    accion="Sesión creada",
                    registro="Sesión de " + (datos.get("cliente") or "—"),
                    cambio="; ".join(_res_c))
                conn.commit()
                self._json({"id": sid})
                return
            if ruta.startswith("/api/sesiones/") and \
                    ruta.endswith("/carpeta-enlazar"):
                # Enlazar la carpeta de fotos de una sesión (v1.9):
                # solo desde la PC y solo con el interruptor encendido.
                if not self._es_local():
                    self._json({"error": "solo desde la PC"}, 403)
                    return
                rid = ruta.split("/")[3]
                if _ajuste(conn, "carpetas_estado") != "1":
                    self._json({"error": "Enciende primero «Carpetas que"
                                " siguen el estado» en Configuración."}, 400)
                    return
                ruta_carp = os.path.normpath(
                    (datos.get("ruta") or "").strip())
                if not ruta_carp or not os.path.isdir(ruta_carp):
                    self._json({"error": "Esa carpeta no existe en esta"
                                " PC. Elige una carpeta que ya tengas."}, 400)
                    return
                # Validaciones al enlazar (v1.9.4): ni la raíz de
                # un disco, ni la carpeta raíz de los envíos, ni una
                # carpeta ya enlazada a otra sesión.
                if os.path.splitdrive(ruta_carp)[1] in ("\\", "/"):
                    self._json({"error": "No se puede enlazar la raíz"
                                " de un disco. Elige la carpeta de la"
                                " sesión."}, 400)
                    return
                _raiz_envios = (_ajuste(conn, "carpeta_envios", "")
                                or "").strip()
                if _raiz_envios and os.path.normcase(ruta_carp) == \
                        os.path.normcase(os.path.normpath(_raiz_envios)):
                    self._json({"error": "Esa es tu carpeta raíz de"
                                " envíos. Elige la carpeta de la"
                                " sesión."}, 400)
                    return
                for _f in conn.execute(
                        "SELECT cliente, carpeta FROM sesiones"
                        " WHERE borrado=0 AND id != ? AND carpeta != ''",
                        (rid,)).fetchall():
                    if os.path.normcase(os.path.normpath(
                            _f["carpeta"])) == os.path.normcase(ruta_carp):
                        self._json({"error": "Esa carpeta ya está"
                                    " enlazada a otra sesión"
                                    f" ({_f['cliente'] or 'sin nombre'})."
                                    " Cada carpeta es de una sola"
                                    " sesión."}, 400)
                        return
                fila = conn.execute(
                    "SELECT * FROM sesiones WHERE id=? AND borrado=0",
                    (rid,)).fetchone()
                if fila is None:
                    self._json({"error": "sesión no encontrada"}, 404)
                    return
                base, _s = _sufijo_estado(os.path.basename(ruta_carp))
                conn.execute(
                    "UPDATE sesiones SET carpeta=?, carpeta_base=?,"
                    " carpeta_error='' WHERE id=?",
                    (ruta_carp, base, rid))
                registrar_actividad(
                    conn, "pc", "sesiones",
                    "Carpeta enlazada · " + _desc_sesion(conn, fila_a_dict(fila))
                    + f" → «{ruta_carp}»")
                conn.commit()
                # El nombre se ajusta ya al estado actual de la sesión.
                res = _sincronizar_nombre_carpeta(conn, rid)
                desp = conn.execute(
                    "SELECT carpeta, carpeta_error FROM sesiones"
                    " WHERE id=?", (rid,)).fetchone()
                self._json({"ok": True,
                            "carpeta": desp["carpeta"] if desp else ruta_carp,
                            "carpeta_error": (desp["carpeta_error"] or None)
                            if desp else (res.get("error") or None)})
                return
            if ruta.startswith("/api/sesiones/") and \
                    ruta.endswith("/carpeta-reintentar"):
                # Reintentar el renombre de la carpeta (v1.9.5): el
                # botón que acompaña al aviso de «Windows no dejó
                # renombrar». Solo local (la puerta central ya lo
                # exige) y solo reintenta: el estado no se toca.
                if not self._es_local():
                    self._json({"error": "solo desde la PC"}, 403)
                    return
                rid = ruta.split("/")[3]
                res = _sincronizar_nombre_carpeta(conn, rid)
                desp = conn.execute(
                    "SELECT carpeta, carpeta_error FROM sesiones"
                    " WHERE id=?", (rid,)).fetchone()
                if desp is None:
                    self._json({"error": "sesión no encontrada"}, 404)
                    return
                self._json({"ok": bool(res.get("ok")),
                            "carpeta": desp["carpeta"],
                            "carpeta_error": desp["carpeta_error"]
                            or None})
                return
            if ruta.startswith("/api/sesiones/") and \
                    ruta.endswith("/carpeta-quitar"):
                # Desenlazar (v1.9): la carpeta recupera su nombre
                # limpio en su sitio y el enlace se borra. Si el
                # renombre de vuelta falla, el enlace se MANTIENE y el
                # error se enseña: nunca se pierde la pista de la
                # carpeta.
                if not self._es_local():
                    self._json({"error": "solo desde la PC"}, 403)
                    return
                rid = ruta.split("/")[3]
                fila = conn.execute(
                    "SELECT * FROM sesiones WHERE id=? AND borrado=0",
                    (rid,)).fetchone()
                if fila is None:
                    self._json({"error": "sesión no encontrada"}, 404)
                    return
                ses = fila_a_dict(fila)
                ruta_carp = (ses.get("carpeta") or "").strip()
                base = (ses.get("carpeta_base") or "").strip()
                oid = None
                if ruta_carp and base:
                    destino = os.path.join(os.path.dirname(ruta_carp), base)
                    if os.path.normpath(destino) != os.path.normpath(ruta_carp):
                        if not os.path.isdir(ruta_carp):
                            err = _error_carpeta(
                                conn, ses, "la carpeta enlazada ya no"
                                f" está en «{ruta_carp}»; no se desenlaza"
                                " para no perder su pista")
                            self._json(err, 400)
                            return
                        if os.path.exists(destino):
                            err = _error_carpeta(
                                conn, ses, f"ya existe «{base}» en su"
                                " carpeta; no se sobrescribe nada")
                            self._json(err, 400)
                            return
                        oid = _op_carpeta_iniciar(
                            conn, rid, "desenlazar", ruta_carp, destino)
                        e = _renombrar_con_reintentos(ruta_carp, destino)
                        if e is not None:
                            _op_carpeta_marcar(conn, oid, "error", str(e))
                            err = _error_carpeta(
                                conn, ses, "Windows no dejó devolverle"
                                f" su nombre (¿una foto abierta?): {e}")
                            self._json(err, 400)
                            return
                        _op_carpeta_marcar(conn, oid, "ejecutada")
                        if not os.path.isdir(destino):
                            _op_carpeta_marcar(
                                conn, oid, "error",
                                "el renombre de vuelta no se pudo"
                                " comprobar")
                            err = _error_carpeta(
                                conn, ses, "el renombre de vuelta no se"
                                " pudo comprobar")
                            self._json(err, 400)
                            return
                        registrar_actividad(
                            conn, "pc", "sesiones",
                            f"Carpeta renombrada · «{ruta_carp}» →"
                            f" «{destino}»")
                conn.execute(
                    "UPDATE sesiones SET carpeta='', carpeta_base='',"
                    " carpeta_error='' WHERE id=?", (rid,))
                registrar_actividad(
                    conn, "pc", "sesiones",
                    "Carpeta desenlazada · " + _desc_sesion(conn, ses))
                conn.commit()
                _op_carpeta_marcar(conn, oid, "finalizada")
                self._json({"ok": True})
                return
            if ruta == "/api/fs/comprobar":
                if not self._es_local():
                    self._json({"error": "solo desde la PC"}, 403)
                    return
                ruta_fs = (datos.get("ruta") or "").strip()
                self._json({
                    "existe": bool(ruta_fs) and os.path.exists(ruta_fs),
                    "es_carpeta": bool(ruta_fs) and os.path.isdir(ruta_fs),
                    "nombre": os.path.basename(
                        os.path.normpath(ruta_fs)) if ruta_fs else "",
                })
                return
            if ruta == "/api/fs/abrir":
                # Abrir una carpeta en el Explorador: solo una carpeta
                # enlazada a una sesión o la de envíos (o su interior).
                if not self._es_local():
                    self._json({"error": "solo desde la PC"}, 403)
                    return
                ruta_fs = os.path.normpath((datos.get("ruta") or "").strip())
                permitidas = {
                    os.path.normpath(r["carpeta"])
                    for r in conn.execute(
                        "SELECT carpeta FROM sesiones WHERE carpeta != ''"
                    ).fetchall()
                }
                raiz_env = (_ajuste(conn, "carpeta_envios", "") or "").strip()
                ok = ruta_fs in permitidas
                if not ok and raiz_env:
                    raiz_n = os.path.normpath(raiz_env)
                    try:
                        ok = ruta_fs == raiz_n or os.path.commonpath(
                            [ruta_fs, raiz_n]) == raiz_n
                    except ValueError:
                        ok = False
                if not ok or not os.path.isdir(ruta_fs):
                    self._json({"error": "esa carpeta no está enlazada"
                                " ni es la de envíos"}, 400)
                    return
                try:
                    if sys.platform == "win32":
                        os.startfile(ruta_fs)  # noqa: S606
                    elif sys.platform == "darwin":
                        import subprocess
                        subprocess.Popen(["open", ruta_fs])
                    else:
                        import subprocess
                        subprocess.Popen(["xdg-open", ruta_fs])
                except OSError as e:
                    self._json({"error": f"no se pudo abrir: {e}"}, 400)
                    return
                self._json({"ok": True})
                return
            if ruta.startswith("/api/envios/") and \
                    ruta.endswith("/ya-copie"):
                # Marcar un envío manual como copiado a mano (v1.9.3):
                # solo desde la PC; no toca «modificado».
                if not self._es_local():
                    self._json({"error": "solo desde la PC"}, 403)
                    return
                rid = ruta.split("/")[3]
                fila = conn.execute(
                    "SELECT * FROM envios WHERE id=? AND borrado=0",
                    (rid,)).fetchone()
                if fila is None:
                    self._json({"error": "envío no encontrado"}, 404)
                    return
                envio = fila_a_dict(fila)
                if envio.get("copia_modo") != "manual":
                    self._json({"error": "este envío copia sus fotos"
                                " con el programa"}, 400)
                    return
                conn.execute(
                    "UPDATE envios SET copia_estado='hecha' WHERE id=?",
                    (rid,))
                registrar_actividad(
                    conn, "pc", "envios",
                    "Envío marcado como copiado a mano · "
                    + (envio.get("rotulo") or ""))
                conn.commit()
                self._json({"ok": True})
                return
            if ruta.startswith("/api/envios/") and \
                    ruta.endswith("/copiar-fotos"):
                # Copia organizada de las fotos de un envío (v1.9):
                # solo desde la PC, con su interruptor encendido. Las
                # rutas de origen las elige él en la PC; el destino lo
                # calcula el servidor dentro de su carpeta de envíos.
                if not self._es_local():
                    self._json({"error": "solo desde la PC"}, 403)
                    return
                rid = ruta.split("/")[3]
                if _ajuste(conn, "copia_envios") != "1":
                    self._json({"error": "Enciende primero «Copiar las"
                                " fotos al guardar un envío» en"
                                " Configuración."}, 400)
                    return
                fila = conn.execute(
                    "SELECT * FROM envios WHERE id=? AND borrado=0",
                    (rid,)).fetchone()
                if fila is None:
                    self._json({"error": "envío no encontrado"}, 404)
                    return
                envio = fila_a_dict(fila)
                if envio.get("copia_modo") == "manual":
                    self._json({"error": "este envío es manual: las"
                                " fotos las copias tú a mano"}, 400)
                    return
                if datos.get("de_guardadas"):
                    guardadas = [f for f in _fotos_guardadas(conn, rid)
                                 if f.get("estado") != "copiada"]
                    if not guardadas:
                        self._json({"error": "no hay fotos guardadas"
                                    " pendientes de copiar en este"
                                    " envío"}, 400)
                        return
                    pedidas = []
                    _por_clave = {}
                    for f in guardadas:
                        clave = (f.get("sesion_id") or "",
                                 f.get("pieza") or "",
                                 f.get("nombre") or "")
                        if clave not in _por_clave:
                            _por_clave[clave] = {
                                "sesion_id": clave[0] or None,
                                "pieza": clave[1] or None,
                                "nombre": clave[2],
                                "rutas": []}
                            pedidas.append(_por_clave[clave])
                        _por_clave[clave]["rutas"].append(f.get("ruta"))
                else:
                    pedidas = datos.get("lineas")
                    if not isinstance(pedidas, list) or not pedidas:
                        self._json({"error": "elige primero las fotos de"
                                    " alguna línea"}, 400)
                        return
                    _guardar_rutas_envio(conn, rid, pedidas)
                    conn.commit()
                copiadas, fallos, destinos = _copiar_fotos_envio(
                    conn, envio, pedidas)
                copia_estado = _refrescar_copia_estado(conn, rid)
                conn.commit()
                errores = [
                    (f"{f.get('ruta')}: {f.get('motivo')}"
                     if f.get("ruta") else (f.get("motivo") or ""))
                    for f in fallos]
                self._json({"ok": not fallos,
                            "parcial": bool(fallos),
                            "copiadas": copiadas,
                            "fallos": fallos,
                            "errores": errores,
                            "destinos": destinos,
                            "copia_estado": copia_estado}, 200)
                return
            if ruta == "/api/sincronizar":
                respaldo_ok = respaldo_db("antes-de-sincronizar") \
                    is not None
                try:
                    resumen = fusionar(conn, datos, "telefono")
                except Exception as e:
                    # Si la mezcla falla a mitad, se deshace lo no
                    # confirmado (v1.9.1); los renombres de carpeta
                    # ya hechos no se deshacen aquí: quedan en el
                    # diario de operaciones y se reconcilian al
                    # arrancar (v1.9.4: el comentario ya no promete
                    # una atomicidad que las carpetas no tienen).
                    conn.rollback()
                    self._json({"error": "la sincronización no se"
                                f" pudo aplicar: {e}"}, 400)
                    return
                # La PC recuerda cuándo sincronizó el teléfono por
                # última vez (hora LOCAL de esta PC) para enseñarlo en
                # su caja de «Sincronización» (v1.8). Vive en la tabla
                # meta: no viaja en la sincronización ni en la salva.
                _poner_meta(conn, "ultima_sync_telefono",
                            datetime.now().isoformat(timespec="seconds"))
                cambios = (resumen["estudios_nuevos"] + resumen["estudios_cambiados"]
                           + resumen["sesiones_nuevas"] + resumen["sesiones_cambiadas"]
                           + resumen["config_cambios"])
                if cambios == 0 and not resumen["rechazados"]:
                    _txt = "Sincronización recibida del teléfono · sin cambios"
                else:
                    # Detalle de la sincronización (v1.9.8): la
                    # Actividad cuenta qué trajo, no solo cuántos.
                    def _f(n, uno, varios):
                        return f"{n} {uno}" if n == 1 else f"{n} {varios}"
                    _partes = []
                    if resumen["sesiones_nuevas"]:
                        _partes.append(_f(resumen["sesiones_nuevas"],
                                          "sesión nueva", "sesiones nuevas"))
                    if resumen["sesiones_cambiadas"]:
                        _partes.append(_f(resumen["sesiones_cambiadas"],
                                          "sesión editada", "sesiones editadas"))
                    if resumen["sesiones_borradas"]:
                        _partes.append(_f(resumen["sesiones_borradas"],
                                          "sesión borrada", "sesiones borradas"))
                    if resumen["envios_nuevos"]:
                        _partes.append(_f(resumen["envios_nuevos"],
                                          "envío nuevo", "envíos nuevos"))
                    if resumen["envios_cambiados"]:
                        _partes.append(_f(resumen["envios_cambiados"],
                                          "envío editado", "envíos editados"))
                    if resumen["estudios_nuevos"]:
                        _partes.append(_f(resumen["estudios_nuevos"],
                                          "estudio nuevo", "estudios nuevos"))
                    if resumen["estudios_cambiados"]:
                        _partes.append(_f(resumen["estudios_cambiados"],
                                          "estudio editado", "estudios editados"))
                    _cat = (resumen["catalogo_nuevos"]
                            + resumen["catalogo_cambiados"])
                    if _cat:
                        _partes.append(_f(_cat, "cambio de catálogo",
                                          "cambios de catálogo"))
                    if resumen["conflictos"]:
                        _partes.append(_f(resumen["conflictos"],
                                          "conflicto (ganó el cambio más reciente)",
                                          "conflictos (ganó el cambio más reciente)"))
                    if resumen["rechazados"]:
                        _partes.append(_f(resumen["rechazados"],
                                          "cambio rechazado por permisos",
                                          "cambios rechazados por permisos"))
                    _txt = ("Sincronización recibida del teléfono · "
                            + ", ".join(_partes)) if _partes else \
                        f"Sincronización recibida del teléfono · {cambios} cambios"
                registrar_actividad(conn, "pc", "sincronizacion", _txt,
                                    accion="Sincronización",
                                    registro="Teléfono",
                                    cambio=_txt.split("· ", 1)[1]
                                    if "· " in _txt else "")
                conn.commit()
                if not respaldo_ok:
                    # Respaldo fallido (v1.9.4): ya no se calla. La
                    # sincronización se aplicó igual (los datos
                    # están), pero el aviso va en la respuesta — el
                    # teléfono lo enseña — y en la Actividad.
                    registrar_actividad(
                        conn, "pc", "sistema",
                        "El respaldo antes de sincronizar falló: la"
                        " sincronización se aplicó, pero esta vez no"
                        " quedó copia de seguridad de la base")
                    conn.commit()
                # Sincronización por cambios (v1.9.5): si el
                # teléfono trae su marca de la PC y la generación
                # coincide, la respuesta lleva solo lo cambiado
                # desde esa marca (con las tumbas); si no, el
                # estado entero de siempre. La mezcla de lo que
                # subió ya la hizo fusionar igual que antes.
                _desde_pc = str(datos.get("desde_pc") or "")
                _es_dif = bool(datos.get("diferencial")) and \
                    len(_desde_pc) >= 19 and \
                    _desde_pc[4] == "-" and _desde_pc[10] == "T" and \
                    str(datos.get("generacion") or "") == \
                    str(_generacion_datos(conn))
                if _es_dif:
                    estado = estado_desde(conn, _desde_pc)
                    estado["diferencial"] = True
                else:
                    estado = estado_completo(conn)
                    estado["diferencial"] = False
                estado["marca_pc"] = datetime.now().isoformat(
                    timespec="seconds")
                estado["generacion"] = _generacion_datos(conn)
                _rech = resumen.pop("rechazados_detalle", None)
                estado["resumen"] = resumen
                estado["usuarios_on"] = \
                    _ajuste(conn, "usuarios_on") == "1"
                estado["usuarios"] = _usuarios_sync(conn) \
                    if estado["usuarios_on"] else []
                if _rech:
                    estado["rechazados"] = _rech
                if not respaldo_ok:
                    estado["respaldo_fallo"] = True
                self._json(estado)
                return
            if ruta == "/api/mantenimiento/portadas-contar":
                # Mantenimiento (v1.9.1), solo desde la PC: cuántas
                # portadas antiguas se quitarían y cuánto ocupan.
                if not self._es_local():
                    self._json({"error": "solo desde la PC"}, 403)
                    return
                meses = _meses_mantenimiento(datos)
                if meses is None:
                    self._json({"error": "antigüedad no válida"}, 400)
                    return
                corte, filas = _portadas_antiguas(conn, meses)
                self._json({"ok": True, "meses": meses, "corte": corte,
                            "sesiones": len(filas),
                            "bytes": sum(n for _i, n in filas)})
                return
            if ruta == "/api/mantenimiento/portadas-quitar":
                # Quita el data URL de portada de las sesiones
                # entregadas antiguas. Solo toca la base: jamás un
                # archivo ni una carpeta reales. La sesión conserva
                # todo lo demás.
                if not self._es_local():
                    self._json({"error": "solo desde la PC"}, 403)
                    return
                meses = _meses_mantenimiento(datos)
                if meses is None:
                    self._json({"error": "antigüedad no válida"}, 400)
                    return
                corte, filas = _portadas_antiguas(conn, meses)
                total = sum(n for _i, n in filas)
                for sid, _n in filas:
                    conn.execute(
                        "UPDATE sesiones SET portada='',"
                        " modificado=? WHERE id=?",
                        (ahora_iso(), sid))
                if filas:
                    registrar_actividad(
                        conn, "pc", "sistema",
                        f"Portadas antiguas quitadas · {len(filas)}"
                        f" sesiones entregadas de antes del {corte}"
                        f" · unos {total / 1024:.0f} KB liberados"
                        " en la base")
                conn.commit()
                self._json({"ok": True, "quitadas": len(filas),
                            "bytes": total, "corte": corte})
                return
            if ruta == "/api/mantenimiento/compactar":
                # Compactar (v1.9.1), solo desde la PC: primero un
                # respaldo VERIFICADO con el mecanismo oficial; solo
                # si verifica, VACUUM y comprobación final. Si algo
                # falla, la base queda como estaba y el error se ve.
                if not self._es_local():
                    self._json({"error": "solo desde la PC"}, 403)
                    return
                antes = os.path.getsize(RUTA_DB) \
                    if os.path.exists(RUTA_DB) else 0
                respaldo = respaldo_db("antes-de-compactar")
                if not respaldo:
                    self._json({"error": "no se pudo crear un respaldo"
                                " verificado; no se ha compactado"
                                " nada"}, 400)
                    return
                try:
                    conn.commit()
                    conn.execute("VACUUM")
                    # En modo WAL el VACUUM escribe primero en el
                    # diario: hay que volcarlo al archivo principal
                    # para que el tamaño nuevo sea el real.
                    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                    fila = conn.execute(
                        "PRAGMA integrity_check").fetchone()
                    if not fila or fila[0] != "ok":
                        raise sqlite3.DatabaseError(
                            "la comprobación de integridad no salió"
                            " bien")
                except Exception as e:
                    self._json({"error": "la compactación no se pudo"
                                f" completar: {e}"}, 400)
                    return
                despues = os.path.getsize(RUTA_DB)
                registrar_actividad(
                    conn, "pc", "sistema",
                    f"Base de datos compactada · de {antes} a"
                    f" {despues} bytes (respaldo previo verificado:"
                    f" {os.path.basename(respaldo)})")
                conn.commit()
                self._json({"ok": True, "antes": antes,
                            "despues": despues,
                            "respaldo": os.path.basename(respaldo)})
                return
            if ruta == "/api/importar":
                # Restaurar salva (v1.9.4): sustitución de verdad,
                # no mezcla. Primero el respaldo OBLIGATORIO de lo
                # actual: si no se puede respaldar, no se restaura
                # nada y el error se ve.
                respaldo = respaldo_db("antes-de-restaurar")
                if not respaldo:
                    self._json({"error": "no se pudo hacer el"
                                " respaldo de tus datos actuales;"
                                " no se ha restaurado nada"}, 400)
                    return
                try:
                    conteo = restaurar_salva(conn, datos)
                    conn.commit()
                except Exception as e:
                    conn.rollback()
                    self._json({"error": "la salva no se pudo"
                                f" restaurar: {e}. Tus datos siguen"
                                " como estaban"}, 400)
                    return
                registrar_actividad(
                    conn, "pc", "sistema",
                    "Salva restaurada · los datos quedaron como"
                    f" estaban en la salva ({conteo.get('sesiones', 0)}"
                    f" sesiones, {conteo.get('envios', 0)} envíos);"
                    " antes se respaldó lo actual en"
                    f" «{os.path.basename(respaldo)}». Las rutas de"
                    " fotos de los envíos no viajan en la salva: los"
                    " envíos quedan sin copia registrada (los"
                    " archivos copiados no se tocaron)")
                conn.commit()
                self._json({"ok": True, "restaurado": True,
                            "conteo": conteo,
                            "respaldo": os.path.basename(respaldo)})
                return
            self._json({"error": "ruta no válida"}, 404)
        finally:
            conn.close()

    def do_PUT(self):
        ruta = urlparse(self.path).path
        if ruta.startswith("/api/") and \
                ruta not in ("/api/ping", "/api/sincronizar") and \
                not self._es_local():
            # v1.9.4: mismo cierre que en do_GET.
            self._json({"error": "solo desde la PC"}, 403)
            return
        datos = self._leer_json()
        conn = conectar()
        try:
            t = ahora_iso()
            if not self._puerta(conn, "PUT", ruta, datos):
                return
            if ruta.startswith("/api/usuarios/"):
                if self._admin_actual(conn) is None:
                    return
                uid = ruta.split("/")[3]
                destino = _fila_usuario(conn, uid)
                if destino is None:
                    self._json({"error": "cuenta no encontrada"},
                               404)
                    return
                nombre = str(datos.get("nombre")
                             or destino["nombre"]).strip() \
                    or destino["nombre"]
                usuario = str(datos.get("usuario")
                              or destino["usuario"]).strip() \
                    or destino["usuario"]
                if _usuario_ocupado(conn, usuario, excluir_id=uid):
                    self._json({"error": "Ese usuario ya lo tiene"
                                         " otra cuenta"}, 400)
                    return
                es_admin_nuevo = 1 if datos.get(
                    "es_admin", destino["es_admin"]) else 0
                if destino["es_admin"] and not es_admin_nuevo \
                        and _cuantos_admins(conn) <= 1:
                    self._json(
                        {"error": "Tiene que quedar al menos un"
                                  " administrador: haz administrador"
                                  " a otra cuenta antes de quitar"
                                  " este"}, 400)
                    return
                if es_admin_nuevo:
                    permisos = _permisos_norm(None, True)
                    activo = 1
                else:
                    if "permisos" in datos:
                        permisos = _permisos_norm(datos.get("permisos"))
                    else:
                        permisos = _permisos_norm(json.loads(
                            destino["permisos"] or "{}"))
                    activo = 1 if datos.get(
                        "activo", destino["activo"]) else 0
                sube = json.dumps(permisos) != \
                    (destino["permisos"] or "{}") or \
                    activo != destino["activo"] or \
                    es_admin_nuevo != destino["es_admin"]
                conn.execute(
                    "UPDATE usuarios SET nombre=?, usuario=?,"
                    " permisos=?, activo=?, es_admin=?,"
                    " version_seguridad=version_seguridad+?,"
                    " modificado=? WHERE id=?",
                    (nombre, usuario, json.dumps(permisos), activo,
                     es_admin_nuevo, 1 if sube else 0, ahora_iso(),
                     uid))
                if not activo:
                    _cerrar_sesiones_pc_de(conn, uid)
                extras = ""
                if es_admin_nuevo and not destino["es_admin"]:
                    extras += " · ahora es administrador"
                if destino["es_admin"] and not es_admin_nuevo:
                    extras += " · ya no es administrador"
                if usuario != destino["usuario"]:
                    extras += f" · usuario nuevo: {usuario}"
                registrar_actividad(
                    conn, "pc", "sistema",
                    f"Cuenta actualizada · {nombre}" + extras +
                    ("" if activo else " · desactivada"),
                    accion="Cuenta actualizada", registro=nombre)
                conn.commit()
                self._json({"usuario": _usuario_publico(
                    _fila_usuario(conn, uid))})
                return
            if ruta.startswith("/api/envios/") and \
                    ruta.endswith("/fotos"):
                # Guardar las rutas elegidas de un envío (v1.9.3):
                # solo desde la PC; persiste en envio_fotos y
                # refresca el estado de la copia.
                if not self._es_local():
                    self._json({"error": "solo desde la PC"}, 403)
                    return
                rid = ruta.split("/")[3]
                fila = conn.execute(
                    "SELECT id FROM envios WHERE id=? AND borrado=0",
                    (rid,)).fetchone()
                if fila is None:
                    self._json({"error": "envío no encontrado"}, 404)
                    return
                lineas_f = datos.get("lineas")
                if not isinstance(lineas_f, list):
                    self._json({"error": "faltan las líneas con las"
                                " fotos"}, 400)
                    return
                fotos = _guardar_rutas_envio(conn, rid, lineas_f)
                copia_estado = _refrescar_copia_estado(conn, rid)
                conn.commit()
                self._json({"ok": True, "fotos": fotos,
                            "copia_estado": copia_estado})
                return
            if ruta.startswith("/api/estudios/"):
                rid = ruta.rsplit("/", 1)[1]
                campos = ["nombre", "lugar", "hora", "meta_min", "meta_max", "logo", "orden"]
                antes = conn.execute(
                    "SELECT nombre, meta_min, meta_max FROM estudios WHERE id=?",
                    (rid,)).fetchone()
                sets = ", ".join(f"{c}=?" for c in campos if c in datos)
                if sets:
                    conn.execute(
                        f"UPDATE estudios SET {sets}, modificado=? WHERE id=?",
                        [_a_db(c, datos[c]) if c == "logo" else datos[c]
                         for c in campos if c in datos] + [t, rid],
                    )
                if antes is not None and ("meta_min" in datos or "meta_max" in datos) \
                        and (datos.get("meta_min") != antes["meta_min"]
                             or datos.get("meta_max") != antes["meta_max"]):
                    nombre_e = datos.get("nombre") or antes["nombre"]
                    if datos.get("meta_min") is None and datos.get("meta_max") is None:
                        _txt = f"Meta quitada en {nombre_e}"
                    else:
                        _txt = (f"Meta de {nombre_e}: de {datos.get('meta_min')}"
                                f" a {datos.get('meta_max')}")
                    registrar_actividad(conn, "pc", "sistema", _txt)
                conn.commit()
                self._json({"ok": True})
                return
            if ruta.startswith("/api/sesiones/"):
                rid = ruta.rsplit("/", 1)[1]
                err_p = _portada_error(datos) or _foto_cliente_error(datos)
                if err_p:
                    self._json({"error": err_p}, 400)
                    return
                antes = conn.execute(
                    "SELECT * FROM sesiones WHERE id=?", (rid,)).fetchone()
                if "telefono" in datos or "telefonos" in datos:
                    # La lista de teléfonos manda y el campo único se
                    # deriva; si solo cambia el campo único, la lista
                    # pasa a ser ese número (v1.5).
                    tels = _norm_telefonos(datos.get("telefonos"))
                    if not tels and datos.get("telefono"):
                        tels = [{"nombre": "",
                                 "numero": str(datos["telefono"]).strip()}]
                    datos["telefonos"] = tels
                    datos["telefono"] = tels[0]["numero"] if tels else ""
                campos = ["estudio_id", "fecha", "hora", "tipo", "cliente",
                          "telefono", "telefonos", "notas", "estado_id",
                          "editor", "piezas",
                          "ofertas_ids", "ofertas_detalle", "ofertas_cantidades",
                          "precio_total",
                          "precios_cliente", "historial", "reserva_cantidad",
                          "reserva_moneda", "reserva_pagada", "contrato_pagado",
                          "fotos_editar",
                          "factura_ref", "trabajadores", "portada", "foto_cliente"]
                sets = ", ".join(f"{c}=?" for c in campos if c in datos)
                if sets:
                    conn.execute(
                        f"UPDATE sesiones SET {sets}, modificado=? WHERE id=?",
                        [_a_db(c, datos[c]) for c in campos if c in datos]
                        + [t, rid],
                    )
                # Registro de actividad (v1.6; detalle v1.9.9): se anota
                # el cambio con su antes y su después, como la auditoría
                # de Cajalis. Los retoques internos (piezas al crear un
                # envío, historial al sincronizar) no cuentan: las piezas
                # solo entran en el detalle cuando el guardado trae
                # campos del formulario.
                if antes is not None:
                    despues = conn.execute(
                        "SELECT * FROM sesiones WHERE id=?", (rid,)).fetchone()
                    if despues is not None:
                        dant = fila_a_dict(antes)
                        ddesp = fila_a_dict(despues)
                        _con_form = any(c in datos for c in (
                            "estudio_id", "fecha", "hora", "tipo", "cliente",
                            "telefono", "telefonos", "notas", "editor",
                            "ofertas_ids", "ofertas_detalle",
                            "ofertas_cantidades", "precio_total",
                            "precios_cliente", "reserva_cantidad",
                            "reserva_moneda", "reserva_pagada",
                            "contrato_pagado",
                            "fotos_editar", "factura_ref", "trabajadores",
                            "foto_cliente", "estado_id"))
                        _cambios = _diff_sesion_act(
                            conn, dant, ddesp, con_piezas=_con_form)
                        if _cambios:
                            _solo_estado = (
                                len(_cambios) == 1
                                and _cambios[0].startswith("estado:"))
                            _accion = ("Estado cambiado" if _solo_estado
                                       else "Sesión editada")
                            _cambio = "; ".join(_cambios)
                            if _solo_estado:
                                # La frase de siempre se conserva: el
                                # cambio de estado se cuenta como
                                # «pasó a» o «volvió a» el destino; el
                                # detalle estructurado va en su columna.
                                _verbo = ("pasó a" if _pos_estado(
                                    ddesp.get("estado_id")) >= _pos_estado(
                                    dant.get("estado_id")) else "volvió a")
                                _texto = (f"Sesión {_verbo} "
                                          + _nombre_estado(
                                              ddesp.get("estado_id"))
                                          + " · "
                                          + _desc_sesion(conn, ddesp))
                            else:
                                _texto = (_accion + " · "
                                          + _desc_sesion(conn, ddesp)
                                          + " · " + _cambio)
                            registrar_actividad(
                                conn, "pc", "sesiones", _texto,
                                accion=_accion,
                                registro="Sesión de "
                                + (ddesp.get("cliente") or "—"),
                                cambio=_cambio)
                conn.commit()
                # Carpeta que sigue el estado (v1.9): si este guardado
                # cambió el estado, la carpeta enlazada se renombra en
                # el servidor; el error, si lo hay, viaja en la
                # respuesta para enseñarlo (nunca en silencio).
                resp_ses = {"ok": True}
                if antes is not None and "estado_id" in datos \
                        and datos.get("estado_id") != antes["estado_id"]:
                    res_c = _sincronizar_nombre_carpeta(conn, rid)
                    if res_c.get("error"):
                        resp_ses["carpeta_error"] = res_c["error"]
                self._json(resp_ses)
                return
            if ruta.startswith("/api/ofertas/"):
                rid = ruta.rsplit("/", 1)[1]
                campos = ["estudio_id", "nombre", "precio", "fotos", "items"]
                antes_o = conn.execute(
                    "SELECT * FROM ofertas WHERE id=?", (rid,)).fetchone()
                sets = ", ".join(f"{c}=?" for c in campos if c in datos)
                if sets:
                    conn.execute(
                        f"UPDATE ofertas SET {sets}, modificado=? WHERE id=?",
                        [_a_db(c, datos[c]) for c in campos if c in datos]
                        + [t, rid],
                    )
                    if antes_o is not None:
                        dao = fila_a_dict(antes_o)
                        dpo = fila_a_dict(conn.execute(
                            "SELECT * FROM ofertas WHERE id=?",
                            (rid,)).fetchone())
                        _co = []
                        if (dao.get("nombre") or "") != (dpo.get("nombre") or ""):
                            _co.append(f"nombre: {dao.get('nombre')} → "
                                       f"{dpo.get('nombre')}")
                        if (dao.get("precio") or None) != (dpo.get("precio") or None):
                            _co.append(
                                "precio: "
                                + ("(sin precio)" if dao.get("precio") is None
                                   else _fmt_moneda(dao["precio"], "USD"))
                                + " → "
                                + ("(sin precio)" if dpo.get("precio") is None
                                   else _fmt_moneda(dpo["precio"], "USD")))
                        if (dao.get("fotos") or None) != (dpo.get("fotos") or None):
                            _co.append(f"fotos: {_val_act(dao.get('fotos'))} → "
                                       f"{_val_act(dpo.get('fotos'))}")
                        if len(dao.get("items") or []) != len(dpo.get("items") or []):
                            _co.append(f"piezas de la oferta: "
                                       f"{len(dao.get('items') or [])} → "
                                       f"{len(dpo.get('items') or [])}")
                        if _co:
                            registrar_actividad(
                                conn, "pc", "sistema",
                                "Oferta editada · " + (dpo.get("nombre") or "")
                                + " · " + "; ".join(_co),
                                accion="Oferta editada",
                                registro=dpo.get("nombre") or "",
                                cambio="; ".join(_co))
                conn.commit()
                self._json({"ok": True})
                return
            if ruta.startswith("/api/precios/"):
                rid = ruta.rsplit("/", 1)[1]
                campos = ["nombre", "precio", "moneda"]
                antes_p = conn.execute(
                    "SELECT nombre, precio, moneda FROM precios WHERE id=?",
                    (rid,)).fetchone()
                sets = ", ".join(f"{c}=?" for c in campos if c in datos)
                if sets:
                    conn.execute(
                        f"UPDATE precios SET {sets}, modificado=? WHERE id=?",
                        [_a_db(c, datos[c]) for c in campos if c in datos]
                        + [t, rid],
                    )
                    fila_p = conn.execute(
                        "SELECT nombre, precio, moneda FROM precios WHERE id=?",
                        (rid,)).fetchone()
                    if fila_p is not None and antes_p is not None:
                        _cp = []
                        if (antes_p["nombre"] or "") != (fila_p["nombre"] or ""):
                            _cp.append(f"nombre: {antes_p['nombre']} → "
                                       f"{fila_p['nombre']}")
                        if (antes_p["precio"] or 0) != (fila_p["precio"] or 0) \
                                or (antes_p["moneda"] or "USD") != (fila_p["moneda"] or "USD"):
                            _cp.append(
                                "precio: " + _fmt_moneda(antes_p["precio"] or 0, antes_p["moneda"] or "USD")
                                + " → " + _fmt_moneda(fila_p["precio"] or 0, fila_p["moneda"] or "USD"))
                        registrar_actividad(
                            conn, "pc", "precios",
                            f"Precio editado · {fila_p['nombre']}: "
                            f"{_fmt_moneda(fila_p['precio'] or 0, fila_p['moneda'])}",
                            accion="Precio editado",
                            registro=fila_p["nombre"],
                            cambio="; ".join(_cp))
                conn.commit()
                self._json({"ok": True})
                return
            if ruta.startswith("/api/envios/"):
                rid = ruta.rsplit("/", 1)[1]
                campos = ["fecha", "pagado", "mensajero_cantidad",
                          "mensajero_moneda", "lineas", "extra"]
                antes_e = conn.execute(
                    "SELECT * FROM envios"
                    " WHERE id=?", (rid,)).fetchone()
                # Piezas «La hago yo» (v1.9.3): al procesar líneas se
                # descartan las «mia» (sin error; la interfaz ya no
                # las ofrece).
                if "lineas" in datos:
                    datos = dict(datos)
                    datos["lineas"] = [
                        l for l in _norm_lineas(datos.get("lineas"))
                        if not _pieza_mia(conn, l)]
                sets = ", ".join(f"{c}=?" for c in campos if c in datos)
                if sets:
                    conn.execute(
                        f"UPDATE envios SET {sets}, modificado=? WHERE id=?",
                        [_a_db(c, datos[c]) for c in campos if c in datos]
                        + [t, rid],
                    )
                if antes_e is not None and sets:
                    # Detalle de la Actividad (v1.9.9): qué cambió del
                    # envío, con el antes y el después.
                    _da_e = fila_a_dict(antes_e)
                    _dp_e = fila_a_dict(conn.execute(
                        "SELECT * FROM envios WHERE id=?",
                        (rid,)).fetchone())
                    _ce = []
                    if (_da_e.get("fecha") or "") != (_dp_e.get("fecha") or ""):
                        _ce.append("fecha: "
                                   + _fecha_corta(_da_e.get("fecha"))
                                   + " → " + _fecha_corta(_dp_e.get("fecha")))
                    if bool(_da_e.get("pagado")) != bool(_dp_e.get("pagado")):
                        _ce.append("pagado: "
                                   + ("sí" if _da_e.get("pagado") else "no")
                                   + " → "
                                   + ("sí" if _dp_e.get("pagado") else "no"))
                    _la = _da_e.get("lineas") or []
                    _lb = _dp_e.get("lineas") or []
                    if len(_la) != len(_lb):
                        _ce.append(f"líneas: {len(_la)} → {len(_lb)}")
                    _ia, _ib = _txt_importe_envio(_la), _txt_importe_envio(_lb)
                    if _ia != _ib:
                        _ce.append(f"total: {_ia} → {_ib}")
                    if (_da_e.get("mensajero_cantidad") or None) != (_dp_e.get("mensajero_cantidad") or None):
                        _ce.append("mensajero: "
                                   + _val_act(_da_e.get("mensajero_cantidad"))
                                   + " → "
                                   + _val_act(_dp_e.get("mensajero_cantidad")))
                    if _ce:
                        _rot_e = _rotulo_envio(_dp_e.get("numero"),
                                               _dp_e.get("fecha"))
                        registrar_actividad(
                            conn, "pc", "envios",
                            "Envío editado · " + _rot_e + " · "
                            + "; ".join(_ce),
                            accion="Envío editado", registro=_rot_e,
                            cambio="; ".join(_ce))
                if antes_e is not None and "lineas" in datos:
                    # Si las líneas cambian tras la copia, la copia
                    # vuelve a pendiente; y el rótulo entra o se
                    # refresca en las carpetas de las sesiones (v1.9).
                    if antes_e["copia_estado"] == "hecha" and \
                            _a_db("lineas", datos.get("lineas")) != (antes_e["lineas"] or "[]"):
                        conn.execute(
                            "UPDATE envios SET copia_estado='pendiente'"
                            " WHERE id=?", (rid,))
                    # Limpieza del almacén lateral (v1.9.3): se
                    # borran las FILAS de envio_fotos cuya línea ya
                    # no está en el envío (son rutas, no archivos).
                    _actuales = _norm_lineas(datos.get("lineas"))
                    _claves = {
                        ((l.get("sesion_id") or ""),
                         (l.get("pieza") or ""),
                         (l.get("nombre") or ""))
                        for l in _actuales}
                    for _f in _fotos_guardadas(conn, rid):
                        if ((_f.get("sesion_id") or ""),
                                (_f.get("pieza") or ""),
                                (_f.get("nombre") or "")) not in _claves:
                            conn.execute(
                                "DELETE FROM envio_fotos WHERE id=?",
                                (_f["id"],))
                    if antes_e["copia_estado"] in ("hecha", "parcial"):
                        if _fotos_guardadas(conn, rid):
                            _refrescar_copia_estado(conn, rid)
                        else:
                            conn.execute(
                                "UPDATE envios SET"
                                " copia_estado='pendiente' WHERE id=?",
                                (rid,))
                    _sids = set()
                    try:
                        _viejas = json.loads(antes_e["lineas"] or "[]")
                    except ValueError:
                        _viejas = []
                    for _l in _viejas + _norm_lineas(datos.get("lineas")):
                        if isinstance(_l, dict) and _l.get("sesion_id"):
                            _sids.add(_l["sesion_id"])
                    conn.commit()
                    for _sid in _sids:
                        _sincronizar_nombre_carpeta(conn, _sid)
                if antes_e is not None and "copia_modo" in datos:
                    # Modo de copia (v1.9.3, solo PC): se aplica sin
                    # tocar «modificado», como copia_estado.
                    _modo_nuevo = datos.get("copia_modo") \
                        if datos.get("copia_modo") in ("auto", "manual") else "auto"
                    try:
                        _modo_viejo = antes_e["copia_modo"] or "auto"
                    except Exception:
                        _modo_viejo = "auto"
                    if _modo_nuevo != _modo_viejo:
                        conn.execute(
                            "UPDATE envios SET copia_modo=? WHERE id=?",
                            (_modo_nuevo, rid))
                        if _modo_nuevo == "manual":
                            conn.execute(
                                "UPDATE envios SET copia_estado=''"
                                " WHERE id=?", (rid,))
                        else:
                            _fila_m = conn.execute(
                                "SELECT copia_estado FROM envios"
                                " WHERE id=?", (rid,)).fetchone()
                            if _fila_m is not None and \
                                    (_fila_m["copia_estado"] or "") == "" and \
                                    _ajuste(conn, "copia_envios") == "1" and \
                                    (_ajuste(conn, "carpeta_envios", "") or "").strip():
                                conn.execute(
                                    "UPDATE envios SET"
                                    " copia_estado='pendiente' WHERE id=?",
                                    (rid,))
                        _denv = fila_a_dict(antes_e)
                        registrar_actividad(
                            conn, "pc", "envios",
                            f"{_denv.get('rotulo') or 'Envío'} pasa a "
                            + ("copia manual" if _modo_nuevo == "manual"
                               else "copia con el programa"))
                if antes_e is not None and not antes_e["pagado"] \
                        and datos.get("pagado"):
                    fila_e = conn.execute(
                        "SELECT * FROM envios WHERE id=?", (rid,)).fetchone()
                    if fila_e is not None:
                        denv = fila_a_dict(fila_e)
                        registrar_actividad(
                            conn, "pc", "envios",
                            f"Envío marcado pagado · "
                            f"{denv.get('rotulo') or ('envío del ' + _fecha_corta(denv.get('fecha')))}"
                            f" — {_txt_importe_envio(denv.get('lineas'))}")
                conn.commit()
                self._json({"ok": True})
                return
            if ruta.startswith("/api/cosas/"):
                rid = ruta.rsplit("/", 1)[1]
                if "nombre" in datos:
                    conn.execute(
                        "UPDATE cosas SET nombre=?, modificado=? WHERE id=?",
                        (datos["nombre"], t, rid),
                    )
                conn.commit()
                self._json({"ok": True})
                return
            if ruta.startswith("/api/editores/"):
                rid = ruta.rsplit("/", 1)[1]
                if "nombre" in datos:
                    conn.execute(
                        "UPDATE editores SET nombre=?, modificado=? WHERE id=?",
                        (datos["nombre"], t, rid),
                    )
                conn.commit()
                self._json({"ok": True})
                return
            if ruta.startswith("/api/trabajadores/"):
                rid = ruta.rsplit("/", 1)[1]
                campos = ["nombre", "rol", "forma", "precio", "moneda"]
                antes_t = conn.execute(
                    "SELECT * FROM trabajadores WHERE id=?",
                    (rid,)).fetchone()
                sets = ", ".join(f"{c}=?" for c in campos if c in datos)
                if sets:
                    conn.execute(
                        f"UPDATE trabajadores SET {sets}, modificado=? WHERE id=?",
                        [_a_db(c, datos[c]) for c in campos if c in datos]
                        + [t, rid],
                    )
                    if antes_t is not None:
                        dat = fila_a_dict(antes_t)
                        dpt = fila_a_dict(conn.execute(
                            "SELECT * FROM trabajadores WHERE id=?",
                            (rid,)).fetchone())
                        _ct = []
                        for _campo, _rot in (("nombre", "nombre"),
                                             ("rol", "rol"),
                                             ("forma", "cómo cobra")):
                            if (dat.get(_campo) or "") != (dpt.get(_campo) or ""):
                                _ct.append(f"{_rot}: "
                                           f"{_val_act(dat.get(_campo))} → "
                                           f"{_val_act(dpt.get(_campo))}")
                        if (dat.get("precio") or None) != (dpt.get("precio") or None) \
                                or (dat.get("moneda") or "USD") != (dpt.get("moneda") or "USD"):
                            _ct.append(
                                "cobra: "
                                + ("(sin precio)" if dat.get("precio") is None
                                   else _fmt_moneda(dat["precio"], dat.get("moneda") or "USD"))
                                + " → "
                                + ("(sin precio)" if dpt.get("precio") is None
                                   else _fmt_moneda(dpt["precio"], dpt.get("moneda") or "USD")))
                        if _ct:
                            registrar_actividad(
                                conn, "pc", "sistema",
                                "Trabajador editado · "
                                + (dpt.get("nombre") or "") + " · "
                                + "; ".join(_ct),
                                accion="Trabajador editado",
                                registro=dpt.get("nombre") or "",
                                cambio="; ".join(_ct))
                conn.commit()
                self._json({"ok": True})
                return
            if ruta.startswith("/api/tipos/") or ruta.startswith("/api/estados/"):
                tabla = "tipos" if "/tipos/" in ruta else "estados"
                rid = ruta.rsplit("/", 1)[1]
                campos = ["nombre", "orden"] + (["color"] if tabla == "estados" else [])
                sets = ", ".join(f"{c}=?" for c in campos if c in datos)
                if sets:
                    conn.execute(
                        f"UPDATE {tabla} SET {sets}, modificado=? WHERE id=?",
                        [datos[c] for c in campos if c in datos] + [t, rid],
                    )
                conn.commit()
                self._json({"ok": True})
                return
            if ruta == "/api/ajustes":
                # Detalle de la Actividad (v1.9.9): la tasa, la carpeta
                # de envíos y la estructura de nombres dejan su cambio
                # con el antes y el después (el precio del editor y los
                # tiempos máximos conservan sus sucesos propios, abajo).
                _ant_aj = {k: _ajuste(conn, k) for k in
                           ("tasa", "carpeta_envios", "estructura_nombres")
                           if k in datos}
                # La tarifa del editor (v1.7) deja rastro en la actividad
                # al cambiar: precio por foto y moneda, o «sin precio».
                if "editor_precio" in datos or "editor_moneda" in datos:
                    _antes_ed = (_ajuste(conn, "editor_precio"),
                                 _ajuste(conn, "editor_moneda"))
                    _desp_ed = (str(datos.get("editor_precio", _antes_ed[0])),
                                str(datos.get("editor_moneda", _antes_ed[1])))
                    if _antes_ed != _desp_ed:
                        if _desp_ed[0].strip():
                            _txt = (f"Precio del editor · {_desp_ed[0].replace('.', ',')}"
                                    f" {_desp_ed[1] or 'USD'} por foto")
                        else:
                            _txt = "Precio del editor · sin precio"
                        registrar_actividad(conn, "pc", "sistema", _txt)
                # Los tiempos máximos (v1.5) dejan rastro en la actividad
                # (v1.6). Claves: «tiempo_on_<estado>» y «tiempo_<estado>»;
                # se compara el par (aviso, días) antes y después.
                _ids_t = set()
                for k in datos:
                    if k.startswith("tiempo_on_"):
                        _ids_t.add(k[len("tiempo_on_"):])
                    elif k.startswith("tiempo_"):
                        _ids_t.add(k[len("tiempo_"):])
                _antes_t = {i: (_ajuste(conn, "tiempo_on_" + i),
                                _ajuste(conn, "tiempo_" + i)) for i in _ids_t}
                # Monedas (v1.9.28): solo códigos de la lista; la
                # segunda vacía, «NINGUNA» o igual a la primera es
                # «solo una moneda» (sin segunda).
                if "moneda_1" in datos:
                    datos["moneda_1"] = _norm_moneda(datos.get("moneda_1"))
                if "moneda_2" in datos:
                    m1 = datos.get("moneda_1") or _norm_moneda(
                        _ajuste(conn, "moneda_1", ""))
                    m2 = datos.get("moneda_2")
                    datos["moneda_2"] = "NINGUNA" if (
                        not m2 or m2 == "NINGUNA" or m2 == m1) \
                        else _norm_moneda(m2)
                for clave, valor in datos.items():
                    conn.execute(
                        "INSERT INTO ajustes (clave, valor) VALUES (?, ?)"
                        " ON CONFLICT(clave) DO UPDATE SET valor=excluded.valor",
                        (clave, str(valor)),
                    )
                for _eid_t in _ids_t:
                    _desp_t = (str(datos.get("tiempo_on_" + _eid_t, _antes_t[_eid_t][0])),
                               str(datos.get("tiempo_" + _eid_t, _antes_t[_eid_t][1])))
                    if _antes_t[_eid_t] == _desp_t:
                        continue
                    _nom_t = "Agendada" if _eid_t == "agendada" else _nombre_estado(_eid_t)
                    if _desp_t[0] == "1":
                        _txt = (f"Tiempo máximo · {_nom_t}: aviso a los"
                                f" {_desp_t[1] or '0'} días")
                    else:
                        _txt = f"Tiempo máximo · {_nom_t}: sin aviso"
                    registrar_actividad(conn, "pc", "sistema", _txt)
                _caj = []
                if "tasa" in _ant_aj and \
                        str(datos.get("tasa")) != (_ant_aj["tasa"] or ""):
                    _caj.append(f"tasa: {_val_act(_ant_aj['tasa'])} → "
                                f"{_val_act(datos.get('tasa'))}")
                if "carpeta_envios" in _ant_aj and \
                        str(datos.get("carpeta_envios")) != (_ant_aj["carpeta_envios"] or ""):
                    _caj.append(f"carpeta de envíos: "
                                f"«{_val_act(_ant_aj['carpeta_envios'])}» → "
                                f"«{_val_act(datos.get('carpeta_envios'))}»")
                if "estructura_nombres" in _ant_aj and \
                        str(datos.get("estructura_nombres")) != (_ant_aj["estructura_nombres"] or ""):
                    _caj.append("estructura de nombres editada")
                if _caj:
                    registrar_actividad(
                        conn, "pc", "sistema",
                        "Configuración cambiada · " + "; ".join(_caj),
                        accion="Configuración cambiada",
                        registro="Configuración",
                        cambio="; ".join(_caj))
                conn.commit()
                self._json({"ok": True})
                return
            self._json({"error": "ruta no válida"}, 404)
        finally:
            conn.close()

    def do_DELETE(self):
        ruta = urlparse(self.path).path
        if ruta.startswith("/api/") and \
                ruta not in ("/api/ping", "/api/sincronizar") and \
                not self._es_local():
            # v1.9.4: mismo cierre que en do_GET: los borrados
            # solo se atienden desde esta PC.
            self._json({"error": "solo desde la PC"}, 403)
            return
        conn = conectar()
        try:
            if not self._puerta(conn, "DELETE", ruta, None):
                return
            if ruta.startswith("/api/usuarios/"):
                # Eliminar una cuenta (v1.9.12): solo un
                # administrador, nunca la propia y nunca la del
                # último administrador. El historial de la
                # Actividad conserva su nombre (el autor es
                # texto), así que nada se pierde.
                if self._admin_actual(conn) is None:
                    return
                uid = ruta.split("/")[3]
                destino = _fila_usuario(conn, uid)
                if destino is None:
                    self._json({"error": "cuenta no encontrada"},
                               404)
                    return
                pide = self._usuario_actual(conn)
                if pide is not None and pide["id"] == uid:
                    self._json(
                        {"error": "No puedes eliminar la cuenta"
                                  " con la que has entrado"}, 400)
                    return
                if destino["es_admin"] and _cuantos_admins(conn) <= 1:
                    self._json(
                        {"error": "Es el único administrador: haz"
                                  " administrador a otra cuenta"
                                  " antes de eliminar esta"}, 400)
                    return
                _cerrar_sesiones_pc_de(conn, uid)
                conn.execute("DELETE FROM usuarios WHERE id=?",
                             (uid,))
                registrar_actividad(
                    conn, "pc", "sistema",
                    f"Cuenta eliminada · {destino['nombre']}"
                    f" ({destino['usuario']})",
                    accion="Cuenta eliminada",
                    registro=destino["nombre"],
                    autor=pide["nombre"] if pide else None)
                conn.commit()
                self._json({"ok": True})
                return
            t = ahora_iso()
            for prefijo, tabla in (("/api/estudios/", "estudios"),
                                   ("/api/sesiones/", "sesiones"),
                                   ("/api/tipos/", "tipos"),
                                   ("/api/estados/", "estados"),
                                   ("/api/ofertas/", "ofertas"),
                                   ("/api/cosas/", "cosas"),
                                   ("/api/editores/", "editores"),
                                   ("/api/trabajadores/", "trabajadores"),
                                   ("/api/precios/", "precios"),
                                   ("/api/envios/", "envios")):
                if ruta.startswith(prefijo):
                    rid = ruta.rsplit("/", 1)[1]
                    # Antes de marcar el borrado se lee la fila para
                    # poder contar el suceso en la actividad (v1.6).
                    fila_b = conn.execute(
                        f"SELECT * FROM {tabla} WHERE id=? AND borrado=0",
                        (rid,)).fetchone()
                    # Borrado suave: queda la marca para que la sincronización
                    # lo propague y no resucite el registro.
                    conn.execute(
                        f"UPDATE {tabla} SET borrado=1, modificado=? WHERE id=?",
                        (t, rid),
                    )
                    if tabla == "envios":
                        # Sus rutas guardadas (solo PC) se borran con
                        # él: son filas de la tabla lateral, no archivos.
                        conn.execute(
                            "DELETE FROM envio_fotos WHERE envio_id=?",
                            (rid,))
                    if tabla == "estudios":
                        # Al quitar un estudio se quita todo lo suyo:
                        # sesiones, tipos, estados y ofertas, con la misma
                        # marca de borrado para que viaje al sincronizar.
                        for hija in ("sesiones", "tipos", "estados", "ofertas"):
                            conn.execute(
                                f"UPDATE {hija} SET borrado=1, modificado=?"
                                " WHERE estudio_id=?",
                                (t, rid),
                            )
                    if fila_b is not None:
                        db = fila_a_dict(fila_b)
                        if tabla == "sesiones":
                            registrar_actividad(
                                conn, "pc", "sesiones",
                                "Sesión eliminada · " + _desc_sesion(conn, db),
                                accion="Sesión eliminada",
                                registro="Sesión de "
                                + (db.get("cliente") or "—"))
                        elif tabla == "precios":
                            registrar_actividad(
                                conn, "pc", "precios",
                                f"Precio eliminado · {db.get('nombre', '')}: "
                                f"{_fmt_moneda(db.get('precio') or 0, db.get('moneda') or 'USD')}",
                                accion="Precio eliminado",
                                registro=db.get('nombre', ''),
                                cambio=_fmt_moneda(
                                    db.get('precio') or 0,
                                    db.get('moneda') or 'USD'))
                        elif tabla == "envios":
                            registrar_actividad(
                                conn, "pc", "envios",
                                f"Envío eliminado · "
                                f"{db.get('rotulo') or ('envío del ' + _fecha_corta(db.get('fecha')))}"
                                f" — {_txt_importe_envio(db.get('lineas'))}",
                                accion="Envío eliminado",
                                registro=db.get('rotulo')
                                or ('envío del '
                                    + _fecha_corta(db.get('fecha'))),
                                cambio=_txt_importe_envio(db.get('lineas')))
                        elif tabla == "estudios":
                            registrar_actividad(
                                conn, "pc", "sistema",
                                f"Estudio eliminado · {db.get('nombre', '')}",
                                accion="Estudio eliminado",
                                registro=db.get('nombre', ''))
                        elif tabla == "ofertas":
                            registrar_actividad(
                                conn, "pc", "sistema",
                                f"Oferta eliminada · {db.get('nombre', '')}",
                                accion="Oferta eliminada",
                                registro=db.get('nombre', ''))
                        elif tabla == "trabajadores":
                            registrar_actividad(
                                conn, "pc", "sistema",
                                f"Trabajador eliminado · {db.get('nombre', '')}",
                                accion="Trabajador eliminado",
                                registro=db.get('nombre', ''))
                    conn.commit()
                    self._json({"ok": True})
                    return
            self._json({"error": "ruta no válida"}, 404)
        finally:
            conn.close()


def main():
    os.makedirs(DIR_DATOS, exist_ok=True)
    os.makedirs(DIR_STATIC, exist_ok=True)
    # Respaldo antes de migrar (v1.9.4): si la base ya existe, se
    # respalda ANTES de que el arranque toque el esquema; hasta la
    # 1.9.3 las migraciones del arranque corrían sin red.
    if os.path.exists(RUTA_DB) and os.path.getsize(RUTA_DB) > 0:
        respaldo_db("antes-de-arrancar")
    conn = conectar()
    crear_esquema(conn)
    migrar_estados_fijos(conn)
    migrar_trabajadores(conn)
    migrar_numeros_envios(conn)
    recuperar_operaciones_carpetas(conn)
    _reintentar_renombres_pendientes(conn)
    _limpiar_temporales_copia(conn)
    conn.close()
    threading.Thread(target=hilo_salva_auto, daemon=True).start()
    servidor = ThreadingHTTPServer(("0.0.0.0", PUERTO), Manejador)
    print(f"{APP_NAME} · servidor de PC en http://localhost:{PUERTO}")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
