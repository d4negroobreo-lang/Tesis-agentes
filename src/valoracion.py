# -*- coding: utf-8 -*-
"""Valor razonable por descuento de flujos (FCF): 5 años + valor terminal.
Es una proyección del modelo, no un precio objetivo de mercado."""
from motor import MINERAS, _cagr

# escenario: (tasa de descuento, factor sobre crecimiento, crecimiento terminal, precio materia prima)
ESC = {"pesimista": (.12, .5, .015, -.20), "base": (.10, 1.0, .02, 0.0), "optimista": (.09, 1.3, .025, .15)}


def _dcf(fcf, g, r, gt):
    total, f = 0.0, fcf
    for a in range(1, 6):
        f *= 1 + g
        total += f / (1 + r) ** a
    return total + f * (1 + gt) / (r - gt) / (1 + r) ** 5


def valor_razonable(ticker, val, filas, precio):
    def nd(motivo):
        return {"motivo": motivo}
    if val.get("moneda") != val.get("moneda_finanzas"):
        return nd("cotización y cuentas en monedas distintas")
    serie = [f["fcf"] for f in filas if f.get("fcf") is not None]
    acciones, ult = val.get("acciones"), filas[-1] if filas else {}
    if len(serie) < 3 or not acciones or not precio or ult.get("deuda_neta") is None:
        return nd("faltan FCF de 3 años, acciones, precio o deuda")
    ciclica = ticker in MINERAS
    g = _cagr(filas, "ingresos", 3)
    if not ciclica and g is None:
        return nd("sin crecimiento histórico")
    media = sum(serie) / len(serie)
    base = serie[-1] if (not ciclica and g > .15) else media
    if base <= 0:
        return nd("FCF normalizado negativo: un DCF no sirve aquí")
    g = .02 if ciclica else max(0.0, min(g, .20))
    ingresos = [f["ingresos"] for f in filas if f.get("ingresos")]
    if ciclica and not ingresos:
        return nd("sin ingresos para el escenario de materias primas")
    res = {}
    for nombre, (r, k, gt, dp) in ESC.items():
        fcf = base + (dp * sum(ingresos) / len(ingresos) * .75 if ciclica else 0)
        v = (_dcf(max(fcf, 0), g * k, r, gt) - ult["deuda_neta"] - (ult.get("minoritarios") or 0)) / acciones
        res[nombre] = round(max(v, 0), 2)
    if res["base"] <= 0:
        return nd("la deuda supera el valor de los flujos")
    ratio = precio / res["base"]
    zona = ("evitar nuevas compras" if ratio > 1 else "vigilancia" if ratio > .9
            else "posible entrada" if ratio >= .75 else "oportunidad potencial")
    res.update(ratio=ratio, margen=1 - ratio, zona=zona,
               valor_5a=round(res["base"] * 1.10 ** 5, 2),
               anual=(res["base"] * 1.10 ** 5 / precio) ** .2 - 1,
               hipotesis=(f"FCF base {base/1e9:.2f} mil M, crecimiento {g:.0%}, descuento 9-12 %, terminal 1,5-2,5 %"
                          + (", materia prima -20/0/+15 % con 25 % de impuestos" if ciclica else "")))
    return res
