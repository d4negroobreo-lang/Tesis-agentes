# -*- coding: utf-8 -*-
"""Universo: carga de cartera.json, temas/solapamientos, retención por país y nombres para noticias."""
import os
import json

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Retención en origen para un residente fiscal en España (orientativa; verificar siempre)
RETENCION_PAIS = {
    "US": "EE.UU.: 15 % con W-8BEN (30 % sin él). Convenio España-EE.UU. (fuente: IRS/AEAT; verificar)",
    "ES": "España: 19 % (retención española; fuente: AEAT)",
    "GB": "Reino Unido: 0 % (HMRC no retiene en origen)",
    "IE": "Irlanda (ETF/ETC UCITS): 0 % para no residentes; ojo: dentro del fondo los dividendos de EE.UU. sufren ~15 % (fuente: proveedor del ETF)",
    "CA": "Canadá: 15 % con convenio España-Canadá (25 % sin; fuente: CRA)",
    "KZ": "Kazajistán: N/D — retención doméstica ~15 %, convenio España-Kazajistán 10 %; GDR en Londres puede añadir capas. Verificar",
    "LU": "Luxemburgo (ETF): 0 % en origen para no residentes",
}

# Temas para la regla 9 (solapamiento): agrupa posiciones que se mueven juntas
TEMAS = {
    "Nuclear / SMR / uranio": ["OKLO", "NNE", "BWXT", "KAP.L", "UUUU"],
    "Cobre": ["FCX", "RIO", "IVN.TO"],
    "Oro y plata": ["NEM", "HL", "IGLN.L"],
    "Eléctricas + IA (USA)": ["VST", "ORCL", "IREN", "NVDA"],
    "Cripto": ["VBTC.DE", "LINK-USD", "ETH-USD"],
    "Tierras raras": ["REMX", "MP", "USAR", "VVMX.DE"],
    "Petróleo y gas": ["REP.MC"],
    "Defensa / España": ["IDA.DE"],
    "Textil / value España": ["B02.F"],
}

NOMBRES_NOTICIAS = {
    "IGLN.L": "iShares Physical Gold ETC",
    "VBTC.DE": "VanEck Bitcoin ETN",
    "VVMX.DE": "VanEck Rare Earth ETF",
    "LINK-USD": "Chainlink crypto",
    "ETH-USD": "Ethereum crypto",
    "B02.F": "Nueva Expresión Textil",
    "KAP.L": "Kazatomprom",
    "IVN.TO": "Ivanhoe Mines",
    "IDA.DE": "Indra Sistemas",
    "REP.MC": "Repsol",
    "USAR": "USA Rare Earth",
    "UUUU": "Energy Fuels",
    "MP": "MP Materials",
    "HL": "Hecla Mining",
    "NEM": "Newmont",
    "FCX": "Freeport-McMoRan",
    "OKLO": "Oklo",
    "NNE": "Nano Nuclear Energy",
    "BWXT": "BWX Technologies",
    "VST": "Vistra Energy",
    "ORCL": "Oracle",
    "NVDA": "Nvidia",
    "RIO": "Rio Tinto",
    "IREN": "IREN Limited",
    "REMX": "REMX rare earth ETF",
}


def cargar_cartera(ruta=None):
    ruta = ruta or os.path.join(RAIZ, "cartera.json")
    with open(ruta, "r", encoding="utf-8") as f:
        return json.load(f)


def cargar_config(ruta=None):
    ruta = ruta or os.path.join(RAIZ, "config.json")
    try:
        with open(ruta, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def nombres_news(nombre: str, ticker: str) -> str:
    if ticker in NOMBRES_NOTICIAS:
        return NOMBRES_NOTICIAS[ticker]
    base = ticker.split(".")[0].replace("-USD", "")
    return f"{nombre} {base}"


def contexto_cartera(cartera: dict, pos: dict) -> dict:
    """Peso, límites, tema y solapamiento para la sección 9."""
    posiciones = cartera.get("posiciones", [])
    limites = cartera.get("limites", {})
    peso = pos.get("peso_pct") or 0
    max_pos = limites.get("peso_max_posicion_pct", 8.0)
    max_esp = limites.get("peso_max_especulativas_pct", 12.0)
    from motor import LIMITES, GROWTH
    max_pos = LIMITES["especulativa" if pos.get("especulativa") else "growth" if pos.get("ticker") in GROWTH else "consolidada"]

    tema_nombre, tema_miembros, tema_total = None, [], 0.0
    for t, tickers in TEMAS.items():
        if pos.get("ticker") in tickers:
            tema_nombre = t
            for p in posiciones:
                if p.get("ticker") in tickers:
                    tema_miembros.append(f"{p['nombre']} {p['peso_pct']} %")
                    tema_total += p.get("peso_pct") or 0
            break

    especulativas = sum(p.get("peso_pct") or 0 for p in posiciones if p.get("especulativa"))
    solapados = [m for m in tema_miembros if not m.startswith(pos["nombre"][:12])] if len(tema_miembros) > 1 else []

    resumen_tema = f"tema '{tema_nombre}': {tema_total:.2f} % entre {len(tema_miembros)} posiciones" if tema_nombre else "N/D"
    return {
        "peso": peso,
        "max_pos": max_pos,
        "excede_limite": peso > max_pos,
        "exceso_pp": round(peso - max_pos, 2) if peso > max_pos else 0,
        "especulativa": bool(pos.get("especulativa")),
        "total_especulativas": especulativas,
        "excede_especulativas": especulativas > max_esp,
        "max_especulativas": max_esp,
        "tema": tema_nombre,
        "tema_total": round(tema_total, 2),
        "tema_miembros": tema_miembros,
        "tema_resumen": resumen_tema,
        "solapamiento": ", ".join(solapados) if solapados else "ninguno dentro de su tema",
    }
