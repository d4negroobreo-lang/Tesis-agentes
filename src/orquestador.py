# -*- coding: utf-8 -*-
"""Orquestador: recoge datos → agentes IA (opcional) → informes + dashboard.

Uso:
    python src/orquestador.py                # cartera completa
    python src/orquestador.py --solo OKLO,NNE
    python src/orquestador.py --sin-ia       # solo datos (sin gastar cuota de IA)
"""
import os
import sys
import json
import time
import argparse
from datetime import datetime, timezone

# permitir importar los módulos hermanos cuando se ejecuta como script
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from util import num, hoy_utc
import universo as U
import recolector as R
import metricas as M
import prompts as P
from llm import LLM
import informe as I
import motor as MO

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR_DATOS = os.path.join(RAIZ, "datos")
DIR_INFORMES = os.path.join(RAIZ, "informes")
DIR_DOCS = os.path.join(RAIZ, "docs")

PALABRAS_ALERTA = {
    "alta": ["dilut", "offering", "placement", "shelf", "bankrupt", "going concern", "fraud", "short seller",
             "investigat", "probe", "subpoena", "class action", "delisting", "hack", "exploit", "breach",
             "guidance cut", "cuts guidance", "recorta previsiones", "recorte de guías", "concurso de acreedores"],
    "media": ["demanda", "lawsuit", "multa", "fine", "sanction", "sanción", "renuncia", "resign", "layoff",
              "despide", "huelga", "strike", "accident", "incidente", "downgrade", "rebaja", "halt", "recall",
              "ampliación de capital", "emisión", "colocación", "desplome", "crash", "warning"],
}


def nombre_archivo(ticker: str) -> str:
    return ticker.replace(".", "_").replace("-", "_")


def _norm_sentencia(s):
    """Normaliza la sentencia del juez (evita erratas del modelo)."""
    s = (s or "").upper()
    if "COMPR" in s:
        return "COMPRAR"
    if "DESCART" in s or "DESCAR" in s:
        return "DESCARTAR"
    if "ESPER" in s:
        return "ESPERAR"
    return None


def cargar_estado():
    ruta = os.path.join(DIR_DATOS, "estado.json")
    try:
        with open(ruta, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def guardar_json(ruta, obj):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def filtrar_alertas(noticias_por_ticker):
    """Heurística gratuita (sin IA) de titulares con palabras de riesgo."""
    out = []
    for ticker, noticias in noticias_por_ticker.items():
        for n in noticias:
            t = (n.get("titulo") or "").lower()
            gravedad = None
            for g, palabras in PALABRAS_ALERTA.items():
                if any(p in t for p in palabras):
                    gravedad = "alta" if g == "alta" else (gravedad or "media")
            if gravedad:
                out.append({"ticker": ticker, "titular": n.get("titulo", ""),
                            "fecha": n.get("fecha", ""), "gravedad": gravedad,
                            "por_que": "titular con palabra de riesgo (filtro automático)"})
    return out[:20]


def procesar_posicion(pos, cartera, cfg, llm, peers_cache, repo, fecha_hora, motor):
    """Analiza una posición. Devuelve (fila_resumen, noticias) o lanza excepción."""
    T = pos["ticker"]
    datos = R.bajar_ticker(T)
    ctx = U.contexto_cartera(cartera, pos)
    noticias = R.noticias_google(pos["nombre"], T, cfg.get("noticias_por_empresa", 6)) if pos.get("tipo") != "sin_desglose" else []
    filings = R.sec_filings(T) if (cfg.get("incluir_sec_edgar", True) and (pos.get("pais") == "US")) else []
    peers = R.peers_compact(pos.get("peers") or [], peers_cache)

    paquete = R.construir_paquete(pos, datos, peers, noticias or [], filings, ctx, cfg)
    I.escribir(os.path.join(DIR_DATOS, nombre_archivo(T) + ".md"), paquete)

    filas = R.metricas_filas(datos)
    val = M.valoracion_actual(datos.get("info") or {}, filas)
    tec = M.tecnico(datos.get("hist")) if datos.get("hist") is not None else {}
    divs = M.dividendos(datos.get("divs"), tec.get("precio") or val.get("precio"), filas)
    dm = M.damodaran_ps(val.get("ps"), val.get("margen_neto_ttm"), peers)

    panel = juez = None
    if llm.disponible():
        panel = llm.generar_json(P.SYSTEM, P.prompt_panel(pos, ctx, paquete),
                                 max_tokens=cfg.get("max_tokens_panel", 6000))
        if panel:
            juez = llm.generar_json(P.SYSTEM, P.prompt_juez(pos, ctx, paquete, panel),
                                    max_tokens=cfg.get("max_tokens_juez", 4000))
        if panel:
            guardar_json(os.path.join(DIR_DATOS, nombre_archivo(T) + ".panel.json"), panel)
        if juez:
            guardar_json(os.path.join(DIR_DATOS, nombre_archivo(T) + ".juez.json"), juez)

    archivo_informe = nombre_archivo(T) + ".md"
    enlace = (f"https://github.com/{repo}/blob/main/informes/{archivo_informe}"
              if repo else f"../informes/{archivo_informe}")
    meta = {"fecha_hora": fecha_hora, "motor": motor,
            "fecha_cierre": tec.get("fecha_ultimo", "N/D")}
    md = I.informe_ticker(pos, ctx, paquete, panel, juez, noticias, filings, meta)
    I.escribir(os.path.join(DIR_INFORMES, archivo_informe), md)

    fila = {
        "ticker": T, "nombre": pos["nombre"], "peso": pos.get("peso_pct") or 0,
        "precio": tec.get("precio") or val.get("precio"),
        "rango52_pos": tec.get("rango52_pos"),
        "per_trailing": val.get("per_trailing") or val.get("per_forward"),
        "ev_ebitda": val.get("ev_ebitda"),
        "fcf_yield": val.get("fcf_yield"),
        "dn_ebitda": val.get("dn_ebitda"),
        "div_yield": divs.get("yield") if divs.get("paga") else 0.0,
        "rsi_sem": tec.get("rsi14_semanal"),
        "dist_sma200": tec.get("dist_sma200"),
        "sentencia": _norm_sentencia((juez or {}).get("sentencia")) if juez else None,
        "damodaran": dm.get("veredicto"),
        "enlace": enlace,
        "tema": ctx.get("tema"),
        "fecha": fecha_hora,
        "fecha_cierre": tec.get("fecha_ultimo"),
        "error": datos.get("error"),
    }
    if pos.get("tipo") == "accion":
        fila.update(MO.puntuar(T, val, R.metricas_filas(datos), tec))
    fila["entradas"] = MO.entradas(datos.get("hist"))
    fila["macd"] = MO.macd_semanal(datos.get("hist"))
    return fila, noticias or []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--solo", default="", help="tickers separados por comas (p. ej. OKLO,NNE)")
    ap.add_argument("--sin-ia", action="store_true", help="no llamar a la IA (modo datos)")
    ap.add_argument("--max", type=int, default=0, help="máximo de tickers a procesar")
    args = ap.parse_args()

    cfg = U.cargar_config()
    cartera = U.cargar_cartera()
    posiciones = [p for p in cartera.get("posiciones", []) if p.get("ticker")]

    if args.solo:
        queridos = {t.strip().upper() for t in args.solo.split(",") if t.strip()}
        posiciones = [p for p in posiciones
                      if p["ticker"].upper() in queridos or nombre_archivo(p["ticker"].upper()) in {nombre_archivo(q) for q in queridos}]

    evaluacion = cartera.get("evaluacion", [])
    if args.solo:
        evaluacion = [p for p in evaluacion if p["ticker"].upper() in queridos]

    # rotación opcional (mitad de tickers por ejecución, alternando mañana/tarde)
    if cfg.get("modo_rotacion") and cfg.get("tickers_por_ejecucion", 0) > 0:
        slot = 0 if datetime.now(timezone.utc).hour < 13 else 1
        posiciones = [p for i, p in enumerate(posiciones) if i % 2 == slot]

    if args.max > 0:
        posiciones = posiciones[: args.max]

    llm = LLM(cfg)
    if args.sin_ia:
        llm.provider = "ninguno"
    motor = {"gemini": f"Google Gemini ({cfg.get('modelos_gemini', [''])[0]}) gratis",
             "groq": f"Groq ({cfg.get('modelos_groq', [''])[0]}) gratis",
             "ninguno": "modo datos (sin IA)"}[llm.provider]
    fecha_hora = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    print(f"== Tesis diaria · {fecha_hora} · motor: {motor} · {len(posiciones)} posiciones ==")

    estado = cargar_estado()
    peers_cache = {}
    noticias_por_ticker = {}
    nuevos = 0
    fechas_cierre = []
    repo = os.environ.get("GITHUB_REPOSITORY", "")

    for i, pos in enumerate(posiciones, 1):
        T = pos["ticker"]
        print(f"[{i}/{len(posiciones)}] {pos['nombre']} ({T})…", flush=True)
        try:
            fila, noticias = procesar_posicion(pos, cartera, cfg, llm, peers_cache, repo, fecha_hora, motor)
            noticias_por_ticker[T] = noticias
            estado[T] = fila
            nuevos += 1
            if fila.get("fecha_cierre"):
                fechas_cierre.append(fila["fecha_cierre"])
        except Exception as e:
            print(f"   ERROR en {T}: {e!r}", flush=True)
            err = dict(estado.get(T) or {"ticker": T, "nombre": pos["nombre"]})
            err["error"] = repr(e)[:200]
            err["fecha"] = fecha_hora
            estado[T] = err
        time.sleep(0.2)

    # ---------------- en evaluación: solo datos, sin IA, puntuación ni decisión
    sin_ia = LLM(cfg)
    sin_ia.provider = "ninguno"
    for pos in evaluacion:
        T = pos["ticker"]
        try:
            fila, _ = procesar_posicion(pos, cartera, cfg, sin_ia, peers_cache, repo, fecha_hora, "modo datos")
            estado[T] = fila
            if fila.get("fecha_cierre"):
                fechas_cierre.append(fila["fecha_cierre"])
        except Exception as e:
            print(f"   ERROR en {T}: {e!r}", flush=True)
            estado[T] = dict(estado.get(T) or {"ticker": T}, error=repr(e)[:200])

    # ---------------- radar de noticias
    alertas_heur = filtrar_alertas(noticias_por_ticker)
    radar = alertas_heur
    if llm.disponible() and alertas_heur:
        plano = [{"ticker": t, **n} for t, ns in noticias_por_ticker.items() for n in ns]
        r = llm.generar_json(P.SYSTEM, P.prompt_radar(plano), max_tokens=2500)
        if isinstance(r, dict) and isinstance(r.get("alertas"), list):
            radar = r["alertas"]
    if posiciones:
        guardar_json(os.path.join(DIR_DATOS, "radar.json"), radar)
    else:  # solo evaluación: conservar el radar anterior
        try:
            with open(os.path.join(DIR_DATOS, "radar.json"), encoding="utf-8") as f:
                radar = json.load(f)
        except FileNotFoundError:
            pass
    guardar_json(os.path.join(DIR_DATOS, "estado.json"), estado)

    # ---------------- resumen + dashboard (con estado acumulado)
    filas_dash = []
    for p in cartera.get("posiciones", []):
        T = p.get("ticker")
        if not T:
            continue
        e = dict(estado.get(T) or {"ticker": T, "nombre": p["nombre"]})
        e["peso"] = p.get("peso_pct") or 0      # pesos siempre al día desde cartera.json
        e["nombre"] = p["nombre"]
        tema = next((k for k, v in U.TEMAS.items() if T in v), None)
        e["tema"] = tema
        e["peso_tema"] = sum(x.get("peso_pct") or 0 for x in cartera["posiciones"] if x.get("ticker") in U.TEMAS.get(tema, []))
        try:
            with open(os.path.join(DIR_DATOS, nombre_archivo(T) + ".juez.json"), encoding="utf-8") as f:
                juez = json.load(f)
        except Exception:
            juez = None
        filas_dash.append(MO.decidir(e, cartera, juez))

    ruta_h = os.path.join(DIR_DATOS, "historial.json")
    try:
        with open(ruta_h, encoding="utf-8") as f:
            previo = json.load(f)
    except FileNotFoundError:
        previo = {}
    guardar_json(ruta_h, MO.historial(previo, filas_dash, fecha_hora[:10]))

    meta = {"fecha_hora": fecha_hora, "motor": motor,
            "fecha_cierre": max(fechas_cierre) if fechas_cierre else "N/D"}
    meta["evaluacion"] = [dict(estado.get(p["ticker"]) or {"ticker": p["ticker"]}, nombre=p["nombre"])
                          for p in cartera.get("evaluacion", [])]
    I.escribir(os.path.join(DIR_INFORMES, "RESUMEN.md"), I.resumen_md(cartera, filas_dash, radar, meta))
    I.escribir(os.path.join(DIR_DOCS, "index.html"), I.dashboard_html(filas_dash, radar, meta, cartera))

    con_sent = sum(1 for f in filas_dash if f.get("sentencia"))
    print(f"== Hecho: {nuevos} informes actualizados · {con_sent} con veredicto IA · "
          f"{len(radar)} alertas de noticias · llamadas IA: {llm.uso['llamadas']} (errores {llm.uso['errores']}) ==")


if __name__ == "__main__":
    main()
