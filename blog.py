"""Sitio y blog de Velazquez Global Strategy.

Uso:
    python3 blog.py nueva "Título de la publicación" [--area geopolitica] [--formato senal|radar|analisis]
    python3 blog.py construir      # arma el sitio completo en _site/
    python3 blog.py resumen [--dias 15]   # texto para el boletín (Substack)
    python3 blog.py linkedin <publicación> | --semana   # texto para un post de LinkedIn
    python3 blog.py portfolio      # arma _portfolio/ para el repo público de portfolio

La portada sale de portada.html (diseño) + portada.md (textos y fecha de edición).

Cada publicación es un archivo Markdown en publicaciones/ con este encabezado:

    ---
    titulo: Título
    fecha: 2026-11-20
    area: geopolitica        (geopolitica, ciberdefensa, finanzas o general)
    resumen: Una o dos líneas para el listado y para la vista previa al compartir.
    borrador: no             (si dice "si", no se publica)
    ---

GitHub Actions corre "construir" y sube _site/ al repo público
velazquez-global-strategy-web, desde donde publican Cloudflare y GitHub Pages.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import sys
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path

import markdown

RAIZ = Path(__file__).resolve().parent
PUBLICACIONES = RAIZ / "publicaciones"
IMAGENES = RAIZ / "imagenes"
MARCA = RAIZ / "marca"  # logo e iconos (las fuentes no se publican)
SALIDA = RAIZ / "_site"
# Dirección principal del sitio (RSS, mapa del sitio, vista previa al compartir).
# En GitHub se cambia con la variable de repositorio SITIO_URL, sin tocar el código.
SITIO_URL = (
    os.environ.get("SITIO_URL") or "https://velazquez-global-strategy-web.velaz.workers.dev"
).rstrip("/")
# Correo de los botones Contactar y Solicitar suscripción. No se escribe en el código:
# sale de la variable SITIO_CORREO (en GitHub, variable de repositorio). En el HTML se
# arma con JavaScript, así no queda entero para los robots que juntan direcciones.
CORREO = os.environ.get("SITIO_CORREO", "").strip()

NOMBRE = "Velazquez Global Strategy"
DESCRIPCION = "Inteligencia estratégica independiente para quienes toman decisiones."
IMAGEN_COMPARTIR = "imagenes/compartir.png"  # 1200 x 630

AREAS = {
    "geopolitica": "Geopolítica Global",
    "ciberdefensa": "Ciberdefensa",
    "finanzas": "Análisis Financiero",
    "general": "Análisis general",
}
# Secciones de portada.md y el prefijo de sus marcas en portada.html.
SECCIONES_PORTADA = {
    "Executive Summary": "es",
    "Geopolítica Global": "geo",
    "Ciberdefensa": "ciber",
    "Análisis Financiero": "fin",
}
MARCAS_PORTADA = ("es_tema", "es_titular", "es_cuerpo", "es_implicaciones") + tuple(
    f"{p}_{c}" for p in ("geo", "ciber", "fin") for c in ("resumen", "lectura", "observar")
)
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sept", "oct", "nov", "dic"]


def fecha_texto(d: date) -> str:
    return f"{d.day:02d} {MESES[d.month - 1]} {d.year}"


@dataclass
class Publicacion:
    slug: str
    titulo: str
    fecha: date
    area: str
    resumen: str
    cuerpo_html: str

    @property
    def area_nombre(self) -> str:
        return AREAS[self.area]

    @property
    def url(self) -> str:
        return f"{SITIO_URL}/blog/{self.slug}/"


def slugify(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", texto.lower()).strip("-")[:80] or "publicacion"


def separar_encabezado(texto: str, nombre: str) -> tuple[dict[str, str], str]:
    partes = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", texto, re.S)
    if not partes:
        sys.exit(f"Error: {nombre} no tiene el encabezado entre líneas ---")
    datos = {}
    for linea in partes.group(1).splitlines():
        if ":" in linea:
            clave, valor = linea.split(":", 1)
            datos[clave.strip().lower()] = valor.strip()
    return datos, partes.group(2)


def leer_fecha(valor: str, nombre: str) -> date:
    try:
        return date.fromisoformat(valor)
    except ValueError:
        sys.exit(f"Error: en {nombre} la fecha tiene que ser AAAA-MM-DD")


def leer_publicacion(ruta: Path) -> Publicacion | None:
    datos, cuerpo = separar_encabezado(ruta.read_text(encoding="utf-8"), ruta.name)
    if datos.get("borrador", "no").lower() in ("si", "sí", "yes", "true"):
        return None
    for campo in ("titulo", "fecha"):
        if not datos.get(campo):
            sys.exit(f"Error: a {ruta.name} le falta '{campo}' en el encabezado")
    area = datos.get("area", "general").lower()
    if area not in AREAS:
        sys.exit(f"Error: en {ruta.name} el área tiene que ser una de: {', '.join(AREAS)}")
    if ruta.stem in AREAS:
        sys.exit(f"Error: {ruta.name} no puede llamarse como un área")
    return Publicacion(
        slug=ruta.stem,
        titulo=datos["titulo"],
        fecha=leer_fecha(datos["fecha"], ruta.name),
        area=area,
        resumen=datos.get("resumen", ""),
        cuerpo_html=markdown.markdown(cuerpo, extensions=["extra", "sane_lists"], output_format="html"),
    )


def cargar_publicaciones() -> list[Publicacion]:
    hoy = date.today()
    pubs = []
    for ruta in sorted(PUBLICACIONES.glob("*.md")):
        if ruta.name.startswith("_"):
            continue
        pub = leer_publicacion(ruta)
        if pub and pub.fecha <= hoy:  # las de fecha futura esperan su día
            pubs.append(pub)
    return sorted(pubs, key=lambda p: (p.fecha, p.slug), reverse=True)


# ------------------------------------------------------------------- portada

def md_en_linea(texto: str) -> str:
    """Markdown de una línea (negritas, enlaces) sin el <p> que lo envuelve."""
    return re.sub(r"^<p>(.*)</p>$", r"\1", markdown.markdown(texto.strip()), flags=re.S)


def leer_portada() -> tuple[date, dict[str, str]]:
    nombre = "portada.md"
    datos, cuerpo = separar_encabezado((RAIZ / nombre).read_text(encoding="utf-8"), nombre)
    if not datos.get("edicion"):
        sys.exit(f"Error: a {nombre} le falta 'edicion' en el encabezado")
    edicion = leer_fecha(datos["edicion"], nombre)
    cuerpo = re.sub(r"<!--.*?-->", "", cuerpo, flags=re.S)
    trozos = re.split(r"^## +(.+?)\s*$", cuerpo, flags=re.M)
    marcas: dict[str, str] = {}
    for titulo, contenido in zip(trozos[1::2], trozos[2::2]):
        prefijo = SECCIONES_PORTADA.get(titulo)
        if not prefijo:
            sys.exit(f"Error: en {nombre} la sección '## {titulo}' no existe. "
                     f"Tienen que ser: {', '.join(SECCIONES_PORTADA)}")
        lineas = contenido.strip("\n").splitlines()
        while lineas and (m := re.match(r"^([a-z]+):\s*(.+)$", lineas[0])):
            marcas[f"{prefijo}_{m.group(1)}"] = html.escape(m.group(2).strip())
            lineas.pop(0)
        if prefijo != "es":
            continue
        partes = re.split(r"^### +Implicaciones.*$", "\n".join(lineas), maxsplit=1, flags=re.M)
        texto, lista = partes[0], (partes[1] if len(partes) > 1 else "")
        parrafos = [p for p in re.split(r"\n\s*\n", texto.strip()) if p.strip()]
        marcas["es_cuerpo"] = "\n".join(
            f'                <p class="{"mt-5" if i == 0 else "mt-4"} max-w-2xl text-sm leading-7 text-muted">'
            f"{md_en_linea(p)}</p>"
            for i, p in enumerate(parrafos)
        )
        marcas["es_implicaciones"] = "\n".join(
            f'                  <li class="border-l border-signal/60 pl-3">{md_en_linea(l[2:])}</li>'
            for l in lista.splitlines() if l.startswith("- ")
        )
    if faltan := [m for m in MARCAS_PORTADA if not marcas.get(m)]:
        sys.exit(f"Error: en {nombre} falta completar: {', '.join(faltan)}")
    return edicion, marcas


def enlaces_portada(analisis: str, pubs: list[Publicacion]) -> dict[str, str]:
    """Enlaces de la portada al blog.

    - Executive Summary: si portada.md tiene "analisis: <nombre del archivo sin .md>",
      un botón al análisis completo (solo si ya está publicado).
    - Tarjetas de áreas: un enlace a las publicaciones del área, solo si tiene alguna.
    """
    marcas = {"es_enlace": ""}
    slug = html.unescape(analisis).removesuffix(".md")
    if slug:
        if any(p.slug == slug for p in pubs):
            marcas["es_enlace"] = (
                '                <a class="mt-6 inline-flex items-center gap-3 border border-line px-4 py-2.5 '
                'font-mono text-[10px] uppercase tracking-wider text-slate-300 transition '
                f'hover:border-signal/50 hover:text-signal" href="blog/{slug}/">'
                'Leer el análisis completo <span aria-hidden="true">↗</span></a>'
            )
        else:
            print(f"Aviso: portada.md enlaza a '{slug}', que todavía no está publicada; no se muestra el enlace.")
    for prefijo, area in (("geo", "geopolitica"), ("ciber", "ciberdefensa"), ("fin", "finanzas")):
        cantidad = sum(p.area == area for p in pubs)
        marcas[f"{prefijo}_enlace"] = (
            f'              <a class="mt-5 inline-flex items-center gap-2 font-mono text-[9px] uppercase '
            f'tracking-[0.16em] text-signal hover:underline" href="blog/{area}/">'
            f'{cantidad} {"publicación" if cantidad == 1 else "publicaciones"} del área '
            f'<span aria-hidden="true">↗</span></a>'
        ) if cantidad else ""
    return marcas


def completar_plantilla(plantilla: str, marcas: dict[str, str]) -> str:
    usadas = set(re.findall(r"\{\{(\w+)\}\}", plantilla))
    if faltan := usadas - marcas.keys():
        sys.exit(f"Error: portada.html usa marcas sin valor: {', '.join(sorted(faltan))}")
    return re.sub(r"\{\{(\w+)\}\}", lambda m: marcas[m.group(1)], plantilla)


# ---------------------------------------------------------------- plantillas

def meta_compartir(titulo: str, descripcion: str, url: str, tipo: str = "website") -> str:
    """Enlace canónico y etiquetas para la vista previa en LinkedIn, WhatsApp, X, etc."""
    e = html.escape
    imagen = f"{SITIO_URL}/{IMAGEN_COMPARTIR}"
    return f"""    <link rel="icon" type="image/svg+xml" href="{SITIO_URL}/marca/favicon.svg" />
    <link rel="icon" type="image/png" sizes="64x64" href="{SITIO_URL}/marca/favicon-64.png" />
    <link rel="canonical" href="{url}" />
    <link rel="alternate" type="application/rss+xml" title="{NOMBRE}" href="{SITIO_URL}/feed.xml" />
    <meta property="og:type" content="{tipo}" />
    <meta property="og:site_name" content="{NOMBRE}" />
    <meta property="og:locale" content="es_AR" />
    <meta property="og:title" content="{e(titulo)}" />
    <meta property="og:description" content="{e(descripcion)}" />
    <meta property="og:url" content="{url}" />
    <meta property="og:image" content="{imagen}" />
    <meta property="og:image:width" content="1200" />
    <meta property="og:image:height" content="630" />
    <meta name="twitter:card" content="summary_large_image" />"""


CABECERA = """<!doctype html>
<html lang="es">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <meta name="description" content="{descripcion}" />
    <meta name="theme-color" content="#080b0f" />
    <title>{titulo}</title>
{meta}
    <script src="https://cdn.tailwindcss.com?plugins=typography"></script>
    <script>
      tailwind.config = {{
        theme: {{
          extend: {{
            colors: {{ ink: "#080b0f", panel: "#0d1218", line: "#202a33", muted: "#87939e", signal: "#b8e986" }},
            fontFamily: {{
              sans: ["DM Sans", "ui-sans-serif", "system-ui", "sans-serif"],
              mono: ["IBM Plex Mono", "ui-monospace", "monospace"],
            }},
          }},
        }},
      }};
    </script>
    <link rel="preconnect" href="https://fonts.googleapis.com" />
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
    <link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=IBM+Plex+Mono:wght@400;500;600&display=swap" rel="stylesheet" />
    <style>
      body {{ background-image: radial-gradient(ellipse at 50% -25%, rgba(184, 233, 134, 0.075), transparent 48%); }}
      ::selection {{ color: #080b0f; background: #b8e986; }}
    </style>
  </head>
  <body class="min-h-screen bg-ink font-sans text-slate-100 antialiased">
    <header class="border-b border-line/80 bg-ink/90">
      <nav aria-label="Navegación principal" class="mx-auto flex h-[72px] {ancho} items-center justify-between px-5 sm:px-8">
        <a href="{raiz}" class="group flex items-center gap-3" aria-label="Velazquez Global Strategy, inicio">
          <span class="grid h-9 w-9 place-items-center border border-signal/40 font-mono text-sm font-semibold text-signal transition-colors group-hover:bg-signal group-hover:text-ink" aria-hidden="true">V.</span>
          <span class="leading-tight">
            <span class="block text-[11px] font-semibold uppercase tracking-[0.16em] text-slate-100">Velazquez</span>
            <span class="mt-1 block font-mono text-[9px] uppercase tracking-[0.18em] text-muted">Global Strategy</span>
          </span>
        </a>
        <div class="flex items-center gap-5">
          <a class="font-mono text-[10px] uppercase tracking-wider text-muted transition hover:text-signal" href="{raiz}blog/">Publicaciones</a>
          <a class="font-mono text-[10px] uppercase tracking-wider text-signal transition hover:text-white" href="{raiz}mercados/">Mercados</a>
          <a class="font-mono text-[10px] uppercase tracking-wider text-muted transition hover:text-signal" href="{raiz}indicadores/">Indicadores</a>
          <a class="font-mono text-[10px] uppercase tracking-wider text-muted transition hover:text-signal" href="{raiz}#briefings">Boletín</a>
        </div>
      </nav>
    </header>
    <main class="mx-auto {ancho} px-5 {relleno} sm:px-8">
"""

PIE = """    </main>
    <footer class="border-t border-line">
      <div class="mx-auto flex {ancho} flex-col gap-4 px-5 py-7 sm:flex-row sm:items-center sm:justify-between sm:px-8">
        <p class="font-mono text-[9px] uppercase tracking-[0.16em] text-muted">© {anio} Velazquez Global Strategy</p>
        <a class="font-mono text-[9px] uppercase tracking-[0.16em] text-slate-500 hover:text-signal" href="{raiz}feed.xml">RSS</a>
      </div>
    </footer>
  </body>
</html>
"""


def pagina(titulo: str, descripcion: str, url: str, cuerpo: str, raiz: str, tipo: str = "website",
           ancho: str = "max-w-4xl", relleno: str = "py-14 sm:py-20") -> str:
    e = html.escape
    return (
        CABECERA.format(titulo=e(titulo), descripcion=e(descripcion), raiz=raiz, ancho=ancho, relleno=relleno,
                        meta=meta_compartir(titulo, descripcion, url, tipo))
        + cuerpo
        + PIE.format(anio=date.today().year, raiz=raiz, ancho=ancho)
    )


def tarjeta(pub: Publicacion, href: str) -> str:
    e = html.escape
    resumen = f'<p class="mt-3 text-sm leading-6 text-muted">{e(pub.resumen)}</p>' if pub.resumen else ""
    return f"""        <article class="border border-line bg-panel p-6 transition hover:border-signal/40 sm:p-7">
          <p class="flex flex-wrap items-center gap-3 font-mono text-[10px] uppercase tracking-wider text-muted">
            <span class="h-1.5 w-1.5 rounded-full bg-signal"></span>
            <time datetime="{pub.fecha.isoformat()}">{fecha_texto(pub.fecha)}</time>
            <span class="text-line">/</span>
            {e(pub.area_nombre)}
          </p>
          <h2 class="mt-4 text-xl font-medium leading-snug text-white">
            <a class="hover:text-signal" href="{href}">{e(pub.titulo)}</a>
          </h2>
          {resumen}
        </article>
"""


def filtro_areas(activa: str | None, prefijo: str) -> str:
    """Botones para filtrar el blog por área. prefijo lleva a la carpeta blog/."""
    def boton(texto: str, href: str, es_activa: bool) -> str:
        clase = ("border-signal/60 text-signal" if es_activa
                 else "border-line text-muted hover:border-signal/40 hover:text-white")
        actual = ' aria-current="page"' if es_activa else ""
        return (f'          <a class="border px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider transition {clase}"'
                f' href="{href}"{actual}>{html.escape(texto)}</a>\n')
    botones = boton("Todas", prefijo or "./", activa is None)
    botones += "".join(boton(nombre, f"{prefijo}{clave}/", activa == clave) for clave, nombre in AREAS.items())
    return f'      <nav aria-label="Filtrar por área" class="mt-8 flex flex-wrap gap-2">\n{botones}      </nav>\n'


def html_listado(pubs: list[Publicacion], area: str | None) -> str:
    """Listado del blog: todas las publicaciones (area=None) o las de un área."""
    prefijo = "../" if area else ""
    if pubs:
        lista = "".join(tarjeta(p, f"{prefijo}{p.slug}/") for p in pubs)
    else:
        vacio = "Todavía no hay publicaciones en esta área." if area else "Próximamente."
        lista = f'        <p class="border border-line bg-panel p-7 text-sm text-muted">{vacio}</p>\n'
    titulo = AREAS[area] if area else "Publicaciones"
    descripcion = (f"Publicaciones de {AREAS[area]} de Velazquez Global Strategy." if area
                   else "Análisis diario sobre geopolítica, ciberdefensa y riesgo financiero.")
    cuerpo = f"""      <p class="font-mono text-[10px] uppercase tracking-[0.2em] text-signal">Análisis diario</p>
      <h1 class="mt-3 text-4xl font-medium tracking-tight text-white sm:text-5xl">{html.escape(titulo)}</h1>
      <p class="mt-4 max-w-xl text-sm leading-7 text-muted">Lecturas breves sobre geopolítica, ciberdefensa y riesgo financiero.</p>
{filtro_areas(area, prefijo)}      <div class="mt-8 grid gap-3">
{lista}      </div>
"""
    url = f"{SITIO_URL}/blog/{area}/" if area else f"{SITIO_URL}/blog/"
    return pagina(f"{titulo} — {NOMBRE}", descripcion, url, cuerpo, raiz="../../" if area else "../")


def seguir_leyendo(pub: Publicacion, pubs: list[Publicacion]) -> str:
    """Hasta 3 publicaciones para seguir: primero las de la misma área, después las más nuevas."""
    otras = [p for p in pubs if p.slug != pub.slug]
    elegidas = [p for p in otras if p.area == pub.area][:3]
    elegidas += [p for p in otras if p not in elegidas][: 3 - len(elegidas)]
    if not elegidas:
        return ""
    tarjetas = "".join(tarjeta(p, f"../{p.slug}/") for p in elegidas)
    return f"""      <section class="mt-16 border-t border-line pt-10" aria-labelledby="seguir">
        <h2 id="seguir" class="font-mono text-[10px] uppercase tracking-[0.2em] text-signal">Seguir leyendo</h2>
        <div class="mt-6 grid gap-3">
{tarjetas}        </div>
      </section>
"""


def html_publicacion(pub: Publicacion, pubs: list[Publicacion]) -> str:
    e = html.escape
    cuerpo = f"""      <article>
        <a class="font-mono text-[10px] uppercase tracking-wider text-muted hover:text-signal" href="../">← Publicaciones</a>
        <p class="mt-8 flex flex-wrap items-center gap-3 font-mono text-[10px] uppercase tracking-wider text-signal">
          <time datetime="{pub.fecha.isoformat()}">{fecha_texto(pub.fecha)}</time>
          <span class="text-line">/</span>
          <a class="hover:underline" href="../{pub.area}/">{e(pub.area_nombre)}</a>
        </p>
        <h1 class="mt-4 text-3xl font-medium leading-tight tracking-tight text-white sm:text-5xl">{e(pub.titulo)}</h1>
        <div class="prose prose-invert mt-10 max-w-none prose-a:text-signal prose-headings:font-medium prose-p:text-slate-300">
{pub.cuerpo_html}
        </div>
        <div class="mt-14 border-t border-line pt-8">
          <a class="inline-flex items-center gap-3 bg-signal px-5 py-3 text-xs font-semibold uppercase tracking-wider text-ink transition hover:bg-[#caf5a0]" href="../../#briefings">
            Recibir el boletín <span aria-hidden="true">↗</span>
          </a>
        </div>
      </article>
{seguir_leyendo(pub, pubs)}"""
    return pagina(f"{pub.titulo} — {NOMBRE}", pub.resumen or pub.titulo, pub.url, cuerpo,
                  raiz="../../", tipo="article")


def html_ultimas(pubs: list[Publicacion]) -> str:
    """Bloque de la portada con las 3 últimas publicaciones."""
    if not pubs:
        return ""
    tarjetas = "".join(tarjeta(p, f"blog/{p.slug}/") for p in pubs[:3])
    return f"""<section id="publicaciones" class="border-t border-line">
        <div class="mx-auto max-w-7xl px-5 py-16 sm:px-8 sm:py-20">
          <div class="flex flex-col justify-between gap-5 sm:flex-row sm:items-end">
            <div>
              <p class="font-mono text-[10px] uppercase tracking-[0.2em] text-signal">Análisis diario</p>
              <h2 class="mt-3 text-3xl font-medium tracking-tight text-white sm:text-4xl">Últimas publicaciones</h2>
            </div>
            <a class="font-mono text-[10px] uppercase tracking-wider text-muted hover:text-signal" href="blog/">Ver todas ↗</a>
          </div>
          <div class="mt-9 grid gap-3 md:grid-cols-3">
{tarjetas}          </div>
        </div>
      </section>"""


def xml_feed(pubs: list[Publicacion]) -> str:
    e = html.escape
    items = []
    for p in pubs[:30]:
        cuando = datetime(p.fecha.year, p.fecha.month, p.fecha.day, 12, tzinfo=timezone.utc)
        items.append(f"""    <item>
      <title>{e(p.titulo)}</title>
      <link>{p.url}</link>
      <guid>{p.url}</guid>
      <pubDate>{format_datetime(cuando)}</pubDate>
      <category>{e(p.area_nombre)}</category>
      <description>{e(p.resumen or p.titulo)}</description>
    </item>""")
    return f"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0">
  <channel>
    <title>{NOMBRE}</title>
    <link>{SITIO_URL}/</link>
    <description>{DESCRIPCION}</description>
    <language>es</language>
{chr(10).join(items)}
  </channel>
</rss>
"""


def xml_sitemap(pubs: list[Publicacion], edicion: date, con_indicadores: bool = False) -> str:
    ultima = max([edicion] + [p.fecha for p in pubs])
    urls = [(f"{SITIO_URL}/", ultima), (f"{SITIO_URL}/blog/", ultima)]
    if con_indicadores:
        urls += [(f"{SITIO_URL}/mercados/", date.today()), (f"{SITIO_URL}/indicadores/", date.today())]
    for clave in AREAS:
        del_area = [p.fecha for p in pubs if p.area == clave]
        if del_area:
            urls.append((f"{SITIO_URL}/blog/{clave}/", max(del_area)))
    urls += [(p.url, p.fecha) for p in pubs]
    filas = "\n".join(f"  <url><loc>{u}</loc><lastmod>{d.isoformat()}</lastmod></url>" for u, d in urls)
    return f"""<?xml version="1.0" encoding="utf-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
{filas}
</urlset>
"""


# ------------------------------------------------------------------ comandos

def armar_indicadores() -> bool:
    """Arma /mercados/ y /indicadores/ si hay datos bajados (python3 indicadores.py)."""
    import indicadores
    if not indicadores.ARCHIVO.exists():
        print("Aviso: no hay datos/indicadores.json; se omiten las páginas de mercados e indicadores.")
        return False
    try:
        datos = json.loads(indicadores.ARCHIVO.read_text(encoding="utf-8"))
        cuerpo_mercados, cuerpo_indicadores = indicadores.html_paginas(datos)
    except (KeyError, ValueError, IndexError) as exc:
        print(f"Aviso: datos de indicadores incompletos ({exc!r}); se omiten las páginas.")
        return False
    paginas = {
        "mercados": (f"Mercados en vivo — {NOMBRE}",
                     "Dólar, riesgo país, acciones, CEDEARs y cripto en vivo, con datos públicos.", cuerpo_mercados),
        "indicadores": (f"Indicadores y proyecciones — {NOMBRE}",
                        "Brecha cambiaria, tasas, inflación, riesgo país, reservas y vulnerabilidades, con datos públicos.",
                        cuerpo_indicadores),
    }
    for carpeta, (titulo, descripcion, cuerpo) in paginas.items():
        (SALIDA / carpeta).mkdir()
        (SALIDA / carpeta / "index.html").write_text(
            pagina(titulo, descripcion, f"{SITIO_URL}/{carpeta}/", cuerpo, "../",
                   ancho="max-w-6xl", relleno="py-6 sm:py-8"), encoding="utf-8")
    return True


def construir(_args) -> None:
    pubs = cargar_publicaciones()
    edicion, marcas = leer_portada()
    if "@" in CORREO:
        usuario, dominio = CORREO.split("@", 1)
    else:
        usuario = dominio = ""
        print("Aviso: falta la variable SITIO_CORREO; los botones de correo no van a funcionar.")
    marcas |= {
        "edicion_iso": edicion.isoformat(),
        "edicion_texto": fecha_texto(edicion),
        "ultimas": html_ultimas(pubs),
        "meta": meta_compartir(f"{NOMBRE} — Inteligencia para decidir", DESCRIPCION, f"{SITIO_URL}/"),
        "correo_usuario": usuario,
        "correo_dominio": dominio,
    }
    marcas |= enlaces_portada(marcas.pop("es_analisis", ""), pubs)
    portada = completar_plantilla((RAIZ / "portada.html").read_text(encoding="utf-8"), marcas)

    if SALIDA.exists():
        shutil.rmtree(SALIDA)
    (SALIDA / "blog").mkdir(parents=True)
    (SALIDA / "index.html").write_text(portada, encoding="utf-8")
    (SALIDA / "blog" / "index.html").write_text(html_listado(pubs, None), encoding="utf-8")
    for clave in AREAS:
        (SALIDA / "blog" / clave).mkdir()
        del_area = [p for p in pubs if p.area == clave]
        (SALIDA / "blog" / clave / "index.html").write_text(html_listado(del_area, clave), encoding="utf-8")
    for p in pubs:
        (SALIDA / "blog" / p.slug).mkdir()
        (SALIDA / "blog" / p.slug / "index.html").write_text(html_publicacion(p, pubs), encoding="utf-8")
    if IMAGENES.exists():
        shutil.copytree(IMAGENES, SALIDA / "imagenes")
    if MARCA.exists():
        shutil.copytree(MARCA, SALIDA / "marca", ignore=shutil.ignore_patterns("fuentes"))
    hay_indicadores = armar_indicadores()
    (SALIDA / "feed.xml").write_text(xml_feed(pubs), encoding="utf-8")
    (SALIDA / "sitemap.xml").write_text(xml_sitemap(pubs, edicion, hay_indicadores), encoding="utf-8")
    (SALIDA / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {SITIO_URL}/sitemap.xml\n",
                                       encoding="utf-8")
    (SALIDA / ".nojekyll").write_text("", encoding="utf-8")
    print(f"Sitio armado en {SALIDA}: portada del {fecha_texto(edicion)} y {len(pubs)} publicaciones.")


def nueva(args) -> None:
    hoy = date.today().isoformat()
    ruta = PUBLICACIONES / f"{hoy}-{slugify(args.titulo)}.md"
    if ruta.exists():
        sys.exit(f"Ya existe {ruta.relative_to(RAIZ)}")
    PUBLICACIONES.mkdir(exist_ok=True)
    ruta.write_text(f"""---
titulo: {args.titulo}
fecha: {hoy}
area: {args.area}
resumen:
borrador: no
---

{FORMATOS[args.formato]}""", encoding="utf-8")
    print(f"Creada {ruta.relative_to(RAIZ)}")


# Esqueletos de los formatos del blog (señal diaria, radar semanal y análisis). Se borran las indicaciones al escribir.
FORMATOS = {
    "senal": """Un párrafo con el hecho: qué pasó, dónde y cuándo, con enlace a la fuente.

## Por qué importa

Dos o tres párrafos: a quién afecta y por qué una organización debería prestarle atención.

## Qué mirar

- Una señal que confirmaría que el tema escala.
- Una señal que indicaría que pierde fuerza.
- Una decisión que conviene revisar ahora.
""",
    "radar": """Los hechos de la semana que importan para decidir, en una línea cada uno.

## Geopolítica

- **Hecho:** una línea. [Fuente](https://)

## Ciberdefensa

- **Hecho:** una línea. [Fuente](https://)

## Finanzas y riesgo

- **Hecho:** una línea. [Fuente](https://)

## Lo que viene

- Fecha o evento de la semana próxima a seguir.
""",
    "analisis": """Un párrafo con la tesis: la conclusión principal, en dos o tres oraciones.

## Contexto

Qué hay que saber para entender el tema.

## Lectura estratégica

Qué cambia para empresas e instituciones, y por qué.

## Escenarios

- **Base:** lo más probable.
- **Alternativo:** lo que cambiaría el cuadro.

## Implicaciones ejecutivas

- Una acción concreta.
- Otra acción concreta.
""",
}


def resumen(args) -> None:
    desde = date.today() - timedelta(days=args.dias)
    pubs = [p for p in cargar_publicaciones() if p.fecha > desde]
    if not pubs:
        print(f"No hay publicaciones en los últimos {args.dias} días.")
        return
    print(f"# Boletín de inteligencia — {date.today().strftime('%d/%m/%Y')}\n")
    for area, nombre in AREAS.items():
        del_area = [p for p in pubs if p.area == area]
        if not del_area:
            continue
        print(f"## {nombre}\n")
        for p in reversed(del_area):
            print(f"**{p.titulo}** ({p.fecha.strftime('%d/%m')})  ")
            if p.resumen:
                print(f"{p.resumen}  ")
            print(f"{p.url}\n")


# ----------------------------------------------------------------- portfolio

# Lo que va al repo público de portfolio. Nunca AGENTS.md, TASKS.md, PLAN.md,
# linkedin/ ni borradores: el resto del repo es privado.
ARCHIVOS_PORTFOLIO = ["blog.py", "indicadores.py", "portada.html", "portada.md", "requirements.txt",
                      ".github/workflows/publicar.yml", ".github/subir.sh"]


def portfolio(_args) -> None:
    """Arma _portfolio/ con el código y solo las publicaciones ya publicadas."""
    destino = RAIZ / "_portfolio"
    if destino.exists():
        shutil.rmtree(destino)
    shutil.copytree(RAIZ / "portfolio", destino)  # README en inglés y capturas
    for rel in ARCHIVOS_PORTFOLIO:
        (destino / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(RAIZ / rel, destino / rel)
    shutil.copytree(IMAGENES, destino / "imagenes")
    (destino / "publicaciones").mkdir()
    pubs = cargar_publicaciones()
    for p in pubs:
        shutil.copy2(PUBLICACIONES / f"{p.slug}.md", destino / "publicaciones")
    print(f"Portfolio armado en {destino} con {len(pubs)} publicaciones.")


# ------------------------------------------------------------------ linkedin

HASHTAGS = {
    "geopolitica": "#Geopolítica #RiesgoGeopolítico #CadenaDeSuministro",
    "ciberdefensa": "#Ciberseguridad #Ciberdefensa #GestiónDeRiesgos",
    "finanzas": "#GestiónDeRiesgos #Finanzas #Estrategia",
    "general": "#Inteligencia #Estrategia #TomaDeDecisiones",
}
PREGUNTA_GENERICA = "¿Cómo lo están viendo en su organización?"
LIMITE_LINKEDIN = 3000  # caracteres por publicación


def texto_plano(md: str) -> str:
    md = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", md)  # enlaces: queda el texto
    md = re.sub(r"[*_`]{1,2}([^*_`]+)[*_`]{1,2}", r"\1", md)
    return " ".join(md.split())


def linkedin(args) -> None:
    """Texto listo para pegar en LinkedIn. El enlace va aparte, para el primer comentario."""
    if args.semana:
        desde = date.today() - timedelta(days=7)
        pubs = [p for p in cargar_publicaciones() if p.fecha > desde]
        if not pubs:
            sys.exit("No hay publicaciones en los últimos 7 días.")
        lineas = ["Lo que analicé esta semana:", ""]
        lineas += [f"→ {p.titulo}" + (f": {p.resumen}" if p.resumen else "") for p in reversed(pubs)]
        lineas += ["", "¿Cuál de estos temas le está ocupando más tiempo?", "",
                   "#Inteligencia #Geopolítica #Ciberseguridad #GestiónDeRiesgos"]
        enlace = f"{SITIO_URL}/blog/"
    else:
        ruta = PUBLICACIONES / f"{args.publicacion.removesuffix('.md')}.md"
        if not ruta.exists():
            sys.exit(f"No existe {ruta.relative_to(RAIZ)}")
        datos, cuerpo = separar_encabezado(ruta.read_text(encoding="utf-8"), ruta.name)
        if datos.get("borrador", "no").lower() in ("si", "sí"):
            print("Aviso: la publicación todavía es borrador. Publicala antes de subir el post.\n",
                  file=sys.stderr)
        bloques = [b.strip() for b in re.split(r"\n\s*\n", cuerpo) if b.strip()]
        primero = next((texto_plano(b) for b in bloques if not b.startswith(("#", "-"))), "")
        listas = [b for b in bloques if b.startswith("- ")]
        puntos = [texto_plano(l[2:]) for l in listas[-1].splitlines() if l.startswith("- ")][:3] if listas else []
        lineas = [datos.get("titulo", ""), ""]
        if datos.get("resumen"):
            lineas += [datos["resumen"], ""]
        lineas += [primero, ""]
        if puntos:
            lineas += [f"→ {p}" for p in puntos] + [""]
        lineas += [datos.get("pregunta") or PREGUNTA_GENERICA, "",
                   HASHTAGS.get(datos.get("area", "general"), HASHTAGS["general"])]
        enlace = f"{SITIO_URL}/blog/{ruta.stem}/"
    texto = "\n".join(lineas)
    print(texto)
    print(f"\n----- Primer comentario -----\nAnálisis completo: {enlace}")
    if len(texto) > LIMITE_LINKEDIN:
        print(f"\nAviso: tiene {len(texto)} caracteres y LinkedIn admite {LIMITE_LINKEDIN}.", file=sys.stderr)


def main() -> None:
    parser = argparse.ArgumentParser(description="Sitio y blog de Velazquez Global Strategy")
    sub = parser.add_subparsers(dest="comando", required=True)
    sub.add_parser("construir", help="arma el sitio en _site/").set_defaults(func=construir)
    p_nueva = sub.add_parser("nueva", help="crea una publicación con la fecha de hoy")
    p_nueva.add_argument("titulo")
    p_nueva.add_argument("--area", choices=AREAS, default="general")
    p_nueva.add_argument("--formato", choices=FORMATOS, default="senal",
                         help="senal (diaria), radar (viernes) o analisis (largo)")
    p_nueva.set_defaults(func=nueva)
    p_res = sub.add_parser("resumen", help="texto del boletín con lo publicado en los últimos días")
    p_res.add_argument("--dias", type=int, default=15)
    p_res.set_defaults(func=resumen)
    sub.add_parser("portfolio", help="arma _portfolio/ para el repo público de portfolio").set_defaults(func=portfolio)
    p_li = sub.add_parser("linkedin", help="texto para un post de LinkedIn")
    p_li.add_argument("publicacion", nargs="?", help="archivo de publicaciones/ (con o sin .md)")
    p_li.add_argument("--semana", action="store_true", help="resumen de los últimos 7 días")
    p_li.set_defaults(func=linkedin)
    args = parser.parse_args()
    if args.comando == "linkedin" and not (args.semana or args.publicacion):
        parser.error("linkedin necesita una publicación o --semana")
    args.func(args)


if __name__ == "__main__":
    main()
