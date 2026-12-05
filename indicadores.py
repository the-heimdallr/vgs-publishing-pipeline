"""Panel de indicadores: baja datos públicos y dibuja los gráficos como SVG.

Uso (desde la raíz del proyecto):
    python3 indicadores.py            # baja los datos y los guarda en datos/indicadores.json

blog.py llama a `html_indicadores()` para armar la página /indicadores/. Si una fuente
falla, se conserva el último dato bueno de esa fuente. Sin claves: todas las APIs son públicas.

Fuentes:
    - ArgentinaDatos: histórico del dólar (oficial, blue y contado con liquidación).
    - DolarAPI: cotizaciones del día (el navegador las refresca en vivo).
    - BCRA, API de estadísticas v4.0: reservas internacionales.
    - CISA KEV: vulnerabilidades explotadas activamente (lista oficial de EE. UU.).
"""
import json
import sys
import urllib.request
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
ARCHIVO = RAIZ / "datos" / "indicadores.json"

ARG = "https://api.argentinadatos.com/v1/cotizaciones/dolares"
BCRA = "https://api.bcra.gob.ar/estadisticas/v4.0/monetarias"
RIESGO = "https://api.argentinadatos.com/v1/finanzas/indices/riesgo-pais"
KEV = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"

TOTAL_FUENTES = 9
DIAS_DOLAR = 180
DIAS_RESERVAS = 365
SEMANAS_KEV = 26

# Paleta del sitio
INK, PANEL, LINE, MUTED, SIGNAL = "#080b0f", "#0d1218", "#202a33", "#87939e", "#b8e986"
AZUL, AMBAR = "#7cc4fa", "#f2b84b"


# ------------------------------------------------------------------ descarga

def _json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "vgs-indicadores/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def _dolar(casa: str, desde: date) -> dict[str, float]:
    filas = _json(f"{ARG}/{casa}")
    return {f["fecha"]: f["venta"] for f in filas if f["fecha"] >= desde.isoformat() and f.get("venta")}


def _bcra(variable: int, desde: date) -> dict[str, float]:
    """Serie de una variable del BCRA (1 reservas, 12 plazo fijo 30 d, 27 inflación mensual, 29 expectativa REM)."""
    detalle = _json(f"{BCRA}/{variable}?desde={desde.isoformat()}&limit=1000")["results"][0]["detalle"]
    return {d["fecha"]: d["valor"] for d in detalle}


def _riesgo(desde: date) -> dict[str, float]:
    return {f["fecha"]: f["valor"] for f in _json(RIESGO) if f["fecha"] >= desde.isoformat()}


def _kev() -> dict:
    datos = _json(KEV)
    fechas = [v["dateAdded"] for v in datos["vulnerabilities"]]
    vendors = [(v["dateAdded"], v["vendorProject"]) for v in datos["vulnerabilities"]]
    return {"total": len(fechas), "fechas": fechas, "vendors": vendors}


# ------------------------------------------------------------------ proyecciones
# Regla fijada de antemano: la línea de un modelo estadístico solo se publica si, medida en el
# pasado (backtest), reduce el error al menos MEJORA_MINIMA frente a repetir el último dato.
# Si no la reduce, solo se muestra el rango de variación observado en el historial.
MEJORA_MINIMA = 0.10
PERCENTIL_BAJO, PERCENTIL_ALTO = 10, 90

CONFIG_PROY = {
    # clave: (dato, horizonte, orígenes del backtest, paso entre orígenes, mínimo para entrenar, días hábiles?)
    "reservas": ("reservas", 20, 8, 10, 60, True),
    "inflacion": ("inflacion", 3, 6, 1, 12, False),
}


def _futuras(ultima: str, n: int, habiles: bool) -> list[str]:
    d, out = date.fromisoformat(ultima), []
    while len(out) < n:
        if habiles:
            d += timedelta(days=1)
            if d.weekday() < 5:
                out.append(d.isoformat())
        else:  # fin del mes siguiente
            d = (d.replace(day=1) + timedelta(days=32)).replace(day=1)
            out.append(((d.replace(day=1) + timedelta(days=32)).replace(day=1) - timedelta(days=1)).isoformat())
    return out


def _percentil(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    pos = (len(xs) - 1) * q / 100
    i = int(pos)
    return xs[i] if i + 1 >= len(xs) else xs[i] + (xs[i + 1] - xs[i]) * (pos - i)


def _modelo_ets():
    from statsmodels.tsa.exponential_smoothing.ets import ETSModel  # solo hace falta al bajar datos
    return ETSModel


def _backtest(y: list[float], h: int, origenes: int, paso: int, minimo: int):
    """Error absoluto medio del modelo y de la referencia (repetir el último dato) en el pasado."""
    import warnings
    import numpy as np
    ETS = _modelo_ets()
    y = np.asarray(y, float)
    em, en = [], []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for k in range(origenes):
            corte = len(y) - h - k * paso
            if corte < minimo:
                break
            tr, te = y[:corte], y[corte:corte + h]
            m = ETS(tr, error="add", trend="add", damped_trend=True).fit(disp=False)
            em.append(float(np.mean(np.abs(m.forecast(h) - te))))
            en.append(float(np.mean(np.abs(tr[-1] - te))))
    return float(np.mean(em)), float(np.mean(en)), len(em)


def _modelo_futuro(y: list[float], h: int):
    import warnings
    import numpy as np
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        m = _modelo_ets()(np.asarray(y, float), error="add", trend="add", damped_trend=True).fit(disp=False)
        f = m.get_prediction(start=len(y), end=len(y) + h - 1).summary_frame(alpha=0.2)
    return {"media": [float(v) for v in f["mean"]], "bajo": [float(v) for v in f["pi_lower"]],
            "alto": [float(v) for v in f["pi_upper"]]}


def calcular_proyecciones(datos: dict) -> dict:
    """Rango esperable (percentiles del historial) y, solo si pasa el backtest, la línea del modelo."""
    salida = {}
    for clave, (fuente, h, orig, paso, minimo, habiles) in CONFIG_PROY.items():
        pares = sorted(datos[fuente].items())
        fechas, y = [f for f, _ in pares], [v for _, v in pares]
        if len(y) < minimo + h:
            continue
        cambios = [[y[t + j] - y[t] for t in range(len(y) - j)] for j in range(1, h + 1)]
        p = {"h": h, "ultimo": y[-1], "fecha": fechas[-1], "futuras": _futuras(fechas[-1], h, habiles),
             "muestras": len(y) - h,
             "p10": [y[-1] + _percentil(c, PERCENTIL_BAJO) for c in cambios],
             "p50": [y[-1] + _percentil(c, 50) for c in cambios],
             "p90": [y[-1] + _percentil(c, PERCENTIL_ALTO) for c in cambios],
             "modelo": None, "evaluado": False, "publica": False}
        try:
            mae_m, mae_r, n = _backtest(y, h, orig, paso, minimo)
            p.update(mae_modelo=mae_m, mae_ref=mae_r, origenes=n, evaluado=True,
                     mejora=(1 - mae_m / mae_r) if mae_r else 0.0)
            if p["mejora"] >= MEJORA_MINIMA:
                p["publica"], p["modelo"] = True, _modelo_futuro(y, h)
        except ImportError:
            pass  # sin statsmodels (ej. la PC de Javier): no se evalúa el modelo, solo queda el rango
        salida[clave] = p
    return salida


def actualizar() -> int:
    """Baja todas las fuentes. Devuelve la cantidad de fuentes que fallaron."""
    previo = json.loads(ARCHIVO.read_text(encoding="utf-8")) if ARCHIVO.exists() else {}
    hoy = date.today()
    nuevo, fallas = dict(previo), 0
    fuentes = {
        "oficial": lambda: _dolar("oficial", hoy - timedelta(days=DIAS_DOLAR)),
        "blue": lambda: _dolar("blue", hoy - timedelta(days=DIAS_DOLAR)),
        "ccl": lambda: _dolar("contadoconliqui", hoy - timedelta(days=DIAS_DOLAR)),
        "reservas": lambda: _bcra(1, hoy - timedelta(days=DIAS_RESERVAS)),
        "tasa_pf": lambda: _bcra(12, hoy - timedelta(days=DIAS_RESERVAS)),
        "inflacion": lambda: _bcra(27, hoy - timedelta(days=760)),
        "expectativa": lambda: _bcra(29, hoy - timedelta(days=760)),
        "riesgo": lambda: _riesgo(hoy - timedelta(days=DIAS_RESERVAS)),
        "kev": _kev,
    }
    for nombre, f in fuentes.items():
        try:
            nuevo[nombre] = f()
            print(f"  ok     {nombre}")
        except Exception as exc:  # una fuente caída no tumba las demás
            fallas += 1
            print(f"  FALLÓ  {nombre}: {exc} (se conserva el dato anterior)")
    try:
        nuevo["proyecciones"] = calcular_proyecciones(nuevo)
    except Exception as exc:  # las proyecciones nunca tumban la descarga
        print(f"  FALLÓ  proyecciones: {exc} (se conservan las anteriores)")
    nuevo["generado"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    ARCHIVO.parent.mkdir(exist_ok=True)
    ARCHIVO.write_text(json.dumps(nuevo, ensure_ascii=False), encoding="utf-8")
    return fallas


# ------------------------------------------------------------------ formato

def num(x: float, dec: int = 0) -> str:
    """Número con formato argentino: 1.234,5."""
    s = f"{x:,.{dec}f}"
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


def pct(x: float) -> str:
    return f"{num(x, 1)} %"


MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sept", "oct", "nov", "dic"]


def etiqueta_fecha(iso: str, con_anio: bool = False) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {MESES[d.month - 1]}" + (f" {d.year}" if con_anio else "")


# ------------------------------------------------------------------ gráficos SVG

W, H = 520, 320
ML, MR, MT, MB = 52, 14, 14, 30


def _marco(titulo: str, desc: str, cuerpo: str) -> str:
    return (f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{titulo}" class="h-auto w-full" '
            f'xmlns="http://www.w3.org/2000/svg"><title>{titulo}</title><desc>{desc}</desc>{cuerpo}</svg>')


def _ejes(vmin: float, vmax: float, fmt, fechas: list[str], desde_cero: bool = False) -> tuple[str, callable]:
    """Grilla horizontal con 4 divisiones y rótulos de fechas. Devuelve (svg, función y)."""
    if vmax == vmin:
        vmax, vmin = vmax + 1, vmin - 1
    pad = (vmax - vmin) * 0.08
    lo, hi = (0, vmax) if desde_cero else (vmin - pad, vmax + pad)

    def y(v: float) -> float:
        return MT + (hi - v) / (hi - lo) * (H - MT - MB)

    partes = []
    for i in range(5):
        v = lo + (hi - lo) * i / 4
        yy = y(v)
        partes.append(f'<line x1="{ML}" x2="{W - MR}" y1="{yy:.1f}" y2="{yy:.1f}" stroke="{LINE}" stroke-width="1"/>'
                      f'<text x="{ML - 8}" y="{yy + 4:.1f}" text-anchor="end" fill="{MUTED}" '
                      f'font-family="IBM Plex Mono, monospace" font-size="11">{fmt(v)}</text>')
    n = len(fechas)
    largo = n > 1 and (date.fromisoformat(fechas[-1]) - date.fromisoformat(fechas[0])).days > 250
    for i in sorted({0, n // 2, n - 1}):
        x = ML + (W - ML - MR) * (i / max(n - 1, 1))
        ancla = "start" if i == 0 else ("end" if i == n - 1 else "middle")
        partes.append(f'<text x="{x:.1f}" y="{H - 10}" text-anchor="{ancla}" fill="{MUTED}" '
                      f'font-family="IBM Plex Mono, monospace" font-size="11">{etiqueta_fecha(fechas[i], largo)}</text>')
    return "".join(partes), y


def grafico_lineas(titulo: str, series: list[tuple[str, str, list[tuple[str, float]]]], fmt, area: bool = False) -> str:
    """series: [(nombre, color, [(fecha_iso, valor), ...])]. Todas comparten las fechas de la primera."""
    fechas = [f for f, _ in series[0][2]]
    todos = [v for _, _, pts in series for _, v in pts]
    ejes, y = _ejes(min(todos), max(todos), fmt, fechas)
    n = len(fechas)
    x = lambda i: ML + (W - ML - MR) * (i / max(n - 1, 1))
    cuerpo = [ejes]
    for nombre, color, pts in series:
        idx = {f: i for i, f in enumerate(fechas)}
        trazo = " ".join(f"{x(idx[f]):.1f},{y(v):.1f}" for f, v in pts if f in idx)
        if area:
            base = H - MB
            primero, ultimo = trazo.split(" ")[0], trazo.split(" ")[-1]
            cuerpo.append(f'<polygon points="{primero.split(",")[0]},{base} {trazo} {ultimo.split(",")[0]},{base}" '
                          f'fill="{color}" fill-opacity="0.10"/>')
        cuerpo.append(f'<polyline points="{trazo}" fill="none" stroke="{color}" stroke-width="2" '
                      f'stroke-linejoin="round" stroke-linecap="round"/>')
        f, v = pts[-1]
        cx, cy = x(idx[f]), y(v)
        cuerpo.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="4" fill="{color}"/>')
    desc = "; ".join(f"{n_}: último valor {fmt(p[-1][1])}" for n_, _, p in series)
    return _marco(titulo, desc, "".join(cuerpo))


def grafico_barras(titulo: str, etiquetas: list[str], valores: list[float], color: str, decimales: int = 0) -> str:
    vmax = -(-(max(valores) or 1) // 4) * 4  # tope redondeado a múltiplo de 4
    ejes, y = _ejes(0, vmax, lambda v: num(max(v, 0), decimales), etiquetas, desde_cero=True)
    n = len(valores)
    ancho = (W - ML - MR) / n
    barras = []
    for i, v in enumerate(valores):
        yy = y(v)
        barras.append(f'<rect x="{ML + i * ancho + ancho * 0.18:.1f}" y="{yy:.1f}" width="{ancho * 0.64:.1f}" '
                      f'height="{max(H - MB - yy, 0):.1f}" fill="{color}"><title>{etiquetas[i]}: {num(v, decimales)}</title></rect>')
    return _marco(titulo, f"Último valor: {num(valores[-1], decimales)}", ejes + "".join(barras))


# ------------------------------------------------------------------ página

def grafico_proyeccion(titulo: str, hist: list[tuple[str, float]], p: dict, fmt, color: str) -> str:
    """Historia reciente + rango esperable (franja) + referencia + línea del modelo si pasó el backtest."""
    fechas = [f for f, _ in hist] + p["futuras"]
    n, nh = len(fechas), len(hist)
    valores = [v for _, v in hist] + p["p10"] + p["p90"]
    if p["modelo"]:
        valores += p["modelo"]["bajo"] + p["modelo"]["alto"]
    ejes, y = _ejes(min(valores), max(valores), fmt, fechas)
    x = lambda i: ML + (W - ML - MR) * (i / max(n - 1, 1))
    xs = [x(nh - 1 + j) for j in range(1, len(p["futuras"]) + 1)]
    x0, y0 = x(nh - 1), y(p["ultimo"])
    franja = (f"{x0:.1f},{y0:.1f} " + " ".join(f"{a:.1f},{y(v):.1f}" for a, v in zip(xs, p["p90"])) + " "
              + " ".join(f"{a:.1f},{y(v):.1f}" for a, v in zip(reversed(xs), reversed(p["p10"]))))
    cuerpo = [ejes,
              f'<line x1="{x0:.1f}" x2="{x0:.1f}" y1="{MT}" y2="{H - MB}" stroke="{MUTED}" stroke-dasharray="3 4" stroke-width="1"/>',
              f'<polygon points="{franja}" fill="{AMBAR}" fill-opacity="0.18"/>',
              f'<polyline points="' + " ".join(f"{x(i):.1f},{y(v):.1f}" for i, (_, v) in enumerate(hist))
              + f'" fill="none" stroke="{color}" stroke-width="2" stroke-linejoin="round"/>',
              f'<polyline points="{x0:.1f},{y0:.1f} {xs[-1]:.1f},{y0:.1f}" fill="none" stroke="{MUTED}" stroke-width="1.5" stroke-dasharray="5 4"/>']
    if p["modelo"]:
        m = p["modelo"]
        cuerpo.append(f'<polyline points="{x0:.1f},{y0:.1f} ' + " ".join(f"{a:.1f},{y(v):.1f}" for a, v in zip(xs, m["media"]))
                      + f'" fill="none" stroke="{SIGNAL}" stroke-width="2" stroke-dasharray="2 3"/>')
    cuerpo.append(f'<circle cx="{x0:.1f}" cy="{y0:.1f}" r="4" fill="{color}"/>')
    desc = (f"{titulo}. Último dato {fmt(p['ultimo'])}. Rango esperable según el historial al final del horizonte: "
            f"de {fmt(p['p10'][-1])} a {fmt(p['p90'][-1])}.")
    return _marco(titulo, desc, "".join(cuerpo))


def _brecha(base: dict[str, float], otro: dict[str, float]) -> list[tuple[str, float]]:
    return [(f, (otro[f] / base[f] - 1) * 100) for f in sorted(base) if f in otro]


JS_TABLERO = r"""<script>
(function () {
  "use strict";
  var VERDE = "#b8e986", ROJO = "#f2837a", GRIS = "#87939e", LINEA = "#202a33";
  function num(n, d) { return n.toLocaleString("es-AR", { maximumFractionDigits: d }); }
  function color(v) { return v > 0 ? VERDE : (v < 0 ? ROJO : GRIS); }
  function el(id) { return document.getElementById(id); }

  var dolaresAR = {}, tasasExt = { USD: 1 };

  /* ---------- dólar (cada 60 s) ---------- */
  function cargarDolar() {
    fetch("https://dolarapi.com/v1/dolares").then(function (r) { return r.json(); }).then(function (filas) {
      var por = {};
      filas.forEach(function (f) { por[f.casa] = f; });
      dolaresAR = por;
      calcular();
      var base = por.oficial && por.oficial.venta;
      document.querySelectorAll("[data-casa]").forEach(function (c) {
        var f = por[c.getAttribute("data-casa")];
        if (!f) return;
        c.querySelector("[data-venta]").textContent = "$" + num(f.venta, 0);
        var b = c.querySelector("[data-brecha]");
        b.textContent = (f.casa === "oficial" || !base) ? "referencia" : num((f.venta / base - 1) * 100, 1) + " % vs oficial";
      });
      el("estado-vivo").textContent = "Dólar consultado a las " + new Date().toLocaleTimeString("es-AR") + ". Fuente: DolarAPI.";
    }).catch(function () { el("estado-vivo").textContent = "No se pudo consultar DolarAPI en este momento."; });
  }

  function cargarRiesgo() {
    fetch("https://api.argentinadatos.com/v1/finanzas/indices/riesgo-pais/ultimo").then(function (r) { return r.json(); }).then(function (d) {
      var c = document.querySelector("[data-riesgo]");
      if (!c || typeof d.valor !== "number") return;
      c.querySelector("[data-valor]").textContent = num(d.valor, 0);
      var f = new Date(d.fecha + "T12:00:00");
      c.querySelector("[data-fecha]").textContent = "al " + f.toLocaleDateString("es-AR", { day: "numeric", month: "short" });
    }).catch(function () {});
  }

  /* ---------- otras monedas (Frankfurter, cierre diario) ---------- */
  function cargarMonedas() {
    var cods = ["BRL", "MXN", "EUR", "GBP", "JPY", "CNY"];
    var d = new Date(Date.now() - 12 * 86400000).toISOString().slice(0, 10);
    fetch("https://api.frankfurter.dev/v1/" + d + "..?base=USD&symbols=" + cods.join(",")).then(function (r) { return r.json(); }).then(function (j) {
      var fechas = Object.keys(j.rates).sort();
      if (fechas.length < 2) return;
      var a = j.rates[fechas[fechas.length - 1]], b = j.rates[fechas[fechas.length - 2]];
      cods.forEach(function (c) { if (typeof a[c] === "number") tasasExt[c] = a[c]; });
      calcular();
      cods.forEach(function (c) {
        var t = document.querySelector('[data-moneda="' + c + '"]');
        if (!t || typeof a[c] !== "number") return;
        t.querySelector("[data-m-valor]").textContent = num(a[c], a[c] >= 100 ? 1 : 3);
        var v = (a[c] / b[c] - 1) * 100, e = t.querySelector("[data-m-var]");
        e.textContent = (v > 0 ? "+" : "") + num(v, 2) + " % en el día";
        e.style.color = color(-v);   /* más unidades por dólar = moneda más débil */
      });
      var est = el("estado-monedas");
      if (est) est.textContent += " Último cierre: " + fechas[fechas.length - 1] + ". Verde: la moneda se fortaleció frente al dólar.";
    }).catch(function () {});
  }

  /* ---------- calculadora de monedas ---------- */
  function tasaDe(c) {                       /* unidades de la moneda por 1 dólar */
    if (c === "ARS") {
      var f = dolaresAR[el("calc-tipo").value];
      return f && f.venta ? f.venta : null;
    }
    return tasasExt[c] || null;
  }
  function leer(t) {
    t = String(t).replace(/\s/g, "");
    if (t.indexOf(",") >= 0) t = t.replace(/\./g, "").replace(",", ".");
    else if (/^\d{1,3}(\.\d{3})+$/.test(t)) t = t.replace(/\./g, "");
    var n = parseFloat(t);
    return isFinite(n) && n >= 0 ? n : null;
  }
  function calcular() {
    if (!el("calc-monto")) return;
    var de = el("calc-de").value, a = el("calc-a").value;
    el("calc-tipo-caja").style.display = (de === "ARS" || a === "ARS") ? "" : "none";
    var m = leer(el("calc-monto").value), td = tasaDe(de), ta = tasaDe(a), r = el("calc-resultado"), n = el("calc-nota");
    if (m === null || !td || !ta) { r.textContent = "—"; n.textContent = m === null ? "Ingresá un monto." : "Esperando cotizaciones…"; return; }
    var x = m / td * ta;
    r.textContent = num(x, x >= 100 ? 2 : 4) + " " + a;
    var u = ta / td;
    n.textContent = (u < 0.01 ? "1 " + a + " = " + num(1 / u, 2) + " " + de : "1 " + de + " = " + num(u, u >= 100 ? 2 : 4) + " " + a) + (de === "ARS" || a === "ARS" ? " · dólar " + el("calc-tipo").selectedOptions[0].text.toLowerCase() + ", precio de venta" : "");
  }
  function iniciarCalculadora() {
    if (!el("calc-monto")) return;
    ["calc-monto", "calc-de", "calc-a", "calc-tipo"].forEach(function (id) {
      el(id).addEventListener("input", calcular);
      el(id).addEventListener("change", calcular);
    });
    el("calc-cambiar").addEventListener("click", function () {
      var d = el("calc-de").value; el("calc-de").value = el("calc-a").value; el("calc-a").value = d; calcular();
    });
    calcular();
  }

  /* ---------- mercado argentino (cada 60 s) ---------- */
  var GRUPOS = {
    acciones: { url: "https://data912.com/live/arg_stocks", simbolos: ["GGAL", "YPFD", "PAMP", "BMA", "LOMA", "TECO2"] },
    cedears: { url: "https://data912.com/live/arg_cedears", simbolos: ["SPY", "QQQ", "AAPL", "NVDA", "MSFT", "MELI"] }
  };
  function fila(nombre, precio, variacion) {
    var li = document.createElement("li");
    li.className = "flex items-baseline justify-between gap-2 border-t border-line py-1.5 first:border-t-0";
    var a = document.createElement("span"); a.textContent = nombre;
    var d = document.createElement("span"); d.className = "font-mono";
    var p = document.createElement("span"); p.className = "text-slate-100"; p.textContent = precio;
    var v = document.createElement("span"); v.className = "ml-2 inline-block w-14 text-right";
    v.style.color = color(variacion);
    v.textContent = (variacion > 0 ? "+" : "") + num(variacion, 1) + " %";
    d.appendChild(p); d.appendChild(v); li.appendChild(a); li.appendChild(d);
    return li;
  }
  function mercadoAbierto() {
    var ar = new Date(Date.now() - 3 * 3600 * 1000);
    var dia = ar.getUTCDay(), h = ar.getUTCHours() + ar.getUTCMinutes() / 60;
    return dia >= 1 && dia <= 5 && h >= 11 && h < 17;
  }
  function cargarMercados() {
    el("estado-mercado").textContent = mercadoAbierto()
      ? "Abierto. Actualizado " + new Date().toLocaleTimeString("es-AR") + "."
      : "Cerrado (opera de lunes a viernes, de 11 a 17 h): último cierre.";
    Object.keys(GRUPOS).forEach(function (clave) {
      var g = GRUPOS[clave];
      fetch(g.url).then(function (r) { return r.json(); }).then(function (filas) {
        var por = {}, salida = [];
        filas.forEach(function (f) { por[f.symbol] = f; });
        g.simbolos.forEach(function (s) {
          var f = por[s];
          if (f && typeof f.c === "number") salida.push(fila(s, "$" + num(f.c, 0), f.pct_change || 0));
        });
        var ul = document.querySelector('[data-lista="' + clave + '"]');
        if (salida.length && ul) ul.replaceChildren.apply(ul, salida);
      }).catch(function () {});
    });
  }

  /* ---------- cripto en vivo (Binance, WebSocket) ---------- */
  var N = 300, W = 720, H = 380, ML = 86, MR = 12, MT = 10, MB = 22;
  var par = "BTCUSDT", serie = [], ultimo = null, ws = null, espera = 1000, timerReco = null, previo = null, ultimoDibujo = 0;

  function dec(p) { return p >= 1000 ? 2 : (p >= 1 ? 3 : 5); }

  function dibujar() {
    if (serie.length < 2) return;
    var min = Math.min.apply(null, serie), max = Math.max.apply(null, serie);
    var pad = (max - min) * 0.15 || max * 0.0005, lo = min - pad, hi = max + pad;
    var y = function (v) { return MT + (hi - v) / (hi - lo) * (H - MT - MB); };
    var off = N - serie.length;
    var x = function (i) { return ML + (W - ML - MR) * ((i + off) / (N - 1)); };
    var s = "";
    for (var k = 0; k < 5; k++) {
      var v = lo + (hi - lo) * k / 4, yy = y(v).toFixed(1);
      s += '<line x1="' + ML + '" x2="' + (W - MR) + '" y1="' + yy + '" y2="' + yy + '" stroke="' + LINEA + '"/>' +
           '<text x="' + (ML - 8) + '" y="' + (+yy + 4) + '" text-anchor="end" fill="' + GRIS + '" font-family="IBM Plex Mono, monospace" font-size="11">' + num(v, dec(v)) + '</text>';
    }
    var pts = serie.map(function (q, i) { return x(i).toFixed(1) + "," + y(q).toFixed(1); }).join(" ");
    var arriba = serie[serie.length - 1] >= serie[0], c = arriba ? VERDE : ROJO;
    s += '<polygon points="' + x(0).toFixed(1) + "," + (H - MB) + " " + pts + " " + x(serie.length - 1).toFixed(1) + "," + (H - MB) + '" fill="' + c + '" fill-opacity="0.09"/>' +
         '<polyline points="' + pts + '" fill="none" stroke="' + c + '" stroke-width="1.8" stroke-linejoin="round"/>' +
         '<circle cx="' + x(serie.length - 1).toFixed(1) + '" cy="' + y(serie[serie.length - 1]).toFixed(1) + '" r="4" fill="' + c + '"/>' +
         '<text x="' + ML + '" y="' + (H - 6) + '" fill="' + GRIS + '" font-family="IBM Plex Mono, monospace" font-size="11">hace 5 min</text>' +
         '<text x="' + (W - MR) + '" y="' + (H - 6) + '" text-anchor="end" fill="' + GRIS + '" font-family="IBM Plex Mono, monospace" font-size="11">ahora</text>';
    el("grafico-vivo").innerHTML = '<svg viewBox="0 0 ' + W + " " + H + '" class="h-auto w-full" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">' + s + "</svg>";
  }

  function precio(p) {
    var e = el("precio-vivo");
    e.textContent = "$" + num(p, dec(p));
    if (previo !== null && p !== previo) e.style.color = p > previo ? VERDE : ROJO;
    previo = p;
  }

  function estado(vivo, texto) {
    el("punto-vivo").style.background = vivo ? VERDE : GRIS;
    el("texto-vivo").textContent = texto;
  }

  function stats24() {
    fetch("https://api.binance.com/api/v3/ticker/24hr?symbol=" + par).then(function (r) { return r.json(); }).then(function (t) {
      var c = parseFloat(t.priceChangePercent), e = el("cambio-vivo");
      e.textContent = (c > 0 ? "+" : "") + num(c, 2) + " % en 24 h";
      e.style.color = color(c);
      el("rango-vivo").textContent = "máx " + num(parseFloat(t.highPrice), dec(+t.highPrice)) + " · mín " + num(parseFloat(t.lowPrice), dec(+t.lowPrice));
    }).catch(function () {});
  }

  function cerrar() {
    clearTimeout(timerReco);
    if (ws) { ws.onclose = null; ws.onmessage = null; try { ws.close(); } catch (e) {} ws = null; }
  }

  function conectar() {
    cerrar();
    try { ws = new WebSocket("wss://stream.binance.com:9443/ws/" + par.toLowerCase() + "@trade"); } catch (e) { estado(false, "Sin conexión"); return; }
    ws.onopen = function () { espera = 1000; estado(true, "En vivo"); };
    ws.onmessage = function (m) {
      var p = parseFloat(JSON.parse(m.data).p);
      if (!isFinite(p)) return;
      ultimo = p;
      var ahora = Date.now();
      if (ahora - ultimoDibujo > 200) {
        ultimoDibujo = ahora;
        if (serie.length) serie[serie.length - 1] = p;
        precio(p); dibujar();
      }
    };
    ws.onclose = function () {
      estado(false, "Reconectando");
      timerReco = setTimeout(conectar, espera);
      espera = Math.min(espera * 2, 10000);
    };
  }

  function iniciar() {
    previo = null; serie = []; ultimo = null;
    document.querySelectorAll(".par").forEach(function (b) {
      var activo = b.getAttribute("data-par") === par;
      b.style.borderColor = activo ? VERDE : LINEA;
      b.style.color = activo ? VERDE : GRIS;
    });
    el("precio-vivo").style.color = "";
    fetch("https://api.binance.com/api/v3/klines?symbol=" + par + "&interval=1s&limit=" + N).then(function (r) { return r.json(); }).then(function (k) {
      serie = k.map(function (f) { return parseFloat(f[4]); });
      ultimo = serie[serie.length - 1];
      precio(ultimo); dibujar();
    }).catch(function () {}).then(conectar);
    stats24();
  }

  setInterval(function () {                    /* un punto nuevo por segundo */
    if (ultimo === null || document.hidden) return;
    serie.push(ultimo);
    if (serie.length > N) serie.shift();
    dibujar();
  }, 1000);
  document.querySelectorAll(".par").forEach(function (b) {
    b.addEventListener("click", function () { par = b.getAttribute("data-par"); iniciar(); });
  });
  document.addEventListener("visibilitychange", function () {
    if (document.hidden) { cerrar(); estado(false, "En pausa"); } else { iniciar(); }
  });
  window.addEventListener("pagehide", cerrar);

  cargarDolar(); cargarMercados(); cargarRiesgo(); cargarMonedas(); iniciarCalculadora(); iniciar();
  setInterval(cargarDolar, 60000);
  setInterval(cargarRiesgo, 300000);
  setInterval(cargarMercados, 60000);
  setInterval(cargarMonedas, 3600000);
  setInterval(stats24, 30000);
})();
</script>"""


BANDERA_AR = ('<svg class="mr-1.5 inline-block align-[-2px]" width="18" height="12" viewBox="0 0 18 12" role="img" '
              'aria-label="Argentina" xmlns="http://www.w3.org/2000/svg"><title>Argentina</title>'
              '<rect width="18" height="12" fill="#74acdf"/><rect y="4" width="18" height="4" fill="#fff"/>'
              '<circle cx="9" cy="6" r="1.3" fill="#f6b40e"/></svg>')


def ficha(codigo: str, nombre: str) -> str:
    """Etiqueta de país para series que no son argentinas."""
    return (f'<span class="mr-1.5 inline-block border border-line px-1 align-[1px] text-[9px] leading-4 '
            f'tracking-wider text-slate-300" title="{nombre}">{codigo}</span>')


MONEDAS = [("BRL", "Brasil", "BR"), ("MXN", "México", "MX"), ("EUR", "Zona euro", "UE"),
           ("GBP", "Reino Unido", "GB"), ("JPY", "Japón", "JP"), ("CNY", "China", "CN")]


OPCIONES_CALC = "".join(f'<option value="{c}">{c} · {n}</option>' for c, n in
                        [("ARS", "Argentina"), ("USD", "EE. UU."), ("BRL", "Brasil"), ("MXN", "México"),
                         ("EUR", "Zona euro"), ("GBP", "Reino Unido"), ("JPY", "Japón"), ("CNY", "China")])


def ficha_moneda(codigo: str, pais: str, iso: str) -> str:
    return (f'<div class="border border-line bg-ink p-3" data-moneda="{codigo}">'
            f'<p class="font-mono text-[10px] uppercase tracking-wider text-muted">{ficha(iso, pais)}{pais} · {codigo}</p>'
            f'<p class="mt-1 font-mono text-lg text-white" data-m-valor>—</p>'
            f'<p class="mt-1 font-mono text-[11px] text-muted" data-m-var>&nbsp;</p></div>')


def html_paginas(datos: dict) -> tuple[str, str]:
    """Cuerpos de las páginas /mercados/ y /indicadores/ (sin cabecera ni pie)."""
    oficial, blue, ccl = datos["oficial"], datos["blue"], datos["ccl"]
    b_blue, b_ccl = _brecha(oficial, blue), _brecha(oficial, ccl)
    comunes = {f for f, _ in b_blue} & {f for f, _ in b_ccl}
    b_blue = [p for p in b_blue if p[0] in comunes]
    b_ccl = [p for p in b_ccl if p[0] in comunes]
    g1 = grafico_lineas("Brecha cambiaria frente al dólar oficial",
                        [("Blue", AMBAR, b_blue), ("Contado con liquidación", AZUL, b_ccl)], pct)

    res = sorted(datos["reservas"].items())
    g2 = grafico_lineas("Reservas internacionales del BCRA",
                        [("Reservas", SIGNAL, res)], lambda v: num(v / 1000, 1), area=True)

    # CISA KEV: altas por semana (lunes de inicio), últimas SEMANAS_KEV
    hoy = date.today()
    lunes_actual = hoy - timedelta(days=hoy.weekday())
    semanas = [lunes_actual - timedelta(weeks=k) for k in range(SEMANAS_KEV - 1, -1, -1)]
    cuenta = Counter()
    for f in datos["kev"]["fechas"]:
        d = date.fromisoformat(f)
        cuenta[d - timedelta(days=d.weekday())] += 1
    valores = [cuenta.get(s, 0) for s in semanas]
    g3 = grafico_barras("Vulnerabilidades explotadas activamente por semana (CISA KEV)",
                        [s.isoformat() for s in semanas], valores, SIGNAL)
    desde = (hoy - timedelta(days=90)).isoformat()
    top = Counter(v for f, v in datos["kev"]["vendors"] if f >= desde).most_common(5)
    top_html = "".join(
        f'<li class="flex justify-between gap-4 border-t border-line py-2 first:border-t-0">'
        f'<span>{v}</span><span class="font-mono text-slate-100">{n}</span></li>' for v, n in top)

    # Tasa real: plazo fijo a 30 días (TNA) contra la inflación esperada a 12 meses (REM, mediana)
    tasa = sorted(datos["tasa_pf"].items())
    esp = sorted(datos["expectativa"].items())
    pts_esp, k = [], 0
    for f, _ in tasa:  # la expectativa es mensual: se repite el último dato conocido
        while k + 1 < len(esp) and esp[k + 1][0] <= f:
            k += 1
        if esp[k][0] <= f:
            pts_esp.append((f, esp[k][1]))
    tasa = [(f, v) for f, v in tasa if f >= pts_esp[0][0]]
    real_ahora = tasa[-1][1] - pts_esp[-1][1]
    g4 = grafico_lineas("Plazo fijo frente a la inflación esperada",
                        [("Plazo fijo a 30 días (TNA)", AZUL, tasa), ("Inflación esperada a 12 meses (REM)", AMBAR, pts_esp)], pct)
    infl = sorted(datos["inflacion"].items())[-18:]
    g5 = grafico_barras("Inflación mensual", [f for f, _ in infl], [v for _, v in infl], AMBAR, decimales=1)
    riesgo = sorted(datos["riesgo"].items())
    g6 = grafico_lineas("Riesgo país", [("Riesgo país", SIGNAL, riesgo)], lambda v: num(v, 0), area=True)
    ult_riesgo = riesgo[-1]
    ult_b, ult_c, ult_o = b_blue[-1][1], b_ccl[-1][1], oficial[max(oficial)]
    ult_res = res[-1]
    gen = datos.get("generado", "")[:16].replace("T", " ")

    def tarjeta(casa: str, nombre: str) -> str:
        return (f'<div class="border border-line bg-panel p-3 sm:p-4" data-casa="{casa}">'
                f'<p class="font-mono text-[10px] uppercase tracking-wider text-muted">{BANDERA_AR}{nombre}</p>'
                f'<p class="mt-1 font-mono text-xl text-white sm:text-2xl"><span data-venta>—</span></p>'
                f'<p class="mt-1 font-mono text-[11px] text-muted" data-brecha>&nbsp;</p></div>')

    tarjeta_riesgo = (f'<div class="border border-line bg-panel p-3 sm:p-4" data-riesgo>'
                      f'<p class="font-mono text-[10px] uppercase tracking-wider text-muted">{BANDERA_AR}Riesgo país</p>'
                      f'<p class="mt-1 font-mono text-xl text-white sm:text-2xl"><span data-valor>{num(ult_riesgo[1])}</span> <span class="text-xs text-muted">pb</span></p>'
                      f'<p class="mt-1 font-mono text-[11px] text-muted" data-fecha>al {etiqueta_fecha(ult_riesgo[0])}</p></div>')

    def bloque(num_: str, titulo: str, texto: str, grafico: str, extra: str = "", pais: str = None) -> str:
        pais = BANDERA_AR if pais is None else pais
        return (f'<section class="border border-line bg-panel p-4 sm:p-5">'
                f'<p class="font-mono text-[10px] uppercase tracking-[0.16em] text-signal">{pais}{num_}</p>'
                f'<h2 class="mt-2 text-lg font-medium text-white">{titulo}</h2>'
                f'<p class="mt-2 text-sm leading-6 text-muted">{texto}</p>'
                f'<div class="mt-4">{grafico}</div>{extra}</section>')

    leyenda = (f'<p class="mt-3 flex flex-wrap gap-x-5 gap-y-1 font-mono text-[11px] text-muted">'
               f'<span><i style="background:{AMBAR}" class="mr-2 inline-block h-2 w-2 rounded-full"></i>Blue ({pct(ult_b)})</span>'
               f'<span><i style="background:{AZUL}" class="mr-2 inline-block h-2 w-2 rounded-full"></i>Contado con liquidación ({pct(ult_c)})</span></p>')

    leyenda2 = (f'<p class="mt-3 flex flex-wrap gap-x-5 gap-y-1 font-mono text-[11px] text-muted">'
                f'<span><i style="background:{AZUL}" class="mr-2 inline-block h-2 w-2 rounded-full"></i>Plazo fijo ({pct(tasa[-1][1])})</span>'
                f'<span><i style="background:{AMBAR}" class="mr-2 inline-block h-2 w-2 rounded-full"></i>Inflación esperada ({pct(pts_esp[-1][1])})</span></p>')

    # ---- Proyecciones: rango esperable y prueba del modelo, con sus precauciones
    proy = datos.get("proyecciones", {})

    def bloque_proy(clave: str, titulo: str, hist, fmt_eje, fmt_txt, fmt_err, color: str, plazo: str) -> str:
        p = proy.get(clave)
        if not p:
            return ""
        graf = grafico_proyeccion(titulo, hist, p, fmt_eje, color)
        if p.get("evaluado"):
            prueba = (f"Prueba del modelo en el pasado ({p['origenes']} pruebas): error medio {fmt_err(p['mae_modelo'])} "
                      f"contra {fmt_err(p['mae_ref'])} de repetir el último dato. ")
            prueba += ("Mejora el " + num(p["mejora"] * 100, 0) + " %: supera el umbral del 10 %, por eso se muestra su línea."
                       if p["publica"] else
                       ("Mejora solo el " + num(max(p["mejora"], 0) * 100, 0) + " %" if p["mejora"] > 0
                        else "No mejora la referencia") + " y el umbral es 10 %: no se publica su línea.")
        else:
            prueba = "El modelo no se evaluó en esta actualización, por eso solo se muestra el rango."
        texto = (f"Hoy: {fmt_txt(p['ultimo'])}. A {plazo}, el historial llevó el dato a un rango de "
                 f"{fmt_txt(p['p10'][-1])} a {fmt_txt(p['p90'][-1])} en 8 de cada 10 casos ({p['muestras']} observaciones). {prueba}")
        leyenda = (f'<p class="mt-3 flex flex-wrap gap-x-5 gap-y-1 font-mono text-[11px] text-muted">'
                   f'<span><i style="background:{color}" class="mr-2 inline-block h-2 w-2 rounded-full"></i>Dato real</span>'
                   f'<span><i style="background:{AMBAR}" class="mr-2 inline-block h-2 w-2 rounded-full opacity-50"></i>Rango según el historial</span>'
                   f'<span><i style="background:{MUTED}" class="mr-2 inline-block h-2 w-2 rounded-full"></i>Último valor sostenido</span>'
                   + (f'<span><i style="background:{SIGNAL}" class="mr-2 inline-block h-2 w-2 rounded-full"></i>Modelo</span>' if p["publica"] else "")
                   + '</p>')
        return bloque("Rango esperable", titulo, texto, graf, leyenda)

    r_hist = res[-90:]
    i_hist = sorted(datos["inflacion"].items())[-24:]
    cartas = (bloque_proy("reservas", "Reservas del BCRA, próximas 4 semanas hábiles", r_hist,
                          lambda v: num(v / 1000, 1), lambda v: f"USD {num(v / 1000, 1)} mil millones",
                          lambda v: f"USD {num(v / 1000, 2)} mil millones", SIGNAL, "20 días hábiles")
              + bloque_proy("inflacion", "Inflación mensual, próximos 3 meses", i_hist,
                            lambda v: num(v, 1) + " %", lambda v: pct(v),
                            lambda v: f"{num(v, 2)} puntos", AMBAR, "3 meses"))
    publicadas = sum(1 for p in proy.values() if p.get("publica"))
    resumen = ("Hoy el modelo supera el umbral en " + str(publicadas) + " de " + str(len(proy)) + " series."
               if publicadas else "Hoy el modelo no supera el umbral en ninguna serie, así que solo se muestra el rango.")
    PROYECCIONES = f"""      <section class="mt-12" id="proyecciones">
        <p class="font-mono text-[10px] uppercase tracking-[0.2em] text-muted">Proyecciones · léase con cuidado</p>
        <div class="mt-3 border border-amber-400/30 bg-amber-400/5 p-4 sm:p-5">
          <h2 class="text-base font-medium text-white">Cómo leer estas proyecciones</h2>
          <ul class="mt-3 list-disc space-y-2 pl-5 text-sm leading-6 text-slate-300">
            <li><strong class="font-medium text-white">No son predicciones ni recomendaciones de inversión.</strong> Es información para analizar, no una indicación de qué comprar, vender o hacer.</li>
            <li>La franja muestra dónde terminó el dato en 8 de cada 10 casos pasados al mismo plazo. Que haya ocurrido antes no garantiza que se repita: un cambio de política, una devaluación o una crisis lo pueden llevar afuera.</li>
            <li>La línea de un modelo estadístico (suavizado exponencial) solo se publica si, probada en el pasado, reduce el error al menos un 10 % frente a repetir el último dato. {resumen}</li>
            <li>Son pocas observaciones (la inflación mensual tiene unos dos años): los rangos son orientativos.</li>
            <li>El dólar, el riesgo país y la cripto no se proyectan: ningún modelo simple supera de forma confiable al valor actual.</li>
          </ul>
        </div>
        <div class="mt-3 grid gap-3 lg:grid-cols-2">{cartas}</div>
      </section>"""

    mercados = f"""      <div class="flex flex-wrap items-end justify-between gap-x-6 gap-y-2">
        <div>
          <p class="font-mono text-[10px] uppercase tracking-[0.2em] text-signal">Mercados</p>
          <h1 class="mt-2 text-2xl font-medium leading-tight text-white sm:text-3xl">Mercados en vivo</h1>
        </div>
        <p class="font-mono text-[10px] text-muted" id="estado-vivo">Cotizaciones de referencia, precio de venta. Fuente: DolarAPI.</p>
      </div>

      <div class="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5" id="cotizaciones" aria-live="polite">
        {tarjeta("oficial", "Dólar oficial")}{tarjeta("blue", "Dólar blue")}{tarjeta("bolsa", "Dólar MEP")}{tarjeta("contadoconliqui", "Contado con liqui")}{tarjeta_riesgo}
      </div>

      <div class="mt-3 grid gap-3 lg:grid-cols-3">
        <section class="border border-line bg-panel p-4 sm:p-5 lg:col-span-2" id="vivo" aria-label="Cripto en vivo">
          <div class="flex flex-wrap items-center justify-between gap-3">
            <div class="flex gap-2" role="tablist" aria-label="Par">
              <button type="button" data-par="BTCUSDT" class="par border px-3 py-1 font-mono text-[11px] tracking-wider">BTC</button>
              <button type="button" data-par="ETHUSDT" class="par border px-3 py-1 font-mono text-[11px] tracking-wider">ETH</button>
              <button type="button" data-par="SOLUSDT" class="par border px-3 py-1 font-mono text-[11px] tracking-wider">SOL</button>
            </div>
            <p class="flex items-center gap-2 font-mono text-[10px] uppercase tracking-wider text-muted"><span class="inline-block h-2 w-2 rounded-full bg-slate-600" id="punto-vivo"></span><span id="texto-vivo">Conectando</span></p>
          </div>
          <div class="mt-3 flex flex-wrap items-baseline gap-x-4 gap-y-1">
            <p class="font-mono text-3xl text-white sm:text-4xl" id="precio-vivo">—</p>
            <p class="font-mono text-sm" id="cambio-vivo">&nbsp;</p>
            <p class="font-mono text-[11px] text-muted" id="rango-vivo">&nbsp;</p>
          </div>
          <div class="mt-2" id="grafico-vivo" role="img" aria-label="Precio en vivo de los últimos cinco minutos, un punto por segundo"></div>
          <p class="mt-1 font-mono text-[10px] text-muted">Un punto por segundo, últimos 5 minutos. Precio en dólares. Fuente: Binance, en tiempo real.</p>
        </section>

        <section class="border border-line bg-panel p-4 sm:p-5" id="mercados" aria-label="Mercado argentino">
          <p class="font-mono text-[10px] uppercase tracking-wider text-signal">{BANDERA_AR}Mercado argentino</p>
          <p class="mt-1 text-[11px] leading-4 text-muted" id="estado-mercado">&nbsp;</p>
          <p class="mt-3 font-mono text-[10px] uppercase tracking-wider text-muted">Acciones</p>
          <ul class="mt-1 text-[13px]" data-lista="acciones"></ul>
          <p class="mt-3 font-mono text-[10px] uppercase tracking-wider text-muted">CEDEARs · Wall Street en pesos</p>
          <ul class="mt-1 text-[13px]" data-lista="cedears"></ul>
        </section>
      </div>
      <section class="mt-3 border border-line bg-panel p-4 sm:p-5" aria-label="Calculadora de monedas" id="calculadora">
        <p class="font-mono text-[10px] uppercase tracking-wider text-signal">Calculadora de monedas</p>
        <div class="mt-3 grid gap-3 sm:grid-cols-[1.2fr_1fr_auto_1fr] sm:items-end">
          <label class="block"><span class="font-mono text-[10px] uppercase tracking-wider text-muted">Monto</span>
            <input id="calc-monto" type="text" inputmode="decimal" value="100000" class="mt-1 w-full border border-line bg-ink px-3 py-2 font-mono text-base text-white" autocomplete="off"></label>
          <label class="block"><span class="font-mono text-[10px] uppercase tracking-wider text-muted">De</span>
            <select id="calc-de" class="mt-1 w-full border border-line bg-ink px-3 py-2 font-mono text-sm text-white">{OPCIONES_CALC.replace('value="ARS"', 'value="ARS" selected')}</select></label>
          <button type="button" id="calc-cambiar" class="border border-line px-3 py-2 font-mono text-sm text-slate-300 transition hover:border-signal/50 hover:text-signal" aria-label="Invertir monedas">⇄</button>
          <label class="block"><span class="font-mono text-[10px] uppercase tracking-wider text-muted">A</span>
            <select id="calc-a" class="mt-1 w-full border border-line bg-ink px-3 py-2 font-mono text-sm text-white">{OPCIONES_CALC.replace('value="USD"', 'value="USD" selected')}</select></label>
        </div>
        <div class="mt-3 flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
          <div><p class="font-mono text-2xl text-white sm:text-3xl" id="calc-resultado" aria-live="polite">—</p>
            <p class="mt-1 font-mono text-[11px] text-muted" id="calc-nota">&nbsp;</p></div>
          <label class="block" id="calc-tipo-caja"><span class="font-mono text-[10px] uppercase tracking-wider text-muted">Dólar argentino</span>
            <select id="calc-tipo" class="mt-1 border border-line bg-ink px-3 py-2 font-mono text-sm text-white">
              <option value="oficial">Oficial</option><option value="blue">Blue</option><option value="bolsa">MEP</option><option value="contadoconliqui">Contado con liqui</option></select></label>
        </div>
        <p class="mt-3 text-[11px] leading-5 text-muted">Cálculo de referencia con precios de venta; no incluye comisiones, impuestos ni diferencias entre casas de cambio. Pesos: DolarAPI, en vivo. Otras monedas: cierre diario del Banco Central Europeo.</p>
      </section>
      <section class="mt-3 border border-line bg-panel p-4 sm:p-5" aria-label="Otros países">
        <p class="font-mono text-[10px] uppercase tracking-wider text-signal">Otros países · monedas frente al dólar</p>
        <div class="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6" id="otras-monedas">
          {''.join(ficha_moneda(c, n, m) for c, n, m in MONEDAS)}
        </div>
        <p class="mt-3 text-[11px] leading-5 text-muted" id="estado-monedas">Unidades de cada moneda por 1 dólar, cierre diario de referencia. Fuente: Frankfurter (datos del Banco Central Europeo).</p>
      </section>
      <p class="mt-2 text-[11px] leading-5 text-muted">Acciones y CEDEARs: data912.com (API comunitaria no oficial). Dólar: DolarAPI. Pueden tener demoras o interrupciones.</p>
      <div class="mt-6 flex flex-wrap items-center justify-between gap-3 border border-line bg-panel p-4">
        <p class="max-w-2xl text-xs leading-5 text-muted">Información con fines informativos y de análisis; no constituye recomendación de inversión ni asesoramiento. Los precios pueden tener demoras. Las series históricas y los rangos esperables están en la otra página, con sus límites explicados.</p>
        <a href="../indicadores/" class="border border-signal/40 px-4 py-2 font-mono text-[10px] uppercase tracking-wider text-signal transition hover:bg-signal hover:text-ink">Indicadores y proyecciones →</a>
      </div>

{JS_TABLERO}
"""

    indicadores = f"""      <div class="flex flex-wrap items-end justify-between gap-x-6 gap-y-2">
        <div>
          <p class="font-mono text-[10px] uppercase tracking-[0.2em] text-signal">Indicadores</p>
          <h1 class="mt-2 text-2xl font-medium leading-tight text-white sm:text-3xl">Indicadores y proyecciones</h1>
        </div>
        <a href="../mercados/" class="border border-line px-3 py-2 font-mono text-[10px] uppercase tracking-wider text-slate-300 transition hover:border-signal/50 hover:text-signal">← Mercados en vivo</a>
      </div>
      <p class="mt-3 max-w-3xl text-sm leading-6 text-muted">Series públicas que se actualizan a diario, y el rango en que suelen moverse los datos según su propio historial. Cada gráfico dice de dónde sale y cuándo se tomó. <a href="#proyecciones" class="text-signal underline-offset-4 hover:underline">Ir a las proyecciones y sus precauciones ↓</a></p>

      <p class="mt-10 font-mono text-[10px] uppercase tracking-[0.2em] text-muted">Series históricas</p>
      <div class="mt-4 grid gap-3 lg:grid-cols-2">
      {bloque("01 · Dólar", "Brecha cambiaria",
              f"Diferencia entre cada dólar paralelo y el oficial, últimos {DIAS_DOLAR} días. Hoy: blue {pct(ult_b)} y CCL {pct(ult_c)} sobre el oficial (venta ${num(ult_o)}).",
              g1, leyenda)}
      {bloque("02 · Tasas", "Plazo fijo frente a la inflación esperada",
              f"Tasa nominal anual de un plazo fijo a 30 días contra la inflación que esperan los analistas a 12 meses (REM del BCRA). Hoy la diferencia es de {num(real_ahora, 1)} puntos: {'el plazo fijo rinde menos que la inflación esperada' if real_ahora < 0 else 'el plazo fijo rinde más que la inflación esperada'}. Es una diferencia simple, no una tasa efectiva.",
              g4, leyenda2)}
      {bloque("03 · Precios", "Inflación mensual",
              "Variación mensual del índice de precios al consumidor, últimos 18 meses. Fuente: BCRA con datos del INDEC.",
              g5)}
      {bloque("04 · Riesgo", "Riesgo país",
              f"Spread de la deuda argentina frente a bonos del Tesoro de EE. UU., en puntos básicos, último año. Último dato ({etiqueta_fecha(ult_riesgo[0])}): {num(ult_riesgo[1])} pb. Fuente: ArgentinaDatos.",
              g6)}
      {bloque("05 · Reservas", "Reservas internacionales del BCRA",
              f"Miles de millones de dólares, último año. Último dato ({etiqueta_fecha(ult_res[0])}): USD {num(ult_res[1])} millones. Fuente: BCRA.",
              g2)}
      {bloque("06 · Ciberdefensa", "Vulnerabilidades explotadas activamente",
              f"Altas semanales en el catálogo KEV de la agencia de ciberseguridad de EE. UU. (CISA), últimas {SEMANAS_KEV} semanas. Cada una es una falla que ya se usa en ataques reales y que conviene parchear primero.",
              g3,
              f'<div class="mt-4 text-sm text-muted"><p class="font-mono text-[10px] uppercase tracking-wider">Fabricantes con más altas en 90 días</p><ul class="mt-2">{top_html}</ul></div>',
              ficha("EE. UU.", "Estados Unidos (CISA)"))}
      </div>

{PROYECCIONES}

      <p class="mt-8 border-t border-line pt-5 text-xs leading-5 text-muted">Información con fines informativos y de análisis; no constituye recomendación de inversión ni asesoramiento. Datos de fuentes públicas; las series históricas se tomaron a las {gen} UTC. Pueden tener demoras o correcciones.</p>
"""
    return mercados, indicadores


if __name__ == "__main__":
    print("Bajando datos públicos...")
    sys.exit(1 if actualizar() == TOTAL_FUENTES else 0)  # solo falla si no se pudo bajar nada
