#!/usr/bin/env python3
"""
ESCÁNER DE SENTIMIENTO · S&P 500 y NASDAQ 100  (versión 1)
==========================================================
Solo usa la biblioteca estándar de Python (no hay que instalar nada).

    python escaner_indices.py            # datos reales (necesita internet)
    python escaner_indices.py --demo     # datos inventados, para probar sin internet
    python escaner_indices.py --json salida.json

ANALOGÍA GENERAL
----------------
Piensa en el escáner como el panel de un coche con 4 instrumentos:
  1. CALENDARIO  = el parte de "sorpresas": ¿el dato salió mejor o peor de lo esperado?
  2. MACRO       = el "tablero de la carretera": tipos de interés, miedo (VIX), paro...
  3. NOTICIAS    = el "ruido del vecindario": ¿de qué habla la gente hoy?
  4. TÉCNICO     = la "corriente del río": ¿el precio ya va a favor o en contra?
Cada instrumento da un número de -1 (muy bajista) a +1 (muy alcista).
Luego se mezclan con pesos (una receta) y sale un semáforo final.

AVISO: los pesos son una receta SIN calibrar (heurística basada en la investigación).
No es asesoramiento financiero: es una herramienta de apoyo a la decisión.
"""
import argparse
import csv
import io
import json
import math
import random
import re
import statistics
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote

UA = {"User-Agent": "Mozilla/5.0 (escaner-educativo)"}
UMBRAL = 0.20  # por encima de +0.20 = ALCISTA, por debajo de -0.20 = BAJISTA

# La "receta": cuánto pesa cada instrumento en cada índice.
# Nasdaq tiene más peso en MACRO porque es muy sensible a los tipos de interés
# (analogía: un árbol cuyos frutos llegan dentro de 10 años; si sube el precio del
#  dinero hoy, esos frutos futuros valen menos ahora. Las tecnológicas son ese árbol).
PESOS = {
    "SPX": {"calendario": 0.30, "macro": 0.25, "noticias": 0.15, "tecnico": 0.30},
    "NDX": {"calendario": 0.25, "macro": 0.30, "noticias": 0.15, "tecnico": 0.30},
}
SIMBOLOS = {"SPX": "^GSPC", "NDX": "^NDX"}
NOMBRES = {"SPX": "S&P 500", "NDX": "Nasdaq 100"}


# ───────────────────────── utilidades ─────────────────────────
def http_get(url, timeout=15):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="replace")


def decaimiento(edad_horas, vida_media_horas):
    """ANALOGÍA: una noticia es como el café: caliente al principio, tibio después.
    Cada 'vida media' pierde la mitad de su fuerza."""
    return 0.5 ** (max(edad_horas, 0) / vida_media_horas)


def num(s):
    """Convierte '215K', '3.2%', '-0.5' en un número (las unidades se cancelan)."""
    if s is None:
        return None
    m = re.search(r"-?\d+(?:\.\d+)?", str(s).replace(",", ""))
    return float(m.group()) if m else None


def etiqueta(score):
    if score >= UMBRAL:
        return "ALCISTA"
    if score <= -UMBRAL:
        return "BAJISTA"
    return "NEUTRAL"


def barra(x, ancho=20):
    n = int(round((x + 1) / 2 * ancho))
    return "[" + "█" * n + "░" * (ancho - n) + "]"


# ───────────────────── 1. CALENDARIO (sorpresas) ─────────────────────
# ANALOGÍA: un examen. Lo que importa no es la nota, sino la nota COMPARADA con lo que
# todos esperaban. Sacar 7 es una alegría si esperaban 5 y una decepción si esperaban 9.
#
# (patrón, nombre, tipo, dirección para la bolsa, peso)
#   dirección +1: si el dato sale ALTO, la bolsa suele subir (crecimiento).
#   dirección -1: si sale ALTO, suele ser malo (inflación → la Fed sube tipos).
# OJO: esto depende del régimen de mercado; cámbialo si el mercado cambia de humor.
INDICADORES = [
    (r"cpi", "IPC", "rezagado", -1.0, 1.0),
    (r"ppi", "IPP", "anticipado", -1.0, 0.7),
    (r"pce", "PCE", "rezagado", -1.0, 0.9),
    (r"average hourly earnings", "Salarios por hora", "rezagado", -1.0, 0.6),
    (r"non-?farm", "Nóminas no agrícolas", "coincidente", 0.5, 1.0),
    (r"unemployment rate", "Tasa de paro", "rezagado", -1.0, 0.8),
    (r"unemployment claims|jobless", "Peticiones de subsidio", "anticipado", -1.0, 0.7),
    (r"\badp\b", "ADP", "anticipado", 0.5, 0.5),
    (r"jolts", "JOLTS", "anticipado", 0.5, 0.5),
    (r"ism|pmi", "ISM/PMI", "anticipado", 1.0, 0.9),
    (r"retail sales", "Ventas minoristas", "coincidente", 1.0, 0.8),
    (r"gdp", "PIB", "rezagado", 1.0, 0.8),
    (r"industrial production", "Producción industrial", "coincidente", 1.0, 0.5),
    (r"consumer (confidence|sentiment)|michigan", "Confianza consumidor", "anticipado", 1.0, 0.5),
    (r"durable goods", "Bienes duraderos", "anticipado", 1.0, 0.5),
    (r"building permits|housing starts", "Permisos construcción", "anticipado", 1.0, 0.4),
    (r"philly fed|empire state", "Encuesta Fed regional", "anticipado", 1.0, 0.4),
]


def clasificar(titulo):
    t = titulo.lower()
    for patron, nombre, tipo, d, peso in INDICADORES:
        if re.search(patron, t):
            return nombre, tipo, d, peso
    return None


def cargar_calendario(demo=False):
    if demo:
        ahora = datetime.now(timezone.utc)
        f = lambda dias: (ahora + timedelta(days=dias)).isoformat()
        return [
            dict(title="Core CPI m/m", country="USD", impact="High", date=f(-1), actual="0.4%", forecast="0.3%", previous="0.3%"),
            dict(title="ISM Manufacturing PMI", country="USD", impact="High", date=f(-2), actual="51.0", forecast="49.5", previous="48.8"),
            dict(title="Unemployment Claims", country="USD", impact="Medium", date=f(-1), actual="230K", forecast="220K", previous="218K"),
            dict(title="Retail Sales m/m", country="USD", impact="High", date=f(-3), actual="0.5%", forecast="0.3%", previous="0.2%"),
            dict(title="Non-Farm Employment Change", country="USD", impact="High", date=f(3), actual="", forecast="180K", previous="150K"),
            dict(title="FOMC Meeting Minutes", country="USD", impact="High", date=f(2), actual="", forecast="", previous=""),
        ]
    return json.loads(http_get("https://nfs.faireconomy.media/ff_calendar_thisweek.json"))


def evaluar_calendario(eventos):
    ahora = datetime.now(timezone.utc)
    senales, agenda, total = [], [], 0.0
    for e in eventos:
        if e.get("country") != "USD" or e.get("impact") not in ("High", "Medium"):
            continue
        try:
            fecha = datetime.fromisoformat(e["date"])
            if fecha.tzinfo is None:
                fecha = fecha.replace(tzinfo=timezone.utc)
        except Exception:
            continue
        clase = clasificar(e["title"])
        if fecha > ahora:  # evento futuro → va a la agenda
            if e["impact"] == "High":
                impl = ""
                if clase:
                    impl = f"si sale alto: bolsa {'↑' if clase[2] > 0 else '↓'}"
                agenda.append((fecha, e["title"], e.get("forecast", ""), impl))
            continue
        if not clase:
            continue
        nombre, tipo, direccion, peso = clase
        real, prev, prevision = num(e.get("actual")), num(e.get("previous")), num(e.get("forecast"))
        if real is None or prevision is None:
            continue
        # "Regla" para medir qué es una sorpresa grande: cuánto suele moverse el dato.
        # Sin historial, usamos la distancia previsión-anterior (heurística de la v1).
        escala = abs(prevision - prev) if prev is not None else 0
        escala = max(escala, 0.02 * abs(prevision), 0.05)
        z = (real - prevision) / escala
        edad_h = (ahora - fecha).total_seconds() / 3600
        s = math.tanh(z / 1.5) * direccion * peso * (1.0 if e["impact"] == "High" else 0.6)
        s *= decaimiento(edad_h, 120)  # vida media de 5 días
        if s < 0:
            s *= 1.2  # asimetría: las malas noticias pesan más (Andersen et al., 2003)
        total += s
        senales.append(dict(bloque="calendario", nombre=nombre, tipo=tipo, valor=real,
                            prevision=prevision, efecto=round(s, 3)))
    agenda.sort()
    return (math.tanh(total / 2) if senales else None), senales, agenda


# ───────────────────── 2. MACRO (FRED) ─────────────────────
# ANALOGÍA: el tablero de una carretera. No miramos solo dónde estás, sino si la
# carretera acaba de empezar a subir o bajar más de lo habitual (el z-score).
# tipo "anticipado" = faros del coche (ven lo que viene)
# tipo "rezagado"   = espejo retrovisor (confirma lo que ya pasó)
# (nombre, tipo, dirección para la bolsa, retardo en observaciones, peso)
SERIES = {
    "DGS2": ("Rendimiento bono 2 años", "anticipado", -1.0, 20, 1.5),
    "DFII10": ("Tipo real 10 años", "anticipado", -1.0, 20, 1.0),
    "T10Y2Y": ("Curva 10a-2a", "anticipado", 0.5, 20, 0.5),
    "BAMLH0A0HYM2": ("Spread high yield (estrés)", "anticipado", -1.0, 20, 1.2),
    "VIXCLS": ("VIX (miedo)", "anticipado", -1.0, 20, 1.2),
    "ICSA": ("Peticiones de subsidio", "anticipado", -1.0, 4, 0.8),
    "PERMIT": ("Permisos de construcción", "anticipado", 1.0, 1, 0.5),
    "PAYEMS": ("Nóminas no agrícolas", "coincidente", 0.5, 1, 0.8),
    "UNRATE": ("Tasa de paro", "rezagado", -1.0, 1, 0.6),
    "CPILFESL": ("IPC subyacente", "rezagado", -1.0, 1, 0.8),
    "DFF": ("Fed funds efectivo", "-", 0, 1, 0),  # solo se usa para el diferencial
}


def cargar_fred(demo=False):
    datos = {}
    if demo:
        rnd = random.Random(7)
        d0 = datetime(2024, 1, 1)
        fechas = [(d0 + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(700)]
        for sid in SERIES:
            base = {"DGS2": 4.0, "DFF": 3.9, "VIXCLS": 16}.get(sid, 100.0)
            deriva = {"DGS2": 0.004, "VIXCLS": -0.004}.get(sid, 0.0)
            x, serie = base, []
            for f in fechas:
                x += rnd.gauss(deriva, base * 0.01 if sid != "DFF" else 0.0)
                serie.append((f, x))
            datos[sid] = serie
        return datos
    for sid in SERIES:
        try:
            txt = http_get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd=2023-01-01")
            filas = []
            for f in list(csv.reader(io.StringIO(txt)))[1:]:
                try:
                    filas.append((f[0], float(f[1])))
                except (ValueError, IndexError):
                    pass
            datos[sid] = filas
        except Exception as ex:
            print(f"  ! FRED {sid}: {ex}")
    return datos


def zscore_cambio(serie, lag):
    vals = [v for _, v in serie]
    cambios = [vals[i] - vals[i - lag] for i in range(lag, len(vals))]
    if len(cambios) < 12:
        return None
    sd = statistics.pstdev(cambios)
    if sd == 0:
        return None
    return (cambios[-1] - statistics.mean(cambios)) / sd


def evaluar_macro(datos):
    senales = []
    for sid, (nombre, tipo, d, lag, peso) in SERIES.items():
        if peso == 0 or not datos.get(sid):
            continue
        z = zscore_cambio(datos[sid], lag)
        if z is None:
            continue
        senales.append(dict(bloque="macro", nombre=nombre, tipo=tipo, peso=peso,
                            efecto=round(math.tanh(z / 2) * d, 3)))
    # Diferencial 2 años − Fed funds. ANALOGÍA: el 2 años es lo que el mercado
    # APUESTA que hará el árbitro (la Fed); los Fed funds son lo que hace hoy.
    # Si apuesta por encima → espera subidas (malo para bolsa); por debajo → recortes.
    if datos.get("DGS2") and datos.get("DFF"):
        dff = dict(datos["DFF"])
        sp = [(f, v - dff[f]) for f, v in datos["DGS2"] if f in dff]
        z = zscore_cambio(sp, 20) if len(sp) > 40 else None
        if z is not None:
            nivel = sp[-1][1]
            s = -(0.5 * math.tanh(nivel / 0.75) + 0.5 * math.tanh(z / 2))
            senales.append(dict(bloque="macro", nombre="Diferencial 2a − Fed funds",
                                tipo="anticipado", peso=2.0, efecto=round(s, 3)))
    if not senales:
        return None, []
    score = sum(s["peso"] * s["efecto"] for s in senales) / sum(s["peso"] for s in senales)
    return score, senales


# ───────────────────── 3. NOTICIAS (léxico) ─────────────────────
# ANALOGÍA: escuchar el ruido del vecindario. Cuenta palabras "alegres" y "asustadas".
# Límite: no entiende el contexto ("no hay recesión" lo leería como negativo).
# Mejora futura: que un LLM clasifique cada titular.
LEXICO_BASE = {
    # alcistas
    "rate cut": 1.5, "rate cuts": 1.5, "cuts rates": 1.5, "recorte de tipos": 1.5,
    "rally": 1.0, "surge": 0.8, "soar": 1.0, "record high": 1.2, "all-time high": 1.2,
    "máximos históricos": 1.2, "beats expectations": 1.0, "better than expected": 1.0,
    "inflation cools": 1.2, "cooling inflation": 1.2, "soft landing": 1.0, "rebound": 0.8,
    "rebote": 0.8, "dovish": 1.2, "upbeat": 0.6, "gains": 0.5, "ganancias": 0.5,
    # bajistas
    "rate hike": -1.5, "rate hikes": -1.5, "subida de tipos": -1.5, "hot inflation": -1.2,
    "hotter than expected": -1.2, "inflation rises": -1.0, "recession": -1.2, "recesión": -1.2,
    "selloff": -1.2, "sell-off": -1.2, "plunge": -1.2, "tumble": -1.0, "crash": -1.5,
    "slump": -1.0, "desplome": -1.2, "tariff": -0.7, "tariffs": -0.7, "aranceles": -0.7,
    "layoffs": -0.6, "misses": -0.8, "worse than expected": -1.0, "hawkish": -1.2,
    "yields surge": -1.0, "fear": -0.5, "caída": -0.6,
}
LEXICO = [(re.compile(r"\b" + re.escape(k) + r"\b"), w) for k, w in LEXICO_BASE.items()]

FEEDS = {
    "general": [
        "https://news.google.com/rss/search?q=Fed+OR+inflation+OR+%22Wall+Street%22+when:1d&hl=en-US&gl=US&ceid=US:en",
        "https://www.cnbc.com/id/100003114/device/rss/rss.html",
        "https://finance.yahoo.com/news/rssindex",
    ],
    "SPX": ["https://news.google.com/rss/search?q=%22S%26P+500%22+when:1d&hl=en-US&gl=US&ceid=US:en"],
    "NDX": ["https://news.google.com/rss/search?q=Nasdaq+when:1d&hl=en-US&gl=US&ceid=US:en"],
}


def leer_rss(url):
    raiz = ET.fromstring(http_get(url))
    items = []
    for it in raiz.iter("item"):
        titulo = (it.findtext("title") or "").strip()
        resumen = re.sub(r"<[^>]+>", " ", it.findtext("description") or "")
        try:
            fecha = parsedate_to_datetime(it.findtext("pubDate"))
            if fecha.tzinfo is None:
                fecha = fecha.replace(tzinfo=timezone.utc)
        except Exception:
            fecha = None
        items.append(dict(titulo=titulo, resumen=resumen, fecha=fecha))
    return items


def cargar_noticias(demo=False):
    if demo:
        ahora = datetime.now(timezone.utc)
        h = lambda x: ahora - timedelta(hours=x)
        base = [dict(titulo="Wall Street rally as inflation cools", resumen="", fecha=h(2)),
                dict(titulo="Fed officials sound hawkish on rate path", resumen="", fecha=h(5)),
                dict(titulo="Tech stocks rebound after selloff", resumen="", fecha=h(9))]
        return {"general": base, "SPX": [dict(titulo="S&P 500 hits record high", resumen="", fecha=h(3))],
                "NDX": [dict(titulo="Nasdaq slump deepens on tariff fears", resumen="", fecha=h(4))]}
    out = {}
    for clave, urls in FEEDS.items():
        out[clave] = []
        for u in urls:
            try:
                out[clave] += leer_rss(u)
            except Exception as ex:
                print(f"  ! RSS {u[:50]}...: {ex}")
    return out


def pts(texto):
    t = texto.lower()
    return sum(w for patron, w in LEXICO if patron.search(t))


def evaluar_noticias(items):
    ahora = datetime.now(timezone.utc)
    total, usados = 0.0, []
    for it in items:
        s = 2 * pts(it["titulo"]) + pts(it["resumen"])  # el titular pesa el doble
        if s == 0:
            continue
        edad = (ahora - it["fecha"]).total_seconds() / 3600 if it["fecha"] else 12
        v = s * decaimiento(edad, 24)
        total += v
        usados.append((abs(v), round(v, 2), it["titulo"]))
    if not usados:
        return None, []
    usados.sort(reverse=True)
    return math.tanh(total / 6), usados[:4]


# ───────────────────── 4. TÉCNICO ─────────────────────
# ANALOGÍA: nadar con o contra la corriente. Aunque el pronóstico macro sea bueno,
# remar contra una corriente fuerte cansa: el técnico actúa como filtro.
def cargar_precios(simbolo, demo=False):
    if demo:
        rnd = random.Random(hash(simbolo) % 1000)
        x, cierres = 100.0, []
        for _ in range(300):
            x *= 1 + rnd.gauss(0.0006, 0.01)
            cierres.append(x)
        return cierres
    j = json.loads(http_get(f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(simbolo)}?range=2y&interval=1d"))
    c = j["chart"]["result"][0]["indicators"]["quote"][0]["close"]
    return [x for x in c if x is not None]


def rsi14(c):
    g = [max(c[i] - c[i - 1], 0) for i in range(len(c) - 14, len(c))]
    p = [max(c[i - 1] - c[i], 0) for i in range(len(c) - 14, len(c))]
    mg, mp = sum(g) / 14, sum(p) / 14
    return 100.0 if mp == 0 else 100 - 100 / (1 + mg / mp)


def evaluar_tecnico(c):
    if len(c) < 210:
        return None, {}
    sma = lambda n: sum(c[-n:]) / n
    p = c[-1]
    signo = lambda x: 1 if x > 0 else -1
    tendencia = 0.2 * signo(p - sma(20)) + 0.3 * signo(p - sma(50)) + 0.5 * signo(p - sma(200))
    rets = [c[i] / c[i - 1] - 1 for i in range(len(c) - 20, len(c))]
    vol = statistics.pstdev(rets) * math.sqrt(20) or 1e-9
    mom = math.tanh(((p / c[-21] - 1) / vol) / 1.5)  # momentum ajustado por volatilidad
    r = rsi14(c)
    score = 0.45 * tendencia + 0.55 * mom
    if r > 70:
        score -= 0.15  # sobrecompra: aviso (como un coche ya muy acelerado)
    elif r < 30:
        score += 0.15  # sobreventa
    score = max(-1.0, min(1.0, score))
    return score, dict(precio=round(p, 2), sma20=round(sma(20), 2), sma50=round(sma(50), 2),
                       sma200=round(sma(200), 2), rsi=round(r, 1), momentum=round(mom, 2))


# ───────────────────── COMBINAR Y MOSTRAR ─────────────────────
def combinar(indice, partes):
    """La 'receta': mezcla con pesos. Si falta un ingrediente, reparte el peso entre los demás."""
    w = {k: PESOS[indice][k] for k, v in partes.items() if v is not None}
    if not w:
        return None, {}
    suma = sum(w.values())
    aporte = {k: w[k] * partes[k] / suma for k in w}
    return sum(aporte.values()), aporte


def diagnostico_divergencia(senales):
    """ANALOGÍA: faros vs retrovisor. Si los faros (anticipados) ven mejora y el
    retrovisor (rezagados) aún muestra empeoramiento, puede estar girando la tendencia."""
    def media(tipo):
        v = [s["efecto"] for s in senales if s["tipo"] == tipo]
        return sum(v) / len(v) if v else None
    ant, rez = media("anticipado"), media("rezagado")
    if ant is None or rez is None:
        return ant, rez, "Sin datos suficientes para comparar."
    if ant > 0.15 and rez < -0.15:
        txt = "Divergencia: posible GIRO ALCISTA (los anticipados mejoran antes que los rezagados)."
    elif ant < -0.15 and rez > 0.15:
        txt = "Divergencia: posible GIRO BAJISTA (los anticipados empeoran antes que los rezagados)."
    elif (ant > 0.15 and rez > 0.15) or (ant < -0.15 and rez < -0.15):
        txt = "Anticipados y rezagados van en la misma dirección: tendencia CONFIRMADA."
    else:
        txt = "Sin divergencia clara."
    return ant, rez, txt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true", help="usar datos inventados")
    ap.add_argument("--json", help="guardar resultado en un archivo JSON")
    a = ap.parse_args()

    print("Descargando datos..." if not a.demo else "MODO DEMO (datos inventados)")
    bloques = {}
    for nombre, fn in (("calendario", lambda: cargar_calendario(a.demo)),
                       ("fred", lambda: cargar_fred(a.demo)),
                       ("noticias", lambda: cargar_noticias(a.demo))):
        try:
            bloques[nombre] = fn()
        except Exception as ex:
            print(f"  ! {nombre} no disponible: {ex}")
            bloques[nombre] = None

    cal_score, cal_sen, agenda = (None, [], [])
    if bloques["calendario"]:
        cal_score, cal_sen, agenda = evaluar_calendario(bloques["calendario"])
    mac_score, mac_sen = evaluar_macro(bloques["fred"]) if bloques["fred"] else (None, [])
    div = diagnostico_divergencia(cal_sen + mac_sen)

    resultado = {}
    for ix in ("SPX", "NDX"):
        noti_score, top = (None, [])
        if bloques["noticias"]:
            n = bloques["noticias"]
            noti_score, top = evaluar_noticias(n["general"] + n[ix])
        try:
            tec_score, tec = evaluar_tecnico(cargar_precios(SIMBOLOS[ix], a.demo))
        except Exception as ex:
            print(f"  ! técnico {ix}: {ex}")
            tec_score, tec = None, {}
        partes = dict(calendario=cal_score, macro=mac_score, noticias=noti_score, tecnico=tec_score)
        total, aporte = combinar(ix, partes)
        resultado[ix] = dict(score=total, sesgo=etiqueta(total) if total is not None else "SIN DATOS",
                             bloques=partes, aporte=aporte, tecnico=tec, titulares=top)

    print("\n" + "=" * 64)
    print("  ESCÁNER DE SENTIMIENTO · " + datetime.now().strftime("%Y-%m-%d %H:%M"))
    print("=" * 64)
    for ix, r in resultado.items():
        print(f"\n▶ {NOMBRES[ix]}")
        if r["score"] is None:
            print("  Sin datos suficientes.")
            continue
        print(f"  Puntuación: {r['score']:+.2f}  {barra(r['score'])}  → {r['sesgo']}")
        for k, v in r["bloques"].items():
            if v is None:
                print(f"    {k:<11} sin datos")
            else:
                print(f"    {k:<11} {v:+.2f}  (aporta {r['aporte'][k]:+.2f})")
        if r["tecnico"]:
            t = r["tecnico"]
            print(f"    técnico: precio {t['precio']} | SMA20 {t['sma20']} | SMA50 {t['sma50']} | "
                  f"SMA200 {t['sma200']} | RSI {t['rsi']}")
        for _, v, titulo in r["titulares"][:3]:
            print(f"    titular ({v:+.1f}): {titulo[:80]}")

    print("\n▶ Faros (anticipados) vs retrovisor (rezagados)")
    if div[0] is not None:
        print(f"  anticipados {div[0]:+.2f} | rezagados {div[1]:+.2f}")
    print("  " + div[2])

    if cal_sen:
        print("\n▶ Sorpresas recientes del calendario (efecto sobre la bolsa)")
        for s in sorted(cal_sen, key=lambda x: -abs(x["efecto"])):
            print(f"  {s['nombre']:<24} real {s['valor']} vs previsión {s['prevision']}  → {s['efecto']:+.2f}")
    if agenda:
        print("\n▶ Próximos eventos de alto impacto (prepárate, no operes al milisegundo)")
        for f, t, prev, impl in agenda[:8]:
            print(f"  {f.astimezone().strftime('%a %d %H:%M')}  {t}  (prev. {prev or '—'})  {impl}")
    print("\nNo es asesoramiento financiero. Pesos sin calibrar: haz backtest antes de confiar.")

    if a.json:
        salida = dict(
            generado=datetime.now(timezone.utc).isoformat(),
            indices=resultado,
            divergencia=dict(anticipados=div[0], rezagados=div[1], texto=div[2]),
            senales=cal_sen + mac_sen,
            agenda=[dict(fecha=f.isoformat(), evento=t, prevision=pv, implicacion=im)
                    for f, t, pv, im in agenda[:10]],
        )
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(salida, f, ensure_ascii=False, indent=2, default=str)
        print(f"JSON guardado en {a.json}")


if __name__ == "__main__":
    main()
