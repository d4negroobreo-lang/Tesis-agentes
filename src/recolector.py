# -*- coding: utf-8 -*-
"""Recogida de datos: Yahoo Finance (yfinance), noticias (Google News RSS),
filings (SEC EDGAR) y construcción del paquete de datos en markdown."""
import os
import json
import time
import socket
import datetime as dt
import urllib.parse

import yfinance as yf
import feedparser

from util import num, fmill, fnum, fpct, fx, md_tabla, recorta
import metricas as M
from universo import RETENCION_PAIS, nombres_news

socket.setdefaulttimeout(30)

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR_DATOS = os.path.join(RAIZ, "datos")
SEC_UA = os.environ.get("SEC_USER_AGENT", "TesisAgentes/1.0 (uso personal; contacto: usuario@ejemplo.com)")


# ----------------------------------------------------------------------------
# Yahoo Finance
# ----------------------------------------------------------------------------
def bajar_ticker(ticker: str) -> dict:
    """Descarga todo lo necesario de un ticker. No lanza: devuelve dict con 'error' si falla."""
    out = {"ticker": ticker, "error": None}
    try:
        tk = yf.Ticker(ticker)
        try:
            out["info"] = tk.info or {}
        except Exception as e:
            out["info"] = {}
            out["error"] = f"info: {e!r}"[:200]
        try:
            out["hist"] = tk.history(period="5y", interval="1d", auto_adjust=True)
        except Exception:
            out["hist"] = None
        for attr in ("income_stmt", "balance_sheet", "cashflow", "quarterly_income_stmt", "quarterly_cashflow"):
            try:
                out[attr] = getattr(tk, attr)
            except Exception:
                out[attr] = None
        try:
            out["divs"] = tk.dividends
        except Exception:
            out["divs"] = None
        try:
            out["insiders"] = tk.insider_transactions
        except Exception:
            out["insiders"] = None
    except Exception as e:
        out["error"] = repr(e)[:200]
    return out


def insiders_resumen(ins) -> list:
    """Últimas operaciones de directivos (ventas/compras), máx 5."""
    out = []
    try:
        if ins is None or ins.empty:
            return out
        cols = {c.lower(): c for c in ins.columns}
        col_txt = cols.get("text") or cols.get("transaction")
        col_fecha = cols.get("startdate") or cols.get("start date")
        col_sh = cols.get("shares") or cols.get("shares traded")
        col_val = cols.get("value")
        col_pos = cols.get("position")
        df = ins.head(12)
        for _, row in df.iterrows():
            texto = str(row.get(col_txt, ""))[:110]
            fecha = str(row.get(col_fecha, ""))[:10] if col_fecha else ""
            shares = num(row.get(col_sh)) if col_sh else None
            valor = num(row.get(col_val)) if col_val else None
            pos = str(row.get(col_pos, ""))[:40] if col_pos else ""
            out.append(f"{fecha} · {texto} · {fmill(shares)} acc · {fmill(valor)} $ · {pos}")
    except Exception:
        pass
    return out[:6]


# ----------------------------------------------------------------------------
# Noticias (Google News RSS, ES + EN)
# ----------------------------------------------------------------------------
def noticias_google(nombre: str, ticker: str, n: int = 6) -> list:
    consultas = []
    base = nombres_news(nombre, ticker)
    consultas.append((f"{base} when:21d", "es"))
    consultas.append((f"{base} stock when:21d", "en"))
    vistos, items = set(), []
    for q, idioma in consultas:
        if idioma == "es":
            url = "https://news.google.com/rss/search?q=" + urllib.parse.quote(q) + "&hl=es&gl=ES&ceid=ES:es"
        else:
            url = "https://news.google.com/rss/search?q=" + urllib.parse.quote(q) + "&hl=en-US&gl=US&ceid=US:en"
        try:
            feed = feedparser.parse(url)
            for e in feed.entries[:14]:
                titulo = recorta(e.get("title", ""), 160)
                bajo = titulo.lower()
                if any(x in bajo for x in ("gráfico de acciones", "stock chart", "options chain", " call(", "call (")):
                    continue
                clave = titulo.lower()[:70]
                if clave in vistos:
                    continue
                vistos.add(clave)
                fecha = ""
                try:
                    tt = e.get("published_parsed") or e.get("updated_parsed")
                    if tt:
                        fecha = dt.datetime(*tt[:6]).strftime("%Y-%m-%d")
                except Exception:
                    pass
                fuente = ""
                try:
                    fuente = e.get("source", {}).get("title", "") or ""
                except Exception:
                    pass
                items.append({"fecha": fecha, "titulo": titulo, "fuente": fuente}) 
        except Exception:
            continue
    def clave_fecha(it):
        return it["fecha"] or "0000-00-00"
    items.sort(key=clave_fecha, reverse=True)
    return items[:n]


# ----------------------------------------------------------------------------
# SEC EDGAR (solo empresas con CIK en EE.UU.)
# ----------------------------------------------------------------------------
_CIK_CACHE = None


def _cik_map() -> dict:
    global _CIK_CACHE
    if _CIK_CACHE is not None:
        return _CIK_CACHE
    ruta = os.path.join(DIR_DATOS, "_sec_cik.json")
    try:
        if os.path.exists(ruta) and (time.time() - os.path.getmtime(ruta)) < 30 * 86400:
            with open(ruta, "r", encoding="utf-8") as f:
                _CIK_CACHE = json.load(f)
                return _CIK_CACHE
    except Exception:
        pass
    try:
        import requests
        r = requests.get("https://www.sec.gov/files/company_tickers.json",
                         headers={"User-Agent": SEC_UA}, timeout=30)
        r.raise_for_status()
        datos = r.json()
        mapa = {}
        for _, v in datos.items():
            mapa[str(v.get("ticker", "")).upper()] = str(v.get("cik_str", "")).zfill(10)
        os.makedirs(DIR_DATOS, exist_ok=True)
        with open(ruta, "w", encoding="utf-8") as f:
            json.dump(mapa, f)
        _CIK_CACHE = mapa
        return mapa
    except Exception:
        _CIK_CACHE = {}
        return _CIK_CACHE


def sec_filings(ticker: str) -> list:
    """Últimos filings relevantes vía SEC EDGAR (solo emisores con CIK de EE.UU.)."""
    try:
        mapa = _cik_map()
        cik = mapa.get(ticker.upper().replace(".", "-"))
        if not cik:
            return []
        import requests
        r = requests.get(f"https://data.sec.gov/submissions/CIK{cik}.json",
                         headers={"User-Agent": SEC_UA}, timeout=30)
        r.raise_for_status()
        rec = r.json().get("filings", {}).get("recent", {})
        forms = rec.get("form", [])
        fechas = rec.get("filingDate", [])
        acc = rec.get("accessionNumber", [])
        docs = rec.get("primaryDocument", [])
        interesantes = {"8-K", "10-Q", "10-K", "6-K", "20-F", "S-1", "S-3", "424B5", "8-K/A", "SC 13D", "SC 13G"}
        out = []
        for i, f in enumerate(forms):
            if f in interesantes:
                accs = acc[i].replace("-", "")
                url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accs}/{docs[i]}"
                out.append({"form": f, "fecha": fechas[i], "url": url})
            if len(out) >= 6:
                break
        return out
    except Exception:
        return []


# ----------------------------------------------------------------------------
# Comparables
# ----------------------------------------------------------------------------
def peers_compact(peers: list, cache: dict) -> list:
    out = []
    for p in (peers or []):
        if p in cache:
            out.append(cache[p])
            continue
        fila = {"ticker": p, "nombre": p, "precio": None, "mcap": None, "per": None,
                "per_fwd": None, "ev_ebitda": None, "pb": None, "margen_op": None,
                "margen_neto": None, "div_yield": None, "dn_ebitda": None, "ps": None, "error": None}
        try:
            info = yf.Ticker(p).info or {}
            fila["nombre"] = info.get("shortName") or p
            fila["precio"] = num(info.get("currentPrice"))
            fila["mcap"] = num(info.get("marketCap"))
            _tr = num(info.get("totalRevenue"))
            fila["ps"] = num(info.get("priceToSalesTrailing12Months")) or (fila["mcap"] / _tr if (fila["mcap"] and _tr) else None)
            fila["per"] = num(info.get("trailingPE"))
            fila["per_fwd"] = num(info.get("forwardPE"))
            fila["ev_ebitda"] = num(info.get("enterpriseToEbitda"))
            fila["pb"] = num(info.get("priceToBook"))
            fila["margen_op"] = num(info.get("operatingMargins"))
            fila["margen_neto"] = num(info.get("profitMargins"))
            # márgenes absurdos (empresas sin ingresos) -> N/D
            if fila["margen_op"] is not None and abs(fila["margen_op"]) > 3:
                fila["margen_op"] = None
            if fila["margen_neto"] is not None and abs(fila["margen_neto"]) > 3:
                fila["margen_neto"] = None
            fila["div_yield"] = num(info.get("dividendYield"))
            if fila["div_yield"] and fila["div_yield"] > 1:   # algunos vienen en %
                fila["div_yield"] = fila["div_yield"] / 100
            fila["dn_ebitda"] = None
            fila["moneda"] = info.get("currency")
        except Exception as e:
            fila["error"] = repr(e)[:80]
        cache[p] = fila
        out.append(fila)
        time.sleep(0.15)
    return out


# ----------------------------------------------------------------------------
# PAQUETE DE DATOS (markdown que leen los agentes)
# ----------------------------------------------------------------------------
def _tabla_5y(filas) -> str:
    if not filas:
        return "N/D (sin estados financieros)"
    cab = ["Concepto (moneda de la empresa)"] + [str(f["anio"]) for f in filas]
    def fila(label, clave, fmt=fmill):
        return [label] + [fmt(f.get(clave)) for f in filas]
    filas_md = [
        fila("Ingresos", "ingresos"),
        fila("Margen bruto", "margen_bruto", fpct),
        fila("Margen operativo (EBIT)", "margen_op", fpct),
        fila("Margen neto", "margen_neto", fpct),
        fila("EBIT", "ebit"),
        fila("EBITDA", "ebitda"),
        fila("Beneficio neto", "neto"),
        fila("ROIC (estimado)", "roic", fpct),
        fila("ROE", "roe", fpct),
        fila("Deuda total", "deuda"),
        fila("Caja e inversiones", "caja_inv"),
        fila("Deuda neta", "deuda_neta"),
        fila("Deuda neta / EBITDA", "dn_ebitda", fx),
        fila("Cobertura de intereses (EBIT/int.)", "cobertura_intereses", fx),
        fila("Liquidez (current ratio)", "current_ratio", fx),
        fila("Flujo de caja operativo", "cfo"),
        fila("Capex", "capex"),
        fila("Flujo de caja libre (FCF)", "fcf"),
        fila("Dividendos pagados", "div_pagados"),
        fila("Acciones (millones)", "acciones", lambda x: fnum((num(x) or 0) / 1e6, 1) if num(x) else "N/D"),
        fila("Dilución interanual", "dilucion_yoy", fpct),
    ]
    return md_tabla(cab, filas_md)


def construir_paquete(pos: dict, datos: dict, peers: list, noticias: list, filings: list,
                      contexto: dict, cfg: dict) -> str:
    """Devuelve el paquete de datos en markdown."""
    info = datos.get("info") or {}
    filas = metricas_filas(datos)
    val = M.valoracion_actual(info, filas)
    hist = datos.get("hist")
    tec = M.tecnico(hist) if hist is not None else {}
    hist_m = None
    if hist is not None and not hist.empty:
        hist_m = hist["Close"].resample("ME").last().dropna().to_frame()
    hist_mult = M.multiplos_historicos(filas, hist_m)
    divs = M.dividendos(datos.get("divs"), tec.get("precio") or val.get("precio"), filas)

    L = []
    A = L.append
    A(f"# PAQUETE DE DATOS · {pos['nombre']} ({pos['ticker']})")
    A(f"Generado: {dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} · "
      f"Precio de cierre: {tec.get('fecha_ultimo', 'N/D')} · Fuente mercado: Yahoo Finance vía yfinance · "
      f"Noticias: Google News RSS · Filings: SEC EDGAR")
    A("")
    A("## 0. Identificación y contexto de cartera")
    A(md_tabla(["Campo", "Valor", "Fuente"], [
        ["Nombre", val.get("nombre") or pos["nombre"], "yfinance"],
        ["Ticker (Yahoo)", pos["ticker"], "-"],
        ["Sector / industria", f"{val.get('sector')} / {val.get('industria')}", "yfinance"],
        ["País sede", val.get("pais_sede"), "yfinance"],
        ["Moneda cotización / financiera", f"{val.get('moneda')} / {val.get('moneda_finanzas')}", "yfinance"],
        ["Empleados", fnum(val.get("empleados"), 0), "yfinance"],
        ["Peso en tu cartera", f"{pos['peso_pct']} %", "cartera.json"],
        ["Bucket / especulativa", f"{pos['bucket']} / {'SÍ' if pos['especulativa'] else 'no'}", "cartera.json"],
        ["Límites de tu regla 9", f"máx. {cfg.get('peso_max_posicion_pct', 8)} % por valor · especulativas máx. {cfg.get('peso_max_especulativas_pct', 12)} % en conjunto", "reglas"],
        ["Tu exposición total a este tema", contexto.get("tema_resumen", "N/D"), "cartera.json"],
        ["Otras posiciones solapadas", contexto.get("solapamiento", "N/D"), "cartera.json"],
        ["Tipo de activo", pos.get("tipo", "accion"), "-"],
    ]))
    A("")

    # --- TÉCNICO
    A("## 1. Precio y técnico (regla 8)")
    A(md_tabla(["Métrica", "Valor", "Fuente / nota"], [
        ["Precio último cierre", fnum(tec.get("precio"), 2), f"yfinance ({tec.get('fecha_ultimo', 'N/D')})"],
        ["Media 200 sesiones (SMA200)", fnum(tec.get("sma200"), 2), "calculado sobre cierres diarios 5a"],
        ["Distancia a SMA200", fpct(tec.get("dist_sma200"), 1, True), "calculado"],
        ["Media 50 sesiones (SMA50)", fnum(tec.get("sma50"), 2), "calculado"],
        ["Distancia a SMA50", fpct(tec.get("dist_sma50"), 1, True), "calculado"],
        ["Tendencia (precio vs SMA200 y pendiente)", tec.get("tendencia", "N/D"), "calculado"],
        ["Máximo 52 semanas", fnum(tec.get("high52"), 2), "calculado"],
        ["Distancia al máximo 52s", fpct(tec.get("dist_high52"), 1, True), "calculado"],
        ["Mínimo 52 semanas", fnum(tec.get("low52"), 2), "calculado"],
        ["Distancia al mínimo 52s", fpct(tec.get("dist_low52"), 1, True), "calculado"],
        ["Posición en el rango 52s (0=mín, 1=máx)", fnum(tec.get("rango52_pos"), 2), "calculado"],
        ["RSI(14) diario", fnum(tec.get("rsi14_diario"), 1), "calculado (Wilder)"],
        ["RSI(14) semanal", fnum(tec.get("rsi14_semanal"), 1), "calculado (Wilder)"],
        ["RSI(14) mensual", fnum(tec.get("rsi14_mensual"), 1), "calculado"],
        ["Soportes (mínimos 20/60/120/252 sesiones)", f"{fnum(tec.get('soportes', {}).get('min20'), 2)} / {fnum(tec.get('soportes', {}).get('min60'), 2)} / {fnum(tec.get('soportes', {}).get('min120'), 2)} / {fnum(tec.get('soportes', {}).get('min252'), 2)}", "calculado"],
        ["Rentabilidad 1 mes / 6 meses / 1 año", f"{fpct(tec.get('ret_1m'), 1, True)} / {fpct(tec.get('ret_6m'), 1, True)} / {fpct(tec.get('ret_1y'), 1, True)}", "calculado"],
        ["Volatilidad anualizada (1a)", fpct(tec.get("vol_anual"), 1), "calculado"],
        ["Volumen medio 60 sesiones", fmill(tec.get("vol60")), "yfinance"],
    ]))
    A("")

    # --- VALORACIÓN
    A("## 2. Valoración (regla 2)")
    filas_val = [
        ["Capitalización (market cap)", fmill(val.get("mcap")), "yfinance"],
        ["Valor empresa (EV)", fmill(val.get("ev")), "yfinance / calculado"],
        ["PER trailing (últimos 12m)", fx(val.get("per_trailing")), "yfinance"],
        ["PER forward (estimado analistas)", fx(val.get("per_forward")), "yfinance"],
        ["EV/EBITDA", fx(val.get("ev_ebitda")), "yfinance / calculado"],
        ["EV/EBIT", fx(val.get("ev_ebit")), "calculado"],
        ["EV/Ventas", fx(val.get("ev_ventas")), "yfinance"],
        ["P/FCF (market cap / flujo de caja libre)", fx(val.get("p_fcf")), "calculado"],
        ["Rentabilidad del FCF (FCF yield)", fpct(val.get("fcf_yield")), "calculado"],
        ["Precio / valor contable (P/B)", fx(val.get("pb")), "yfinance"],
        ["P/NAV (solo mineras)", "N/D — requiere NAV por proyecto, no está en Yahoo; revisar informe anual", "-"],
        ["Beta (5 años mensual)", fnum(val.get("beta"), 2), "yfinance"],
        ["Consenso analistas / precio objetivo", f"{val.get('recomendacion', 'N/D')} · {fnum(val.get('n_analistas'), 0)} analistas · objetivo {fnum(val.get('precio_objetivo'), 2)}", "yfinance"],
    ]
    A(md_tabla(["Métrica", "Actual", "Fuente"], filas_val))
    A("")
    per_hist = hist_mult.get("per", {})
    ev_hist = hist_mult.get("ev_ebitda", {})
    per_media, ev_media = M.media(per_hist), M.media(ev_hist)
    A("**Media de 5 años (aproximada con precio medio de cada ejercicio y estados anuales; N/D en años con pérdidas):**")
    per_actual = val.get("per_trailing") or val.get("per_forward")
    per_vs = (per_actual / per_media - 1) if (per_media and per_actual) else None
    ev_vs = (val["ev_ebitda"] / ev_media - 1) if (ev_media and val.get("ev_ebitda")) else None
    A(md_tabla(["Métrica", "Media 5a aprox.", "Actual", "Actual vs media"], [
        ["PER", fx(per_media), fx(per_actual), fpct(per_vs, 0, True)],
        ["EV/EBITDA", fx(ev_media), fx(val.get("ev_ebitda")), fpct(ev_vs, 0, True)],
    ]))
    A(f"Detalle PER por año: " + (", ".join(f"{k}: {fx(v)}" for k, v in per_hist.items()) or "N/D"))
    A(f"Detalle EV/EBITDA por año: " + (", ".join(f"{k}: {fx(v)}" for k, v in ev_hist.items()) or "N/D"))
    A("")

    # --- 5 AÑOS
    A("## 3. Cuenta de resultados y balance — 5 ejercicios (regla 1 y 3)")
    A(_tabla_5y(filas))
    A("")
    if filas:
        u = filas[-1]
        A(f"Notas: ROIC estimado = EBIT × (1 − tasa) / (deuda + patrimonio − caja). "
          f"Tasa usada {fpct(u.get('tasa_impositiva'), 0)}{' (ASUMIDA 21 % por falta de dato)' if u.get('tasa_asumida') else ' (implícita de los estados)'}. "
          f"Vencimientos de deuda: N/D (requiere notas del informe anual).")
    A("")

    # --- DIVIDENDO
    A("## 4. Dividendo (regla 4)")
    ret = RETENCION_PAIS.get(pos.get("pais") or "", "N/D — verificar país de domicilio fiscal y tratado con España")
    if divs.get("paga"):
        ult_fila = filas[-1] if filas else {}
        anios_txt = ", ".join(f"{k}: {fnum(v, 3)}" for k, v in sorted(divs.get("por_anio", {}).items()))
        rec = "; ".join(f"{a}: {fnum(p, 3)}→{fnum(c, 3)}" for a, p, c in divs.get("recortes", [])) or "ninguno detectado"
        A(md_tabla(["Métrica", "Valor", "Fuente"], [
            ["¿Paga dividendo?", "SÍ", "yfinance (histórico de dividendos)"],
            ["DPS últimos 12 meses", fnum(divs.get("dps_12m"), 3), "yfinance"],
            ["Rentabilidad por dividendo actual", fpct(divs.get("yield")), "calculado (DPS 12m / precio)"],
            ["DPS por año", anios_txt or "N/D", "yfinance"],
            ["Recortes detectados (>5 % interanual)", rec, "calculado sobre histórico"],
            ["Años pagando / racha sin recortes", f"{divs.get('anios_pagando')} / {divs.get('racha')}", "calculado"],
            ["Payout sobre beneficio (último año)", fpct(ult_fila.get("payout_eps")), "calculado"],
            ["Payout sobre FCF (último año)", fpct(ult_fila.get("payout_fcf")), "calculado"],
            ["Retención en origen para residente en España", ret, "tabla de tratados (verificar caso concreto)"],
        ]))
    else:
        A("**No paga dividendo** (sin historial de dividendos en Yahoo Finance). Retención en origen: no aplica mientras no pague.")
    A("")

    # --- PRE-BENEFICIO
    caja = num(info.get("totalCash")) or (filas[-1].get("caja_inv") if filas else None)
    cfo_ttm = num(info.get("operatingCashflow")) or (filas[-1].get("cfo") if filas else None)
    burn = -cfo_ttm if (cfo_ttm is not None and cfo_ttm < 0) else None
    autonomia = (caja / burn) if (burn and caja) else None
    gasto_op_q = None
    try:
        qi = datos.get("quarterly_income_stmt")
        if qi is not None and not qi.empty:
            s = M._fila(qi, "Operating Expense", "Total Operating Expenses")
            if s is not None:
                vals = [num(v) for v in s.iloc[:4] if num(v) is not None]
                if vals:
                    gasto_op_q = sum(vals) / len(vals)
    except Exception:
        pass
    es_pre = bool(filas and (filas[-1].get("neto") is not None and filas[-1]["neto"] < 0)
                  and ((num(info.get("totalRevenue")) or 0) < 300e6))
    if es_pre:
        A("## 5. Pre-beneficios (regla 6) — la empresa pierde dinero y factura poco")
        A(md_tabla(["Métrica", "Valor", "Fuente"], [
            ["Caja e inversiones a corto plazo", fmill(caja), "yfinance (último balance)"],
            ["Deuda total", fmill(num(info.get("totalDebt")) or (filas[-1].get("deuda") if filas else None)), "yfinance"],
            ["Flujo de caja operativo (12m)", fmill(cfo_ttm), "yfinance"],
            ["Quema de caja anual (si CFO<0)", fmill(burn), "calculado"],
            ["Quema de caja trimestral", fmill(burn / 4 if burn else None), "calculado"],
            ["Gasto operativo trimestral (media 4 trim.)", fmill(gasto_op_q), "yfinance (estados trimestrales)"],
            ["Años de autonomía (caja / quema anual)", fnum(autonomia, 1), "calculado"],
            ["Ingresos 12m", fmill(num(info.get("totalRevenue"))), "yfinance"],
            ["Acciones en circulación", fmill(num(info.get("sharesOutstanding")) or val.get("acciones")), "yfinance"],
            ["Dilución últimos ejercicios", "ver tabla del punto 3 (fila 'Dilución interanual')", "calculado"],
            ["Hitos, licencias, contratos firmes vs cartas de intención", "N/D en Yahoo — revisar noticias y filings SEC de este paquete", "-"],
        ]))
        A("")
    else:
        A("## 5. Pre-beneficios (regla 6)")
        A("No aplica o no se detecta: la empresa tiene beneficio positivo o ingresos significativos (ver punto 3).")
        A("")

    # --- COMPARABLES
    A("## 6. Comparables (3 competidoras) — regla: comparar con 3 competidoras")
    if peers:
        filas_cmp = []
        for p in peers:
            filas_cmp.append([
                f"{p['nombre'][:28]} ({p['ticker']})",
                fmill(p.get("mcap")),
                fx(p.get("per")), fx(p.get("per_fwd")), fx(p.get("ev_ebitda")), fx(p.get("pb")),
                fpct(p.get("margen_op")), fpct(p.get("margen_neto")), fpct(p.get("div_yield")),
            ])
        filas_cmp.append([
            f"**{pos['nombre']} ({pos['ticker']})**",
            fmill(val.get("mcap")), fx(val.get("per_trailing")), fx(val.get("per_forward")),
            fx(val.get("ev_ebitda")), fx(val.get("pb")),
            fpct(filas[-1].get("margen_op") if filas else None),
            fpct(filas[-1].get("margen_neto") if filas else None),
            fpct(divs.get("yield")) if divs.get("paga") else "0 %",
        ])
        A(md_tabla(["Empresa", "Mcap", "PER", "PER fwd", "EV/EBITDA", "P/B", "Margen op.", "Margen neto", "Div. yield"], filas_cmp))
        A("Fuente: Yahoo Finance vía yfinance, misma fecha de descarga. N/D = sin dato.")
    else:
        A("Sin comparables asignados (ETF, cripto o empresa sin pares claros). N/D.")
    A("")

    # --- DAMODARAN: P/S vs margen neto
    A("## 6b. P/S vs margen neto — método Damodaran (lectura de 3 líneas)")
    dm = M.damodaran_ps(val.get("ps"), val.get("margen_neto_ttm"), peers)
    if peers:
        filas_d = []
        for p in peers:
            psp, mp = p.get("ps"), p.get("margen_neto")
            r = (psp / mp) if (psp and mp and psp > 0 and mp > 0) else None
            filas_d.append([f"{str(p.get('nombre'))[:26]} ({p['ticker']})", fx(psp), fpct(mp), fx(r)])
        filas_d.append([f"**{pos['nombre']} ({pos['ticker']})**", fx(val.get("ps")),
                        fpct(val.get("margen_neto_ttm")), fx(dm.get("ratio"))])
        A(md_tabla(["Empresa", "P/S 12m", "Margen neto 12m", "P/S ÷ margen («PER implícito»)"], filas_d))
        A("Fuente: Yahoo Finance vía yfinance (P/S trailing 12m y margen neto TTM), misma fecha de descarga.")
    if dm.get("veredicto") == "N/D":
        A(f"**Lectura (3 líneas):** N/D — {dm.get('motivo')} (P/S {fx(val.get('ps'))}, margen neto 12m {fpct(val.get('margen_neto_ttm'))}).")
    else:
        A("**Lectura Damodaran (3 líneas):**")
        A(f"1) P/S 12m {fx(val.get('ps'))} ÷ margen neto 12m {fpct(val.get('margen_neto_ttm'))} = {fx(dm['ratio'])} de múltiplo implícito (P/S ÷ margen).")
        A(f"2) Mediana de {dm['n']} comparables del sector: {fx(dm['mediana'])} (rango {fx(dm['min'])}–{fx(dm['max'])} de P/S ÷ margen).")
        A(f"3) El múltiplo implícito está {fpct(dm['dif'], 0, True)} frente a la mediana → **{dm['veredicto']}** (Damodaran: el P/S solo se lee junto al margen; sin ajustar por crecimiento).")
    A("")

    # --- NOTICIAS
    A("## 7. Noticias recientes (agente de noticias — Google News RSS)")
    if noticias:
        for n in noticias:
            A(f"- [{n.get('fecha') or 's/f'}] {n['titulo']}" + (f" — {n['fuente']}" if n.get("fuente") else ""))
    else:
        A("Sin noticias encontradas en los últimos 21 días.")
    A("")
    if filings:
        A("### Filings SEC recientes (fuente: SEC EDGAR)")
        for f in filings:
            A(f"- {f['fecha']} · formulario {f['form']} · {f['url']}")
        A("")

    # --- INSIDERS
    ins = datos.get("insiders")
    ins_txt = insiders_resumen(ins) if ins is not None else []
    A("## 8. Directivos: últimas transacciones (regla 7, ventas de directivos)")
    if ins_txt:
        for t in ins_txt:
            A(f"- {t}")
    else:
        A("N/D (sin transacciones recientes de directivos en Yahoo Finance)")
    A("")

    # --- AVISOS
    A("## 9. Avisos de datos")
    A("- Todos los importes están en la moneda de la empresa salvo que se indique.")
    A("- 'N/D' significa que el dato no existe en las fuentes gratuitas usadas; NO se ha estimado.")
    A("- Las métricas marcadas 'calculado' o 'estimado' son aproximaciones propias a partir de los estados; pueden diferir del dato oficial.")
    A("- La media de 5 años de múltiplos es aproximada (precio medio del año / EPS del ejercicio).")
    if datos.get("error"):
        A(f"- ATENCIÓN, error parcial de descarga: {datos['error']}")
    return "\n".join(L)


def metricas_filas(datos: dict) -> list:
    return M.fundamentales(datos.get("income_stmt"), datos.get("balance_sheet"), datos.get("cashflow"))
