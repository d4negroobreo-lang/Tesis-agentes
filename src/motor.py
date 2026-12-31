# -*- coding: utf-8 -*-
"""Motor de scoring (0-100), bloqueos, límites, decisión y entradas escalonadas.
Un dato ausente no puntúa ni penaliza: reduce la cobertura."""
from util import num

PESOS = {"calidad": 25, "valoracion": 25, "crecimiento": 20, "solidez": 15, "tecnico": 10, "sector": 5}
MINERAS = {"FCX", "NEM", "RIO", "IVN.TO", "HL", "KAP.L", "MP", "UUUU", "USAR", "REP.MC"}
ELECTRICAS = {"VST"}
GROWTH = {"ORCL", "NVDA", "IREN", "OKLO", "NNE"}
LIMITES = {"consolidada": 6.0, "growth": 4.0, "especulativa": 2.0, "tema": 30.0}


SECTORES = {
    "Materiales y minería": ["FCX", "NEM", "RIO", "IVN.TO", "HL", "MP", "USAR", "REMX", "VVMX.DE"],
    "Energía y nuclear": ["REP.MC", "VST", "OKLO", "BWXT", "NNE", "KAP.L", "UUUU"],
    "Tecnología y defensa": ["ORCL", "NVDA", "IREN", "IDA.DE"],
}
SECTOR_AVISO, SECTOR_MAX = 20.0, 25.0


def sectores(cartera):
    """Peso de cada sector. No incluye lo que haya dentro de los fondos de MyInvestor."""
    return {s: sum(p.get("peso_pct") or 0 for p in cartera["posiciones"] if p.get("ticker") in t)
            for s, t in SECTORES.items()}


def _lin(x, malo, bueno):
    """0 en 'malo', 1 en 'bueno' (sirve en ambos sentidos)."""
    x = num(x)
    return None if x is None else max(0.0, min(1.0, (x - malo) / (bueno - malo)))


def _pos(x, malo, bueno):
    """Múltiplo: si es negativo (pérdidas) puntúa 0."""
    x = num(x)
    return None if x is None else (0.0 if x <= 0 else _lin(x, malo, bueno))


def _cagr(filas, k, n):
    v = [f.get(k) for f in filas]
    if len(v) <= n or not v[-1] or not v[-1 - n] or v[-1] <= 0 or v[-1 - n] <= 0:
        return None
    return (v[-1] / v[-1 - n]) ** (1 / n) - 1


def entradas(hist):
    """ATR14 diario y tres niveles (40/30/30) bajo el precio."""
    if hist is None or len(hist) < 60:
        return None
    h, l, c = hist["High"], hist["Low"], hist["Close"]
    prev = c.shift()
    tr = (h - l).combine((h - prev).abs(), max).combine((l - prev).abs(), max)
    atr, p = num(tr.tail(14).mean()), num(c.dropna().iloc[-1])
    if not atr or not p:
        return None
    niveles = [p - atr, p - 2.5 * atr, p - 4 * atr]
    if niveles[2] <= 0:
        return None
    return {"niveles": [round(x, 2) for x in niveles], "reparto": [40, 30, 30],
            "revision": round(min(num(l.tail(252).min()), niveles[2]) - atr, 2)}


def macd_semanal(hist):
    """MACD 12/26/9 sobre cierres semanales."""
    if hist is None or "Close" not in hist:
        return None
    c = hist["Close"].dropna().resample("W-FRI").last().dropna()
    if len(c) < 35:
        return None
    d = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    h = d - d.ewm(span=9, adjust=False).mean()
    cruce = " (cruce esta semana)" if (h.iloc[-1] > 0) != (h.iloc[-2] > 0) else ""
    return ("alcista" if h.iloc[-1] > 0 else "bajista") + cruce


def historial(previo, filas, dia):
    """Guarda un registro por día y ticker (máx. 120) y anota cambios de decisión."""
    for f in filas:
        T = f.get("ticker")
        if not T or not f.get("decision"):
            continue
        h = [x for x in previo.get(T, []) if x["dia"] != dia]
        f["antes"] = h[-1]["decision"] if h and h[-1]["decision"] != f["decision"] else None
        previo[T] = (h + [{"dia": dia, "decision": f["decision"], "score": f.get("score"), "precio": f.get("precio")}])[-120:]
    return previo


def puntuar(ticker, val, filas, tec):
    ult = filas[-1] if filas else {}
    ciclica = ticker in MINERAS
    ev = val.get("ev_ebitda")
    partes = {
        "calidad": [_lin(ult.get("roic"), 0, .18), _lin(ult.get("margen_op"), 0, .25), _lin(ult.get("roe"), 0, .18)],
        "valoracion": [_pos(ev, 12 if ciclica else 22, 4 if ciclica else 9),
                       _lin(val.get("fcf_yield"), 0, .08),
                       None if ciclica else _pos(val.get("per_forward"), 35, 12)],
        "crecimiento": [_lin(_cagr(filas, "ingresos", 3), -.02, .15), _lin(_cagr(filas, "eps_diluido", 3), -.05, .18),
                        _lin(ult.get("dilucion_yoy"), .08, 0)],
        "solidez": [_lin(ult.get("dn_ebitda"), 5 if ticker in ELECTRICAS else 3.5, 1),
                    _lin(ult.get("cobertura_intereses"), 1.5, 10), _lin(ult.get("current_ratio"), .8, 2)],
        "tecnico": [_lin(tec.get("dist_sma200"), -.25, .05), _lin(tec.get("rsi14_semanal"), 75, 35)],
        "sector": [],  # sin fuente de datos todavía
    }
    pts = posible = 0.0
    detalle = {}
    for k, v in partes.items():
        ok = [x for x in v if x is not None]
        if ok:
            peso = PESOS[k] * len(ok) / len(v)
            nota = sum(ok) / len(ok)
            pts += peso * nota
            posible += peso
            detalle[k] = round(PESOS[k] * nota, 1)
    bloqueos, penal = [], 0
    fcf, dil, dn = ult.get("fcf"), ult.get("dilucion_yoy"), ult.get("dn_ebitda")
    if dn is not None and dn > 4 and ticker not in ELECTRICAS:
        bloqueos.append("deuda neta/EBITDA > 4")
    if fcf is not None and fcf < 0:
        penal += 5
        if dil is not None and dil > .10:
            bloqueos.append("quema caja y diluye más de un 10 %")
    if dil is not None and dil > .05:
        penal += 5
    score = max(0, round(100 * pts / posible - penal)) if posible else None
    return {"score": score, "cobertura": round(posible), "detalle": detalle, "bloqueos": bloqueos}


def tope(ticker, cartera):
    pos = next((p for p in cartera["posiciones"] if p.get("ticker") == ticker), {})
    return LIMITES["especulativa" if pos.get("especulativa") else "growth" if ticker in GROWTH else "consolidada"]


def decidir(fila, cartera, juez):
    """Aplica límites y decide. Nunca vende solo por caída de precio."""
    T, peso = fila["ticker"], fila.get("peso") or 0
    pos = next((p for p in cartera["posiciones"] if p.get("ticker") == T), {})
    clase = "especulativa" if pos.get("especulativa") else ("growth" if T in GROWTH else "consolidada")
    tope = LIMITES[clase]
    s, cob = fila.get("score"), fila.get("cobertura") or 0
    bloqueos = list(fila.get("bloqueos") or [])
    muerta = str((juez or {}).get("veredicto_tras_ataque", "")).lower() == "muerta"
    if muerta:
        bloqueos.append("el Red Team da la tesis por muerta")
    sobre = peso > tope
    lleno = (fila.get("peso_tema") or 0) > LIMITES["tema"]
    sector = next((n for n, t in SECTORES.items() if T in t), None)
    peso_sector = sectores(cartera).get(sector, 0)
    sector_lleno = peso_sector > SECTOR_MAX
    motivos = list(bloqueos)
    if peso_sector > SECTOR_AVISO:
        motivos.append(f"el sector {sector} pesa {peso_sector:.2f} % (aviso {SECTOR_AVISO:g} %, máximo {SECTOR_MAX:g} %)")
    if sobre:
        motivos.append(f"pesa {peso:.2f} % y el tope de {clase} es {tope:g} %")
    if lleno:
        motivos.append(f"su tema supera el {LIMITES['tema']:g} %")
    fiable = s is not None and cob >= 70
    if pos.get("tipo") != "accion":
        d = "NO AUMENTAR" if sobre or lleno or sector_lleno else "MANTENER"
        motivos.append("sin métricas empresariales: solo límites y exposición")
    elif muerta and fiable and s < 45:
        d = "REVISAR TESIS"
        motivos.append("sin Fair Value no se recomienda vender")
    elif peso > tope * 1.5:
        d = "REDUCIR"
    elif bloqueos or sobre or lleno or sector_lleno:
        d = "NO AUMENTAR"
    elif not fiable:
        d = "VIGILAR"
        motivos.append(f"cobertura de datos {cob} %: insuficiente")
    elif s >= 75 and fila.get("sentencia") == "COMPRAR":
        d = "AUMENTAR"
    elif s >= 60:
        d = "MANTENER"
    else:
        d = "VIGILAR"
    if s is not None:
        motivos.append(f"puntuación {s}/100 (cobertura {cob} %)")
    fila.update(decision=d, motivos=motivos, margen_pp=round(max(0, tope - peso), 2),
                cambiaria=(juez or {}).get("que_cambiaria_el_veredicto") or "N/D")
    return fila
