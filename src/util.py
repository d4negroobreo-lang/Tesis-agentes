# -*- coding: utf-8 -*-
"""Utilidades comunes: formato de números en español y helpers."""
import math
from datetime import datetime, timezone


def num(x):
    """Convierte a float o None si no es un número válido."""
    try:
        if x is None:
            return None
        f = float(x)
        if math.isnan(f) or math.isinf(f):
            return None
        return f
    except Exception:
        return None


def div(a, b):
    a, b = num(a), num(b)
    if a is None or b is None or b == 0:
        return None
    return a / b


def fnum(x, dec=1):
    """Número con formato español (1.234,5). None -> N/D."""
    x = num(x)
    if x is None:
        return "N/D"
    s = f"{x:,.{dec}f}"
    return s.replace(",", "@").replace(".", ",").replace("@", ".")


def fmill(x, sufijo=""):
    """Cifra grande en unidades legibles: 3,8 B; 250 M; 12,3 k."""
    x = num(x)
    if x is None:
        return "N/D"
    ax = abs(x)
    if ax >= 1e12:
        return fnum(x / 1e12, 2) + " T" + sufijo
    if ax >= 1e9:
        return fnum(x / 1e9, 2) + " B" + sufijo
    if ax >= 1e6:
        return fnum(x / 1e6, 1) + " M" + sufijo
    if ax >= 1e3:
        return fnum(x / 1e3, 1) + " k" + sufijo
    return fnum(x, 2) + sufijo


def fpct(x, dec=1, signo=False):
    """Fracción (0,123) -> '12,3 %'. None -> N/D."""
    x = num(x)
    if x is None:
        return "N/D"
    s = fnum(x * 100, dec)
    if signo and x > 0:
        s = "+" + s
    return s + " %"


def fx(x, dec=2):
    """Multiplicador tipo PER: '23,4x'."""
    x = num(x)
    if x is None:
        return "N/D"
    return fnum(x, dec) + "x"


def hoy_utc():
    return datetime.now(timezone.utc)


def fecha_iso(dt=None):
    return (dt or hoy_utc()).strftime("%Y-%m-%d")


def hora_iso(dt=None):
    return (dt or hoy_utc()).strftime("%Y-%m-%d %H:%M UTC")


def md_tabla(cabecera, filas):
    """Construye una tabla markdown."""
    out = ["| " + " | ".join(cabecera) + " |",
           "|" + "|".join(["---"] * len(cabecera)) + "|"]
    for f in filas:
        out.append("| " + " | ".join("" if c is None else str(c) for c in f) + " |")
    return "\n".join(out)


def recorta(txt, n=180):
    txt = " ".join(str(txt or "").split())
    return txt if len(txt) <= n else txt[: n - 1] + "…"
