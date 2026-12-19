#!/usr/bin/env python3
"""
Visor del Boletín de Novedades de la UCO

Lee el RSS de los boletines diarios (https://www.uco.es/servicios/actualidad/boletines),
que trae los 20 últimos boletines completos, y las actividades de la agenda
(https://www.uco.es/servicios/actualidad/agenda); los guarda en data/ y genera la
web estática en sitio/ a partir de plantilla.html.

Solo usa la biblioteca estándar de Python (3.9 o posterior).

Uso:
    python boletines_uco.py                # comprueba el RSS; si hay boletín nuevo, actualiza todo
    python boletines_uco.py --forzar       # actualiza la agenda y la web aunque no haya boletín nuevo
    python boletines_uco.py --paginas 3    # recupera boletines antiguos del archivo (20 por página)
    python boletines_uco.py --sin-red      # solo regenera la web con los datos guardados

Escribe «cambios=si» o «cambios=no» en $GITHUB_OUTPUT para que el flujo de GitHub
sepa si tiene que guardar y publicar.
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import http.client
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

BASE = "https://www.uco.es/servicios/actualidad/"
URL_ARCHIVO = BASE + "boletines"
URL_RSS = BASE + "boletines?format=feed&type=rss"
UA = "VisorBoletinUCO/1.0 (+https://befv-uco.github.io/boletin-uco/)"
PAUSA_S = 1.0           # pausa entre peticiones, para no cargar el servidor de la UCO
TIMEOUT_S = 30

RAIZ = Path(__file__).resolve().parent
DIR_BOLETINES = RAIZ / "data" / "boletines"
F_AGENDA = RAIZ / "data" / "agenda.json"
F_ESTADO = RAIZ / "data" / "estado.json"
HORA_ULTIMA_COMPROBACION = 14  # a partir de esta hora se refresca la agenda aunque no haya boletín
PLANTILLA = RAIZ / "plantilla.html"
DIR_WEB = RAIZ / "web"          # archivos fijos de la app: manifiesto, service worker, iconos
SITIO = RAIZ / "sitio"

DIAS_WEB = 45           # días de boletines que se muestran en la web
AGENDA_MESES_ATRAS = 1  # meses de agenda que se consultan antes del actual
AGENDA_MESES_ADELANTE = 4
AGENDA_DIAS_WEB_ATRAS = 60

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]

# Apartados del boletín que no son contenido (enlaces fijos al pie)
FIN_CONTENIDO = re.compile(r"^Gabinete de Comunicaci", re.I)
NO_ITEM = re.compile(r"^(M[aá]s Informaci[oó]n|Pulse aqu[ií].*|Lea nuestras.*)$", re.I)
FECHA_CABECERA = re.compile(r"^\d{1,2}-\w+-\d{4}$")


def hoy() -> dt.date:
    return dt.date.today()


# --------------------------------------------------------------------------- red
_ultima_peticion = 0.0


def descargar(url: str) -> str:
    global _ultima_peticion
    espera = PAUSA_S - (time.monotonic() - _ultima_peticion)
    if espera > 0:
        time.sleep(espera)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for intento in range(3):
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
                datos = r.read()
                charset = r.headers.get_content_charset() or "utf-8"
            _ultima_peticion = time.monotonic()
            return datos.decode(charset, errors="replace")
        except Exception as e:  # noqa: BLE001
            if intento == 2:
                raise
            print(f"  aviso: {url} falló ({e}); reintento", file=sys.stderr)
            time.sleep(5 * (intento + 1))
    raise RuntimeError("inalcanzable")


# ----------------------------------------------------------------- archivo de boletines
RX_ARCHIVO = re.compile(
    r"openpopup\('(?P<url>/servicios/actualidad/boletines/listid-\d+/mailid-(?P<id>\d+)[^']*)'"
    r"[^>]*>\s*(?P<titulo>[^<]+)</a>")
RX_FECHA_TITULO = re.compile(r"(\d{1,2}) de (\w+) de (\d{4})", re.I)


def leer_archivo(html_archivo: str) -> list[dict]:
    """Devuelve [{id, url, fecha}] de una página del archivo de boletines."""
    salida = []
    for m in RX_ARCHIVO.finditer(html_archivo):
        titulo = html.unescape(m["titulo"]).strip()
        f = RX_FECHA_TITULO.search(titulo)
        if not f or f[2].lower() not in MESES:
            continue
        fecha = dt.date(int(f[3]), MESES.index(f[2].lower()) + 1, int(f[1]))
        url = "https://www.uco.es" + html.unescape(m["url"]).split("?")[0] + "?tmpl=component"
        salida.append({"id": int(m["id"]), "url": url, "fecha": fecha.isoformat(), "titulo": titulo})
    return salida


def leer_rss(xml_rss: str) -> list[dict]:
    """Devuelve [{id, url, fecha, titulo, html}] de los boletines del RSS."""
    salida = []
    for item in ET.fromstring(xml_rss.encode("utf-8")).iter("item"):
        titulo = (item.findtext("title") or "").strip()
        enlace = (item.findtext("link") or "").strip()
        m = re.search(r"mailid-(\d+)", enlace)
        f = RX_FECHA_TITULO.search(titulo)
        if not m or not f or f[2].lower() not in MESES:
            continue
        fecha = dt.date(int(f[3]), MESES.index(f[2].lower()) + 1, int(f[1]))
        salida.append({"id": int(m[1]), "url": enlace, "fecha": fecha.isoformat(), "titulo": titulo,
                       "html": item.findtext("description") or ""})
    return salida


# ------------------------------------------------------------------------- boletín
class LectorBoletin(HTMLParser):
    """Recorre el HTML del boletín y saca los enlaces agrupados por apartado."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.apartado: str | None = None
        self.fin = False
        self.items: list[dict] = []
        self._cab: list[str] | None = None      # texto de un h2/h3 de apartado
        self._cab_tag = None
        self._a: dict | None = None             # enlace abierto
        self._pila: list[tuple[str, str]] = []  # (tag, class)
        self._desc: list[str] | None = None     # entradilla de una noticia destacada
        self._desc_nivel = 0
        self._ultimo_destacado: dict | None = None
        self._img: str | None = None            # imagen de la celda actual

    def _dentro(self, cls: str) -> bool:
        return any(cls in c for _, c in self._pila)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = a.get("class") or ""
        if tag not in ("img", "br", "input", "hr", "meta", "link"):
            self._pila.append((tag, cls))
        if self.fin:
            return
        if tag == "td":
            self._img = None
        elif tag == "img" and a.get("src") and ("/k2/items/" in a["src"] or "/com_acymailing/resized/" in a["src"]):
            self._img = a["src"]
        if tag in ("h2", "h3") and "acymailing_title" not in cls and self._a is None \
                and not self._dentro("catItemTitle"):
            self._cab, self._cab_tag = [], tag
        elif tag == "a" and a.get("href"):
            self._a = {"href": a["href"], "txt": [], "destacado": self._dentro("catItemTitle")}
        elif tag == "div" and "catItemBody" in cls and self._ultimo_destacado is not None:
            self._desc, self._desc_nivel = [], len(self._pila)

    def handle_endtag(self, tag):
        if self._pila:
            # cierra hasta la última etiqueta igual (HTML de correo, a veces mal anidado)
            for i in range(len(self._pila) - 1, -1, -1):
                if self._pila[i][0] == tag:
                    del self._pila[i:]
                    break
        if self.fin:
            return
        if self._cab is not None and tag == self._cab_tag:
            t = " ".join("".join(self._cab).split())
            self._cab = None
            if t and not FECHA_CABECERA.match(t):
                if FIN_CONTENIDO.match(t):
                    self.fin = True
                else:
                    self.apartado = t
        elif tag == "a" and self._a is not None:
            enlace, self._a = self._a, None
            t = " ".join("".join(enlace["txt"]).split()).lstrip("» ").strip()
            if self.apartado and len(t) >= 12 and not NO_ITEM.match(t):
                it = {"apartado": self.apartado, "titulo": t, "url": enlace["href"]}
                if self._img:
                    it["imagen"] = self._img
                    self._img = None
                self.items.append(it)
                self._ultimo_destacado = it if enlace["destacado"] else None
        elif tag == "div" and self._desc is not None and len(self._pila) < self._desc_nivel:
            d = " ".join("".join(self._desc).split())
            if d and self._ultimo_destacado is not None:
                self._ultimo_destacado["entradilla"] = d
            self._desc, self._ultimo_destacado = None, None

    def handle_data(self, data):
        if self.fin:
            return
        if self._cab is not None:
            self._cab.append(data)
        if self._a is not None:
            self._a["txt"].append(data)
        if self._desc is not None:
            self._desc.append(data)


def leer_boletin(html_boletin: str) -> list[dict]:
    p = LectorBoletin()
    p.feed(html_boletin)
    p.close()
    vistos, salida = set(), []
    for it in p.items:
        clave = (it["apartado"], it["titulo"])
        if clave not in vistos:
            vistos.add(clave)
            salida.append(it)
    return salida


# -------------------------------------------------------------------------- agenda
RX_EVENTO = re.compile(r"eventodetalle/(\d+)")


def leer_mes(html_mes: str) -> set[int]:
    return {int(x) for x in RX_EVENTO.findall(html_mes)}


def leer_ics(texto: str) -> dict | None:
    """Lee el VEVENT del iCal de un evento de JEvents."""
    texto = re.sub(r"\r?\n[ \t]", "", texto)          # líneas plegadas
    i = texto.find("BEGIN:VEVENT")
    if i < 0:
        return None
    ev = {}
    for linea in texto[i:].splitlines():
        if ":" not in linea:
            continue
        clave, valor = linea.split(":", 1)
        clave = clave.split(";")[0].upper()
        if clave in ("SUMMARY", "CATEGORIES", "DTSTART", "DTEND", "LOCATION", "UID") and clave not in ev:
            v = valor.replace("\\,", ",").replace("\\;", ";").replace("\\n", " ").replace("\\N", " ")
            ev[clave] = " ".join(v.split())
        if linea.startswith("END:VEVENT"):
            break
    if not ev.get("SUMMARY") or not ev.get("DTSTART"):
        return None
    return {
        "titulo": ev["SUMMARY"],
        "categoria": ev.get("CATEGORIES", "") or "Otros",
        "inicio": ev["DTSTART"].rstrip("Z"),
        "fin": ev.get("DTEND", "").rstrip("Z"),
        "lugar": ev.get("LOCATION", ""),
    }


def meses_agenda(ref: dt.date):
    y, m = ref.year, ref.month - AGENDA_MESES_ATRAS
    for _ in range(AGENDA_MESES_ATRAS + AGENDA_MESES_ADELANTE + 1):
        while m < 1:
            y, m = y - 1, m + 12
        while m > 12:
            y, m = y + 1, m - 12
        yield y, m
        m += 1


def fecha_ev(s: str) -> dt.date:
    return dt.date(int(s[:4]), int(s[4:6]), int(s[6:8]))


# ------------------------------------------------------------------ actualización
_leidos_ahora: set[int] = set()   # boletines ya leídos en esta ejecución


def guardar_boletin(b: dict, html_boletin: str, rehacer: bool = False) -> bool:
    _leidos_ahora.add(b["id"])
    destino = DIR_BOLETINES / f"{b['fecha']}_{b['id']}.json"
    if destino.exists() and not rehacer:
        return False
    items = leer_boletin(html_boletin)
    if not items:
        print(f"  aviso: boletín {b['id']} ({b['fecha']}) sin elementos", file=sys.stderr)
        return False
    datos = {k: b[k] for k in ("id", "url", "fecha", "titulo")}
    destino.write_text(json.dumps({**datos, "items": items}, ensure_ascii=False, indent=1), "utf-8")
    print(f"  boletín {b['fecha']} ({len(items)} elementos)")
    return True


def ya_guardados() -> set[int]:
    return {int(f.stem.split("_")[1]) for f in DIR_BOLETINES.glob("*_*.json")}


def boletines_rss(rehacer: bool = False) -> int:
    """Lee el RSS (20 últimos boletines completos) y guarda los que falten."""
    DIR_BOLETINES.mkdir(parents=True, exist_ok=True)
    lista = leer_rss(descargar(URL_RSS))
    if not lista:
        raise RuntimeError("El RSS no trae ningún boletín: ¿ha cambiado la página?")
    guardados = set() if rehacer else ya_guardados()
    return sum(guardar_boletin(b, b["html"], rehacer) for b in lista if b["id"] not in guardados)


def boletines_archivo(paginas: int, rehacer: bool = False) -> int:
    """Recupera boletines antiguos del archivo, uno a uno (solo para cargas iniciales)."""
    DIR_BOLETINES.mkdir(parents=True, exist_ok=True)
    nuevos, guardados = 0, (set() if rehacer else ya_guardados()) | _leidos_ahora
    for p in range(paginas):
        url = URL_ARCHIVO + (f"?limitstart={20 * p}" if p else "")
        lista = leer_archivo(descargar(url))
        if not lista:
            raise RuntimeError("No se encontró ningún boletín en el archivo: ¿ha cambiado la página?")
        for b in lista:
            if b["id"] not in guardados and b["id"] not in _leidos_ahora:
                nuevos += guardar_boletin(b, descargar(b["url"]), rehacer)
    return nuevos


def actualizar_agenda(ref: dt.date) -> int:
    agenda = json.loads(F_AGENDA.read_text("utf-8")) if F_AGENDA.exists() else {}
    ids: set[int] = set()
    for y, m in meses_agenda(ref):
        ids |= leer_mes(descargar(f"{BASE}agenda/eventospormes/{y}/{m}/-"))
    if not ids:
        raise RuntimeError("La agenda no devolvió ninguna actividad: ¿ha cambiado la página?")
    # Se consultan las actividades nuevas y las que aún no han terminado (pueden cambiar)
    por_consultar = []
    for i in sorted(ids):
        ev = agenda.get(str(i))
        if ev is None or fecha_ev(ev["fin"] or ev["inicio"]) >= ref:
            por_consultar.append(i)
    for i in por_consultar:
        ev = leer_ics(descargar(f"{BASE}agenda/icals.icalevent/-?tmpl=component&evid={i}"))
        if ev:
            agenda[str(i)] = ev
    # Desaparecen de la agenda (anuladas) las futuras que ya no están en los listados
    for k in list(agenda):
        if int(k) not in ids and fecha_ev(agenda[k]["inicio"]) > ref:
            del agenda[k]
    F_AGENDA.parent.mkdir(parents=True, exist_ok=True)
    F_AGENDA.write_text(json.dumps(agenda, ensure_ascii=False, indent=1, sort_keys=True), "utf-8")
    print(f"  agenda: {len(ids)} actividades en los listados, {len(por_consultar)} consultadas")
    return len(por_consultar)


# ------------------------------------------------------------------- web estática
def corto(url: str) -> str:
    """Acorta los enlaces para que el JSON de la web pese menos (la plantilla los rehace)."""
    # Enlaces de seguimiento del boletín, en sus dos formas:
    #   index.php?option=com_acymailing&ctrl=url&urlid=60007&mailid=5031
    #   .../boletines/url/urlid-60007/mailid-5031   (en el RSS, a veces con la ruta duplicada)
    m = re.search(r"urlid[=-](\d+)(?:&(?:amp;)?|/|&(?:amp;)?subid=[^&]*&(?:amp;)?)mailid[=-](\d+)", url)
    if m:
        return f"a{m[1]}.{m[2]}"
    m = re.search(r"/servicios/actualidad/(.+?)(?:\?|$)", url)
    return m[1] if m else url


def generar_web(ref: dt.date) -> None:
    desde = (ref - dt.timedelta(days=DIAS_WEB)).isoformat()
    boletines = []
    for f in sorted(DIR_BOLETINES.glob("*.json"), reverse=True):
        if f.name[:10] >= desde:
            boletines.append(json.loads(f.read_text("utf-8")))
    boletines.sort(key=lambda b: (b["fecha"], b["id"]), reverse=True)

    secs: list[str] = []
    items: dict[tuple[str, str], list] = {}
    for b in boletines:                       # del más reciente al más antiguo
        d = b["fecha"].replace("-", "")
        for it in b["items"]:
            if it["apartado"] not in secs:
                secs.append(it["apartado"])
            clave = (it["apartado"], it["titulo"])
            if clave not in items:
                fila = [secs.index(it["apartado"]), it["titulo"], corto(it["url"]), d, d]
                if it.get("entradilla") or it.get("imagen"):
                    fila.append(it.get("entradilla", ""))
                if it.get("imagen"):
                    fila.append(it["imagen"].replace(BASE + "media/", ""))
                items[clave] = fila
            items[clave][3] = d               # primera aparición (la más antigua)
    # El orden de apartados de la plantilla espera estos índices fijos:
    orden = ["Actualidad universitaria", "Otras noticias", "Esta semana en la UCO. Agenda de Actividades",
             "Convocatorias Abiertas", "Investigación", "Innovación y Transferencia",
             "Relaciones Internacionales", "Información administrativa", "Representación laboral",
             "UCOcultura", "Centros Universitarios de Desarrollo", "Estudios", "Biblioteca",
             "Proyección Internacional"]
    nuevos = orden + [s for s in secs if s not in orden]
    for fila in items.values():
        fila[0] = nuevos.index(secs[fila[0]])
    web_boletines = {
        "actualizado": dt.datetime.now().strftime("%Y-%m-%dT%H:%M"),
        "b": [f"{b['fecha'].replace('-', '')}:{b['id']}" for b in boletines],
        "secs": nuevos,
        "i": list(items.values()),
    }

    agenda = json.loads(F_AGENDA.read_text("utf-8")) if F_AGENDA.exists() else {}
    limite = ref - dt.timedelta(days=AGENDA_DIAS_WEB_ATRAS)
    cats: list[str] = []
    evs = []
    for k, ev in sorted(agenda.items(), key=lambda kv: kv[1]["inicio"]):
        if fecha_ev(ev["fin"] or ev["inicio"]) < limite:
            continue
        if ev["categoria"] not in cats:
            cats.append(ev["categoria"])
        evs.append([int(k), ev["titulo"], cats.index(ev["categoria"]), ev["inicio"], ev["fin"], ev["lugar"]])
    web_eventos = {"cats": cats, "ev": evs}

    if SITIO.exists():
        shutil.rmtree(SITIO)
    SITIO.mkdir()
    shutil.copy(PLANTILLA, SITIO / "index.html")
    for f in DIR_WEB.glob("*"):
        shutil.copy(f, SITIO / f.name)
    (SITIO / "boletines.json").write_text(json.dumps(web_boletines, ensure_ascii=False), "utf-8")
    (SITIO / "eventos.json").write_text(json.dumps(web_eventos, ensure_ascii=False), "utf-8")
    (SITIO / ".nojekyll").write_text("")
    print(f"  web: {len(boletines)} boletines, {len(items)} avisos, {len(evs)} actividades")


# Fallos de conexión con la UCO (servidor caído o lento): no son errores del programa.
# En las comprobaciones programadas se avisa y se reintenta a la hora siguiente.
ERRORES_RED = (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException)


def aviso_red(que: str, e: Exception) -> None:
    msg = f"La web de la UCO no respondió al consultar {que} ({e}). Se reintentará en la próxima comprobación."
    print(f"  aviso: {msg}", file=sys.stderr)
    if os.environ.get("GITHUB_ACTIONS"):
        print(f"::warning title=UCO sin respuesta::{msg}")


def leer_estado() -> dict:
    return json.loads(F_ESTADO.read_text("utf-8")) if F_ESTADO.exists() else {}


def avisar_github(cambios: bool) -> None:
    salida = os.environ.get("GITHUB_OUTPUT")
    if salida:
        with open(salida, "a", encoding="utf-8") as f:
            f.write(f"cambios={'si' if cambios else 'no'}\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--forzar", action="store_true", help="actualizar agenda y web aunque no haya boletín nuevo")
    ap.add_argument("--paginas", type=int, default=0, help="recuperar boletines antiguos del archivo")
    ap.add_argument("--rehacer", action="store_true", help="volver a leer los boletines ya guardados (con --paginas)")
    ap.add_argument("--sin-red", action="store_true", help="no descargar nada; solo generar la web")
    args = ap.parse_args(argv)
    ahora = dt.datetime.now()
    ref = ahora.date()
    estado = leer_estado()

    if args.sin_red:
        generar_web(ref)
        avisar_github(True)
        return 0

    nuevos = 0
    primera_vez = not any(DIR_BOLETINES.glob("*_*.json"))
    hay_de_hoy = any(DIR_BOLETINES.glob(f"{ref.isoformat()}_*.json"))
    if hay_de_hoy and not (args.forzar or args.paginas):
        print("Ya está el boletín de hoy: no se consulta el RSS.")
    else:
        print("Boletines (RSS):")
        try:
            nuevos += boletines_rss(args.rehacer)
        except ERRORES_RED as e:
            aviso_red("el RSS de boletines", e)
    if args.paginas or primera_vez:
        print("Boletines (archivo):")
        try:
            nuevos += boletines_archivo(max(args.paginas, 2), args.rehacer)
        except ERRORES_RED as e:
            aviso_red("el archivo de boletines", e)
    print(f"  {nuevos} boletines nuevos")

    agenda_hoy = estado.get("agenda") == ref.isoformat()
    refrescar_agenda = args.forzar or nuevos > 0 or primera_vez or \
        (not agenda_hoy and ahora.hour >= HORA_ULTIMA_COMPROBACION)
    if refrescar_agenda:
        print("Agenda:")
        try:
            actualizar_agenda(ref)
            estado["agenda"] = ref.isoformat()
        except ERRORES_RED as e:
            aviso_red("la agenda", e)
            refrescar_agenda = False

    cambios = nuevos > 0 or refrescar_agenda
    if cambios:
        estado["actualizado"] = ahora.strftime("%Y-%m-%dT%H:%M")
        F_ESTADO.write_text(json.dumps(estado, ensure_ascii=False, indent=1), "utf-8")
        print("Web:")
        generar_web(ref)
    else:
        print("Sin cambios: no se regenera la web.")
    avisar_github(cambios)
    return 0


if __name__ == "__main__":
    sys.exit(main())
