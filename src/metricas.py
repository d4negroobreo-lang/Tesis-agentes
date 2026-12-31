# -*- coding: utf-8 -*-
"""Cálculos: técnico, fundamentales, múltiplos históricos, dividendos."""
import math
import pandas as pd
from util import num, div


# ----------------------------------------------------------------------------
# helpers sobre DataFrames de yfinance
# ----------------------------------------------------------------------------
def _fila(df, *nombres):
    if df is None or getattr(df, "empty", True):
        return None
    for n in nombres:
        if n in df.index:
            return df.loc[n]
    etiquetas = [str(i).lower() for i in df.index]
    for n in nombres:
        for i, lab in enumerate(etiquetas):
            if n.lower() in lab:
                return df.iloc[i]
    return None


def _val(df, ts, *nombres):
    s = _fila(df, *nombres)
    if s is None:
        return None
    try:
        return num(s.get(ts))
    except Exception:
        return None


# ----------------------------------------------------------------------------
# TÉCNICO
# ----------------------------------------------------------------------------
def _rsi_wilder(close: pd.Series, n: int = 14) -> float:
    if close is None or len(close) < n + 2:
        return None
    delta = close.diff()
    sube = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    baja = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    ult = -1
    if baja.iloc[ult] == 0:
        return 100.0
    rs = sube.iloc[ult] / baja.iloc[ult]
    return float(100 - 100 / (1 + rs))


def tecnico(hist: pd.DataFrame) -> dict:
    """hist diario (>=1 año, idealmente 2). Devuelve dict de indicadores."""
    r = {}
    if hist is None or hist.empty or "Close" not in hist:
        return r
    close = hist["Close"].dropna()
    if len(close) < 30:
        return r
    r["fecha_ultimo"] = str(close.index[-1].date())
    r["precio"] = num(close.iloc[-1])
    precio = r["precio"]

    r["sma50"] = num(close.rolling(50).mean().iloc[-1]) if len(close) >= 50 else None
    r["sma200"] = num(close.rolling(200).mean().iloc[-1]) if len(close) >= 200 else None
    r["dist_sma200"] = div(precio, r["sma200"]) and (precio / r["sma200"] - 1)
    r["dist_sma50"] = div(precio, r["sma50"]) and (precio / r["sma50"] - 1)
    if r["sma200"] and len(close) >= 220:
        sma_prev = num(close.rolling(200).mean().iloc[-21])
        r["sma200_pendiente"] = (r["sma200"] / sma_prev - 1) if sma_prev else None

    ventana = hist.tail(252)
    r["high52"] = num(ventana["High"].max()) if "High" in ventana else num(ventana["Close"].max())
    r["low52"] = num(ventana["Low"].min()) if "Low" in ventana else num(ventana["Close"].min())
    r["dist_high52"] = (precio / r["high52"] - 1) if r.get("high52") else None
    r["dist_low52"] = (precio / r["low52"] - 1) if r.get("low52") else None
    r["rango52_pos"] = div(precio - (r.get("low52") or 0), (r.get("high52") or 0) - (r.get("low52") or 0))

    r["rsi14_diario"] = _rsi_wilder(close, 14)
    sem = close.resample("W-FRI").last().dropna()
    r["rsi14_semanal"] = _rsi_wilder(sem, 14)
    men = close.resample("ME").last().dropna()
    r["rsi14_mensual"] = _rsi_wilder(men, 14) if len(men) >= 16 else None

    def ret(k):
        if len(close) > k:
            return precio / num(close.iloc[-1 - k]) - 1
        return None
    r["ret_1m"], r["ret_6m"], r["ret_1y"] = ret(21), ret(126), ret(252)

    rets = close.pct_change().dropna().tail(252)
    r["vol_anual"] = num(rets.std() * math.sqrt(252)) if len(rets) > 30 else None
    if "Volume" in hist:
        v = hist["Volume"].dropna()
        r["vol60"] = num(v.tail(60).mean())
        if len(v) >= 80:
            v20, v60_prev = num(v.tail(20).mean()), num(v.iloc[-80:-20].mean())
            r["vol_rel"] = (v20 / v60_prev) if v60_prev else None

    lows = {}
    for n, k in (("min20", 20), ("min60", 60), ("min120", 120), ("min252", 252)):
        if len(ventana) >= min(k, 20):
            lows[n] = num(ventana["Low"].tail(k).min()) if "Low" in ventana else num(ventana["Close"].tail(k).min())
    r["soportes"] = lows

    tend = "lateral"
    if r.get("sma200"):
        if precio > r["sma200"] and (r.get("sma200_pendiente") or 0) > -0.02:
            tend = "alcista"
        elif precio < r["sma200"] and (r.get("sma200_pendiente") or 0) < 0.02:
            tend = "bajista"
    r["tendencia"] = tend
    return r


# ----------------------------------------------------------------------------
# FUNDAMENTALES (5 ejercicios)
# ----------------------------------------------------------------------------
CAMPOS_ANUALES = [
    ("ingresos", ("Total Revenue", "Operating Revenue")),
    ("bruto", ("Gross Profit",)),
    ("op_income", ("Operating Income", "EBIT")),
    ("ebit", ("EBIT", "Operating Income")),
    ("ebitda", ("EBITDA", "Normalized EBITDA")),
    ("neto", ("Net Income Common Stockholders", "Net Income")),
    ("intereses", ("Interest Expense", "Interest Expense Non Operating")),
    ("impuestos", ("Tax Provision",)),
    ("pretax", ("Pretax Income",)),
    ("eps_diluido", ("Diluted EPS",)),
    ("acciones", ("Diluted Average Shares", "Basic Average Shares")),
]
CAMPOS_BALANCE = [
    ("deuda", ("Total Debt",)),
    ("caja", ("Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments")),
    ("caja_inv", ("Cash Cash Equivalents And Short Term Investments", "Cash And Cash Equivalents")),
    ("patrimonio", ("Stockholders Equity", "Common Stock Equity")),
    ("minoritarios", ("Minority Interest",)),
    ("activo_corriente", ("Current Assets",)),
    ("pasivo_corriente", ("Current Liabilities",)),
    ("acciones_bs", ("Ordinary Shares Number", "Share Issued")),
]
CAMPOS_CAJA = [
    ("cfo", ("Operating Cash Flow",)),
    ("capex", ("Capital Expenditure",)),
    ("fcf", ("Free Cash Flow",)),
    ("div_pagados", ("Cash Dividends Paid", "Common Stock Dividend Paid")),
    ("recompras", ("Repurchase Of Capital Stock",)),
    ("emision", ("Issuance Of Capital Stock",)),
]


def _serie_anual(df, ts, nombre, alias):
    return _val(df, ts, *alias)


def fundamentales(inc, bs, cf) -> list:
    """Devuelve lista de dicts por ejercicio (orden cronológico, máx 5)."""
    cols = set()
    for d in (inc, bs, cf):
        if d is not None and not d.empty:
            cols |= set(d.columns)
    años = sorted(cols)[-5:]
    filas = []
    for ts in años:
        r = {"anio": pd.Timestamp(ts).year, "fecha": str(pd.Timestamp(ts).date())}
        for nombre, alias in CAMPOS_ANUALES:
            r[nombre] = _serie_anual(inc, ts, nombre, alias)
        for nombre, alias in CAMPOS_BALANCE:
            r[nombre] = _serie_anual(bs, ts, nombre, alias)
        for nombre, alias in CAMPOS_CAJA:
            r[nombre] = _serie_anual(cf, ts, nombre, alias)

        if r["capex"] is not None and r["capex"] < 0:
            r["capex"] = abs(r["capex"])
        if r["fcf"] is None and r["cfo"] is not None:
            r["fcf"] = r["cfo"] - (r["capex"] or 0)
        if r["intereses"] is not None:
            r["intereses"] = abs(r["intereses"])
        if r["acciones"] is None:
            r["acciones"] = r["acciones_bs"]

        ing = r["ingresos"]
        r["margen_bruto"] = div(r["bruto"], ing) if ing and ing > 0 else None
        r["margen_op"] = div(r["op_income"], ing) if ing and ing > 0 else None
        r["margen_neto"] = div(r["neto"], ing) if ing and ing > 0 else None
        r["margen_fcf"] = div(r["fcf"], ing) if ing and ing > 0 else None

        # ROIC estimado = EBIT x (1 - t) / (deuda + patrimonio + minoritarios - caja)
        t = None
        if r["impuestos"] is not None and r["pretax"]:
            t = r["impuestos"] / r["pretax"]
            if t < 0 or t > 0.5:
                t = None
        tasa_asumida = False
        if t is None:
            t = 0.21
            tasa_asumida = True
        r["tasa_impositiva"] = t
        r["tasa_asumida"] = tasa_asumida
        cap_inv = None
        if r["patrimonio"] is not None:
            cap_inv = (r["deuda"] or 0) + r["patrimonio"] + (r["minoritarios"] or 0) - (r["caja"] or 0)
        if r["ebit"] is not None and cap_inv and cap_inv > 0:
            r["roic"] = r["ebit"] * (1 - t) / cap_inv
        else:
            r["roic"] = None
        r["roe"] = div(r["neto"], r["patrimonio"]) if r["patrimonio"] and r["patrimonio"] > 0 else None
        r["deuda_neta"] = (r["deuda"] or 0) - (r["caja"] or 0) if (r["deuda"] is not None or r["caja"] is not None) else None
        r["cobertura_intereses"] = div(r["ebit"], r["intereses"]) if r["intereses"] and r["intereses"] > 0 else None
        r["dn_ebitda"] = div(r["deuda_neta"], r["ebitda"]) if r["ebitda"] and r["ebitda"] > 0 else None
        r["payout_fcf"] = div(r["div_pagados"], r["fcf"]) if r["fcf"] and r["fcf"] > 0 else None
        r["payout_eps"] = div(r["div_pagados"], r["neto"]) if r["neto"] and r["neto"] > 0 else None
        r["current_ratio"] = div(r["activo_corriente"], r["pasivo_corriente"])
        filas.append(r)

    # dilución año a año
    for i, r in enumerate(filas):
        if i > 0 and r["acciones"] and filas[i - 1]["acciones"]:
            r["dilucion_yoy"] = r["acciones"] / filas[i - 1]["acciones"] - 1
        else:
            r["dilucion_yoy"] = None
    return filas


# ----------------------------------------------------------------------------
# MÚLTIPLOS HISTÓRICOS APROXIMADOS (media 5 años)
# ----------------------------------------------------------------------------
def multiplos_historicos(filas, hist_m) -> dict:
    """PER y EV/EBITDA aproximados por ejercicio usando precio medio del año.

    hist_m: histórico mensual (5y) con columna Close.
    """
    out = {"per": {}, "ev_ebitda": {}}
    if hist_m is None or hist_m.empty:
        return out
    close = hist_m["Close"].dropna()
    if close.empty:
        return out
    close.index = pd.to_datetime(close.index)
    por_anio = close.groupby(close.index.year).mean()
    for r in filas:
        y = r["anio"]
        precio_med = num(por_anio.get(y))
        if precio_med is None:
            continue
        eps = r.get("eps_diluido")
        if eps and eps > 0:
            out["per"][y] = precio_med / eps
        if r.get("ebitda") and r["ebitda"] > 0 and r.get("acciones"):
            ev = precio_med * r["acciones"] + (r.get("deuda") or 0) - (r.get("caja") or 0)
            out["ev_ebitda"][y] = ev / r["ebitda"]
    return out


def media(d):
    vals = [v for v in d.values() if v is not None]
    if not vals:
        return None
    return sum(vals) / len(vals)


# ----------------------------------------------------------------------------
# DIVIDENDOS
# ----------------------------------------------------------------------------
def dividendos(divs, precio, filas) -> dict:
    r = {"paga": False, "por_anio": {}, "recortes": [], "anios_pagando": 0,
         "dps_12m": 0.0, "yield": None, "racha": 0}
    if divs is None or len(divs) == 0:
        return r
    r["paga"] = True
    try:
        d = divs.copy()
        d.index = pd.to_datetime(d.index)
        por_anio = d.groupby(d.index.year).sum()
        r["por_anio"] = {int(k): float(v) for k, v in por_anio.items()}
        anios = sorted(r["por_anio"])
        r["anios_pagando"] = len(anios)
        # recortes interanuales > 5 %
        for i in range(1, len(anios)):
            prev, cur = r["por_anio"][anios[i - 1]], r["por_anio"][anios[i]]
            if prev > 0 and cur < prev * 0.95:
                r["recortes"].append((anios[i], prev, cur))
        # racha actual sin recortes
        racha = 0
        for i in range(len(anios) - 1, 0, -1):
            if r["por_anio"][anios[i]] < r["por_anio"][anios[i - 1]] * 0.95:
                break
            racha += 1
        r["racha"] = racha
        hace_12m = d[d.index >= (d.index.max() - pd.Timedelta(days=365))]
        r["dps_12m"] = float(hace_12m.sum())
        r["yield"] = (r["dps_12m"] / precio) if precio else None
        r["ultima_fecha"] = str(d.index.max().date())
    except Exception:
        pass
    return r


# ----------------------------------------------------------------------------
# MÉTRICAS DE VALORACIÓN ACTUALES (a partir de info de Yahoo + estados)
# ----------------------------------------------------------------------------
def valoracion_actual(info: dict, filas: list) -> dict:
    v = {}
    precio = num(info.get("currentPrice")) or num(info.get("previousClose"))
    mcap = num(info.get("marketCap"))
    v["precio"] = precio
    v["mcap"] = mcap
    ult = filas[-1] if filas else {}

    ev = num(info.get("enterpriseValue"))
    if ev is None and mcap is not None:
        ev = mcap + (ult.get("deuda") or 0) - (ult.get("caja") or 0)
    v["ev"] = ev

    v["per_trailing"] = num(info.get("trailingPE"))
    v["per_forward"] = num(info.get("forwardPE"))
    v["pb"] = num(info.get("priceToBook"))
    v["ev_ebitda"] = num(info.get("enterpriseToEbitda"))
    if v["ev_ebitda"] is None and ev and ult.get("ebitda") and ult["ebitda"] > 0:
        v["ev_ebitda"] = ev / ult["ebitda"]
    v["ev_ventas"] = num(info.get("enterpriseToRevenue"))
    v["ps"] = num(info.get("priceToSalesTrailing12Months")) or div(mcap, num(info.get("totalRevenue")))
    v["margen_neto_ttm"] = num(info.get("profitMargins"))
    v["ev_ebit"] = div(ev, ult.get("ebit")) if ult.get("ebit") and ult["ebit"] > 0 else None

    fcf = num(info.get("freeCashflow"))
    if fcf is None:
        fcf = ult.get("fcf")
    v["fcf"] = fcf
    v["p_fcf"] = div(mcap, fcf) if fcf and fcf > 0 else None
    v["fcf_yield"] = div(fcf, mcap) if fcf and mcap else None
    # guardianes de cordura: valores absurdos de Yahoo (mezclas de moneda, denominadores rotos) -> N/D
    if v["fcf_yield"] is not None and abs(v["fcf_yield"]) > 1.0:
        v["fcf_yield"] = None
        v["p_fcf"] = None
    if v["p_fcf"] is not None and v["p_fcf"] > 300:
        v["p_fcf"] = None
    if v["ev_ebitda"] is not None and abs(v["ev_ebitda"]) > 250:
        v["ev_ebitda"] = None
    if v["per_trailing"] is not None and abs(v["per_trailing"]) > 500:
        v["per_trailing"] = None
    if v["per_forward"] is not None and abs(v["per_forward"]) > 500:
        v["per_forward"] = None

    v["roic_ult"] = ult.get("roic")
    v["dn_ebitda"] = ult.get("dn_ebitda")
    v["cobertura_intereses"] = ult.get("cobertura_intereses")
    v["current_ratio"] = ult.get("current_ratio") or num(info.get("currentRatio"))
    v["beta"] = num(info.get("beta"))
    v["acciones"] = num(info.get("sharesOutstanding")) or num(info.get("impliedSharesOutstanding"))
    v["empleados"] = num(info.get("fullTimeEmployees"))
    v["sector"] = info.get("sector") or "N/D"
    v["industria"] = info.get("industry") or "N/D"
    v["pais_sede"] = info.get("country") or "N/D"
    v["nombre"] = info.get("longName") or info.get("shortName") or ""
    v["moneda"] = info.get("currency") or "N/D"
    v["moneda_finanzas"] = info.get("financialCurrency") or v["moneda"]
    v["recomendacion"] = info.get("recommendationKey") or "N/D"
    v["n_analistas"] = num(info.get("numberOfAnalystOpinions"))
    v["precio_objetivo"] = num(info.get("targetMeanPrice"))
    v["insiders_pct"] = num(info.get("heldPercentInsiders"))
    v["institucionales_pct"] = num(info.get("heldPercentInstitutions"))
    v["rentabilidad_5y_media_per"] = None
    return v


# ----------------------------------------------------------------------------
# MÉTODO DAMODARAN: P/S leído junto al margen neto
# ----------------------------------------------------------------------------
def damodaran_ps(ps_emp, margen_emp, peers) -> dict:
    """Damodaran: el P/S no dice nada sin el margen. Se compara el 'PER implícito'
    (P/S ÷ margen neto) de la empresa con la MEDIANA de sus comparables de sector.

    - ratio_emp = PS / margen_neto  (cuántas veces ventas paga el mercado por cada punto de margen)
    - mediana  = mediana de ratio de los comparables con margen positivo
    - si ratio_emp está ≥20 % por debajo de la mediana -> BARATA
      si está ≥20 % por encima -> CARA; si no -> EN SU PRECIO
    """
    import statistics
    out = {"veredicto": "N/D", "ps": ps_emp, "margen": margen_emp, "ratio": None,
           "mediana": None, "n": 0, "dif": None, "min": None, "max": None, "motivo": None}
    if ps_emp is None or margen_emp is None or ps_emp <= 0 or margen_emp <= 0:
        out["motivo"] = "sin beneficio neto positivo en 12 meses: el P/S no se puede leer con el margen"
        return out
    ratios = []
    for p in (peers or []):
        psp, mp = p.get("ps"), p.get("margen_neto")
        if psp and mp and psp > 0 and mp > 0:
            ratios.append(psp / mp)
    out["n"] = len(ratios)
    if len(ratios) < 2:
        out["motivo"] = "menos de 2 comparables con margen positivo"
        return out
    med = statistics.median(ratios)
    ratio = ps_emp / margen_emp
    dif = ratio / med - 1
    out.update(ratio=ratio, mediana=med, dif=dif, min=min(ratios), max=max(ratios))
    if dif <= -0.20:
        out["veredicto"] = "BARATA"
    elif dif >= 0.20:
        out["veredicto"] = "CARA"
    else:
        out["veredicto"] = "EN SU PRECIO"
    return out
