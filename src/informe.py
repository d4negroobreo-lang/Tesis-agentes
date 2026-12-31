# -*- coding: utf-8 -*-
"""Generación de informes: markdown por empresa, resumen global y dashboard HTML."""
import os
import html
import json
from datetime import datetime, timezone

from util import fmill, fnum, fpct, fx
import motor as MO

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR_INFORMES = os.path.join(RAIZ, "informes")
DIR_DOCS = os.path.join(RAIZ, "docs")

DISCLAIMER = ("Análisis automatizado con datos públicos gratuitos y un modelo de IA. "
              "Puede contener errores u omisiones. No es asesoramiento financiero personalizado.")


def _bloque(v, por_defecto="N/D"):
    if v is None:
        return por_defecto
    if isinstance(v, (list, tuple)):
        return "\n".join(f"- {str(x).strip()}" for x in v) if v else por_defecto
    return str(v).strip()


def informe_ticker(pos, ctx, paquete, panel, juez, noticias, filings, meta) -> str:
    """Devuelve el markdown completo del informe de una empresa."""
    T = pos["ticker"]
    L = []
    A = L.append
    A(f"# {pos['nombre']} ({T}) — Informe de tesis")
    A(f"*Generado: {meta['fecha_hora']} · Motor IA: {meta.get('motor', 'modo datos (sin IA)')} · "
      f"Datos: Yahoo Finance (cierre {meta.get('fecha_cierre', 'N/D')}), Google News RSS, SEC EDGAR*")
    A("")
    if juez:
        A("## ⚖️ Veredicto")
        A(f"### {str(juez.get('sentencia', 'N/D')).upper()}")
        pe = juez.get("precio_entrada") or {}
        if isinstance(pe, dict):
            pe_txt = f"**{pe.get('rango', 'N/D')}** — método: {pe.get('metodo', 'N/D')} · margen de seguridad: {pe.get('margen_seguridad', 'N/D')}"
        else:
            pe_txt = str(pe)
        A(f"- **Precio de entrada razonado:** {pe_txt}")
        A(f"- **Confianza:** {juez.get('confianza', 'N/D')} · **Veredicto tras el ataque del Red Team:** {juez.get('veredicto_tras_ataque', 'N/D')}")
        A("")
        A("### 🔨 Red Team — intentos de tumbar la tesis")
        for a in (juez.get("red_team") or []):
            if isinstance(a, dict):
                A(f"- **{a.get('ataque', '')}** — {a.get('evidencia', '')}")
            else:
                A(f"- {a}")
        A("")
        A("### 🚫 3 argumentos en contra")
        for i, a in enumerate(juez.get("tres_argumentos_en_contra") or [], 1):
            A(f"{i}. {a}")
        A("")
        A(f"### 💥 Hecho que invalida la tesis\n{juez.get('hecho_que_invalida_la_tesis', 'N/D')}")
        A("")
        A(f"### 🔄 Qué cambiaría el veredicto\n{juez.get('que_cambiaria_el_veredicto', 'N/D')}")
        A("")
    else:
        A("## ⚖️ Veredicto")
        A("**Pendiente de análisis IA** (modo datos). Añade una clave gratuita de Gemini o Groq (GUIA, paso 4) "
          "y relanza el workflow. Mientras tanto, el paquete de datos completo está al final de este informe.")
        A("")

    if panel and isinstance(panel.get("secciones"), dict):
        sec = panel["secciones"]
        titulos = [
            ("1_negocio", "1. Negocio"),
            ("2_valoracion", "2. Valoración"),
            ("3_balance_caja", "3. Balance y caja"),
            ("4_dividendo", "4. Dividendo"),
            ("5_sector_minerias_petroleo", "5. Mineras y petróleo"),
            ("6_prebeneficios", "6. Pre-beneficios (Oklo, NNE y similares)"),
            ("7_riesgos", "7. Riesgos"),
            ("8_tecnico", "8. Técnico (solo momento de entrada)"),
            ("9_cartera", "9. Mi cartera"),
            ("10_noticias", "10. Noticias"),
            ("11_damodaran", "11. Damodaran: P/S vs margen neto (3 líneas)"),
        ]
        for clave, titulo in titulos:
            A(f"## {titulo}")
            A(str(sec.get(clave, "N/D")).strip())
            A("")
        if panel.get("tesis_alcista"):
            A("## 🐂 Tesis alcista del panel (para que el Red Team la tumbe)")
            A(_bloque(panel.get("tesis_alcista")))
            A("")
        if panel.get("datos_que_faltan"):
            A("## ❓ Datos que faltan")
            A(_bloque(panel.get("datos_que_faltan")))
            A("")
    else:
        A("## 1-10. Secciones de análisis")
        A("*Sin análisis IA en esta ejecución (modo datos).*")
        A("")

    A("---")
    A(f"*{DISCLAIMER}*")
    A("")
    A("<details>")
    A("<summary><b>Paquete de datos completo (fuentes y fechas)</b></summary>")
    A("")
    A(paquete)
    A("")
    A("</details>")
    return "\n".join(L)


# --------------------------------------------------------------------------
def resumen_md(cartera, filas, radar, meta) -> str:
    L = []
    A = L.append
    A("# Resumen de cartera — " + meta["fecha_hora"])
    A("")
    A(f"*Motor IA: {meta.get('motor', 'modo datos')} · Cierre de mercado: {meta.get('fecha_cierre', 'N/D')} · "
      f"Posiciones analizadas: {len(filas)} · {DISCLAIMER}*")
    A("")
    A("## Tabla")
    cab = ["Ticker", "Nombre", "Peso %", "Precio", "POS 52s", "PER", "EV/EBITDA", "FCF yield",
           "DN/EBITDA", "Div %", "RSI sem", "vs SMA200", "Veredicto", "Damod. (P/S vs margen)"]
    tm = []
    for f in filas:
        tm.append([
            f["ticker"], str(f.get("nombre", ""))[:22], fnum(f.get("peso"), 2), fnum(f.get("precio"), 2),
            fnum(f.get("rango52_pos"), 2), fx(f.get("per_trailing")), fx(f.get("ev_ebitda")),
            fpct(f.get("fcf_yield")), fx(f.get("dn_ebitda")), fpct(f.get("div_yield")),
            fnum(f.get("rsi_sem"), 0), fpct(f.get("dist_sma200"), 0, True),
            (f.get("sentencia") or "—"), (f.get("damodaran") or "—"),
        ])
    A("| " + " | ".join(cab) + " |")
    A("|" + "|".join(["---"] * len(cab)) + "|")
    for r in tm:
        A("| " + " | ".join(str(c) for c in r) + " |")
    A("")
    A("Leyenda: POS 52s = posición en el rango de 52 semanas (0 = mínimo, 1 = máximo). "
      "Veredicto = sentencia del Juez IA (— si no hubo análisis IA).")
    A("")
    A("## Decisiones de la semana")
    for f in filas:
        if f.get("decision"):
            antes = f" (antes: {f['antes']})" if f.get("antes") else ""
            A(f"- **{f['ticker']}**: {f['decision']}{antes}. {'; '.join(f.get('motivos') or [])}")
    if not any(f.get("decision") == "AUMENTAR" for f in filas):
        A("")
        A("**NO HAY OPORTUNIDADES QUE CUMPLAN LOS CRITERIOS**")
    A("")
    # Chequeos de reglas
    lim = cartera.get("limites", {})
    A("## Chequeos de tus reglas (sección 9)")
    for f in filas:
        if f["peso"] > MO.tope(f["ticker"], cartera):
            A(f"- ⚠️ **{f['ticker']} pesa {fnum(f['peso'], 2)} %** — supera tu tope del {MO.tope(f['ticker'], cartera):g} % en {fnum(f['peso'] - MO.tope(f['ticker'], cartera), 2)} pp")
    esp = sum(p.get("peso_pct") or 0 for p in cartera.get("posiciones", []) if p.get("especulativa"))
    lim_esp = lim.get("peso_max_especulativas_pct", 12.0)
    if esp > lim_esp:
        A(f"- ⚠️ **Especulativas (bucket Churrascos): {fnum(esp, 2)} %** — superan tu tope conjunto del {lim_esp} % en {fnum(esp - lim_esp, 2)} pp")
    else:
        A(f"- ✔️ Especulativas: {fnum(esp, 2)} % (tope {lim_esp} %)")
    A("")
    if radar:
        A("## 🚨 Radar de noticias (alertas)")
        for a in radar:
            A(f"- **{a.get('ticker', '?')}** · {a.get('gravedad', '')} · [{a.get('fecha', '')}] {a.get('titular', '')} — *{a.get('por_que', '')}*")
        A("")
    A("Los informes completos por empresa están en `informes/<TICKER>.md` y el panel visual en `docs/index.html`.")
    return "\n".join(L)


# --------------------------------------------------------------------------
def dashboard_html(filas, radar, meta, cartera) -> str:
    def esc(s):
        return html.escape(str(s if s is not None else ""))

    lim = cartera.get("limites", {})
    n_comp = sum(1 for f in filas if (f.get("sentencia") or "").upper() == "COMPRAR")
    n_esp = sum(1 for f in filas if (f.get("sentencia") or "").upper() == "ESPERAR")
    n_des = sum(1 for f in filas if (f.get("sentencia") or "").upper() == "DESCARTAR")

    avisos = []
    for f in filas:
        if f["peso"] > MO.tope(f["ticker"], cartera):
            avisos.append(f"⚠️ {f['ticker']} pesa {fnum(f['peso'], 2)} % — supera su tope ({MO.tope(f['ticker'], cartera):g} %)")
    esp = sum(p.get("peso_pct") or 0 for p in cartera.get("posiciones", []) if p.get("especulativa"))
    if esp > lim.get("peso_max_especulativas_pct", 12.0):
        avisos.append(f"⚠️ Especulativas: {fnum(esp, 2)} % — supera el tope conjunto ({lim.get('peso_max_especulativas_pct', 12)} %)")
    temas = {}
    for f in filas:
        if f.get("tema"):
            temas[f["tema"]] = temas.get(f["tema"], 0) + (f.get("peso") or 0)

    def badge(s):
        s = (s or "").upper()
        col = {"COMPRAR": "#16a34a", "ESPERAR": "#d97706", "DESCARTAR": "#dc2626"}.get(s, "#475569")
        return f'<span class="badge" style="background:{col}">{esc(s or "—")}</span>'

    def badge_dm(s):
        s = (s or "").upper()
        col = {"BARATA": "#16a34a", "CARA": "#dc2626", "EN SU PRECIO": "#d97706"}.get(s, "#475569")
        etq = {"EN SU PRECIO": "EN PRECIO"}.get(s, s or "—")
        return f'<span class="badge" style="background:{col}" title="Damodaran: P/S 12m vs margen neto 12m frente a 5 comparables">{esc(etq)}</span>'

    top = sorted((f for f in filas if f.get("decision") == "AUMENTAR"), key=lambda f: -f["score"])[:5]
    opor = "".join(f"<li><b>{esc(f['ticker'])}</b> · {f['score']}/100 · margen hasta el tope: {fnum(f['margen_pp'], 2)} pp</li>"
                   for f in top) or "<li><b>NO HAY OPORTUNIDADES QUE CUMPLAN LOS CRITERIOS</b></li>"
    fichas = ""
    for f in sorted(filas, key=lambda x: -(x.get("peso") or 0)):
        e = f.get("entradas")
        ent = (" / ".join(fnum(x, 2) for x in e["niveles"]) + f" (40/30/30) · revisar tesis bajo {fnum(e['revision'], 2)}") if e else "N/D"
        fichas += (f"<details><summary><b>{esc(f['ticker'])}</b> · {esc(f.get('decision'))} · {esc(f.get('score') if f.get('score') is not None else 'N/D')}</summary>"
                   f"<p>{esc('; '.join(f.get('motivos') or []))}</p><p>MACD semanal: {esc(f.get('macd') or 'N/D')}</p><p>Entradas técnicas (ATR, no es valor razonable): {ent}</p>"
                   f"<p>Qué cambiaría el veredicto: {esc(f.get('cambiaria'))}</p></details>")
    for p in cartera.get("posiciones", []):
        if not p.get("ticker"):
            fichas += (f"<details><summary><b>{esc(p['nombre'])}</b> · {fnum(p.get('peso_pct'), 2)} %</summary>"
                       "<p>Fondos de renta variable (EE. UU., Europa, global). Faltan ISIN y pesos: "
                       "no se calcula solapamiento ni exposición indirecta.</p></details>")

    sec_html = "".join(f"<li>{'⚠️ ' if v > MO.SECTOR_AVISO else ''}{esc(k)}: {fnum(v, 2)} %</li>"
                       for k, v in MO.sectores(cartera).items())

    cambios = "".join(f"<li><b>{esc(f['ticker'])}</b>: {esc(f['antes'])} → {esc(f['decision'])}</li>"
                      for f in filas if f.get("antes")) or "<li>Sin cambios desde el registro anterior.</li>"

    ev_html = "".join(
        f"<tr><td><b>{esc(f['ticker'])}</b></td><td><a href='{esc(f.get('enlace', ''))}'>{esc(f.get('nombre'))}</a></td>"
        + "".join(f"<td class='num'>{v}</td>" for v in (
            fnum(f.get("precio"), 2), fx(f.get("per_trailing")), fx(f.get("ev_ebitda")), fpct(f.get("fcf_yield")),
            fx(f.get("dn_ebitda")), fpct(f.get("div_yield")), fnum(f.get("rsi_sem"), 0),
            fpct(f.get("dist_sma200"), 0, True), esc(f.get("macd") or "N/D")))
        + f"<td class='num'>{esc(f.get('score') if f.get('score') is not None else 'N/D')} ({esc(f.get('cobertura', 0))} %)</td>"
        + f"<td><b>{esc(f.get('sentencia') or 'N/D')}</b></td><td>{esc(f.get('damodaran') or 'N/D')}</td>"
        + "</tr>" for f in meta.get("evaluacion", []))

    filas_html = []
    for f in sorted(filas, key=lambda x: -(x.get("peso") or 0)):
        enlace = f.get("enlace", "")
        nombre = esc(f.get("nombre", ""))
        if enlace:
            nombre = f'<a href="{esc(enlace)}" target="_blank">{nombre}</a>'
        filas_html.append(
            "<tr>"
            f"<td><b>{esc(f['ticker'])}</b></td><td>{nombre}</td>"
            f"<td class='num'>{fnum(f.get('peso'), 2)}</td>"
            f"<td class='num'>{fnum(f.get('precio'), 2)}</td>"
            f"<td class='num'>{fnum(f.get('rango52_pos'), 2)}</td>"
            f"<td class='num'>{fx(f.get('per_trailing'))}</td>"
            f"<td class='num'>{fx(f.get('ev_ebitda'))}</td>"
            f"<td class='num'>{fpct(f.get('fcf_yield'))}</td>"
            f"<td class='num'>{fx(f.get('dn_ebitda'))}</td>"
            f"<td class='num'>{fpct(f.get('div_yield'))}</td>"
            f"<td class='num'>{fnum(f.get('rsi_sem'), 0)}</td>"
            f"<td class='num'>{fpct(f.get('dist_sma200'), 0, True)}</td>"
            f"<td>{badge(f.get('sentencia'))}</td>"
            f"<td>{badge_dm(f.get('damodaran'))}</td>"
            "</tr>"
        )

    radar_html = "".join(
        f"<li><b>{esc(a.get('ticker'))}</b> <span class='grav g-{esc(a.get('gravedad',''))}'>{esc(a.get('gravedad',''))}</span> "
        f"[{esc(a.get('fecha',''))}] {esc(a.get('titular',''))} — <i>{esc(a.get('por_que',''))}</i></li>"
        for a in (radar or [])
    ) or "<li>Sin alertas esta ejecución.</li>"

    avisos_html = "".join(f"<li>{esc(a)}</li>" for a in avisos) or "<li>✔️ Sin incumplimientos de límites.</li>"
    temas_html = "".join(
        f"<tr><td>{esc(k)}</td><td class='num'>{fnum(v, 2)} %</td></tr>"
        for k, v in sorted(temas.items(), key=lambda kv: -kv[1])
    )

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Tesis · Panel de cartera</title>
<style>
  :root {{ color-scheme: dark; }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; background:#0b1220; color:#e2e8f0; font-family: -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; font-size:14px; }}
  header {{ padding:28px 28px 8px; }}
  h1 {{ margin:0 0 4px; font-size:22px; letter-spacing:.3px; }}
  .sub {{ color:#94a3b8; font-size:13px; }}
  .wrap {{ padding: 12px 28px 40px; max-width: 1400px; margin: 0 auto; }}
  .cards {{ display:flex; flex-wrap:wrap; gap:12px; margin:18px 0; }}
  .card {{ background:#111a2e; border:1px solid #1e293b; border-radius:12px; padding:14px 18px; min-width:150px; }}
  .card .k {{ color:#94a3b8; font-size:12px; text-transform:uppercase; letter-spacing:.5px; }}
  .card .v {{ font-size:24px; font-weight:700; margin-top:4px; }}
  .panel {{ background:#111a2e; border:1px solid #1e293b; border-radius:12px; padding:16px 18px; margin:14px 0; }}
  .panel h2 {{ margin:0 0 10px; font-size:15px; color:#cbd5e1; text-transform:uppercase; letter-spacing:.6px; }}
  table {{ width:100%; border-collapse:collapse; }}
  th, td {{ padding:8px 10px; border-bottom:1px solid #1e293b; text-align:left; white-space:nowrap; }}
  th {{ color:#94a3b8; font-size:12px; font-weight:600; cursor:pointer; user-select:none; position:sticky; top:0; background:#111a2e; }}
  td.num {{ text-align:right; font-variant-numeric: tabular-nums; }}
  tr:hover td {{ background:#0f1a30; }}
  a {{ color:#7dd3fc; text-decoration:none; }}
  a:hover {{ text-decoration:underline; }}
  .badge {{ padding:2px 10px; border-radius:999px; font-size:12px; font-weight:700; color:#fff; }}
  .grav {{ padding:1px 8px; border-radius:999px; font-size:11px; font-weight:700; }}
  .g-alta {{ background:#7f1d1d; color:#fecaca; }} .g-media {{ background:#78350f; color:#fde68a; }} .g-baja {{ background:#1e3a5f; color:#bae6fd; }}
  .scroll {{ overflow-x:auto; }}
  ul {{ margin:6px 0 0 18px; padding:0; }}
  li {{ margin:4px 0; }}
  .foot {{ color:#64748b; font-size:12px; margin-top:22px; line-height:1.5; }}
  .cols {{ display:grid; grid-template-columns: 1fr 1fr; gap:14px; }}
  @media (max-width: 900px) {{ .cols {{ grid-template-columns: 1fr; }} }}
</style>
</head>
<body>
<header>
  <h1>⚖️ Tesis · Panel de cartera <span style="color:#64748b;font-weight:400">— intenta tumbar la tesis antes de apoyarla</span></h1>
  <div class="sub">Actualizado: {esc(meta.get('fecha_hora'))} · Motor IA: {esc(meta.get('motor'))} · Cierre de mercado: {esc(meta.get('fecha_cierre', 'N/D'))}</div>
</header>
<div class="wrap">
  <div class="cards">
    <div class="card"><div class="k">Posiciones</div><div class="v">{len(filas)}</div></div>
    <div class="card"><div class="k" style="color:#4ade80">Comprar</div><div class="v">{n_comp}</div></div>
    <div class="card"><div class="k" style="color:#fbbf24">Esperar</div><div class="v">{n_esp}</div></div>
    <div class="card"><div class="k" style="color:#f87171">Descartar</div><div class="v">{n_des}</div></div>
    <div class="card"><div class="k">Alertas de límites</div><div class="v">{len(avisos)}</div></div>
    <div class="card"><div class="k">Alertas de noticias</div><div class="v">{len(radar or [])}</div></div>
  </div>

  <div class="panel">
    <h2>Oportunidades (máximo 5)</h2>
    <ul>{opor}</ul>
  </div>
  <div class="panel">
    <h2>Exposición por sector (aviso 20 %, máximo 25 %; sin contar fondos)</h2>
    <ul>{sec_html}</ul>
    <h2>Cambios de decisión</h2>
    <ul>{cambios}</ul>
    <p>El valor razonable aún no está disponible: ninguna decisión mide si el precio es caro o barato de forma fiable.</p>
    <h2>Decisiones de cartera</h2>
    {fichas}
  </div>

  <div class="panel">
    <h2>Tabla de posiciones</h2>
    <div class="scroll">
    <table id="tabla">
      <thead><tr>
        <th onclick="ord(0)">Ticker</th><th onclick="ord(1)">Nombre</th><th onclick="ord(2)">Peso %</th>
        <th onclick="ord(3)">Precio</th><th onclick="ord(4)" title="0 = mínimo 52s, 1 = máximo 52s">POS 52s</th>
        <th onclick="ord(5)">PER</th><th onclick="ord(6)">EV/EBITDA</th><th onclick="ord(7)">FCF yield</th>
        <th onclick="ord(8)">DN/EBITDA</th><th onclick="ord(9)">Div %</th><th onclick="ord(10)">RSI sem</th>
        <th onclick="ord(11)">vs SMA200</th><th onclick="ord(12)">Veredicto</th><th onclick="ord(13)" title="Damodaran: P/S vs margen neto (5 comparables)">Damod.</th>
      </tr></thead>
      <tbody>{''.join(filas_html)}</tbody>
    </table>
    </div>
    <div style="color:#64748b;font-size:12px;margin-top:8px">POS 52s: posición en el rango de 52 semanas (0 = mínimo, 1 = máximo). Clic en las cabeceras para ordenar. Veredicto = Juez IA tras el ataque del Red Team.</div>
  </div>

  <div class="panel">
    <h2>En evaluación (sin peso en cartera ni decisión)</h2>
    <div class="scroll"><table>
      <thead><tr><th>Ticker</th><th>Nombre</th><th>Precio</th><th>PER</th><th>EV/EBITDA</th><th>FCF yield</th>
      <th>DN/EBITDA</th><th>Div %</th><th>RSI sem</th><th>vs SMA200</th><th>MACD sem</th><th>Nota (cobertura)</th><th>Veredicto IA</th><th>Damodaran</th></tr></thead>
      <tbody>{ev_html}</tbody>
    </table></div>
  </div>

  <div class="cols">
    <div class="panel">
      <h2>Chequeos de tus reglas (sección 9)</h2>
      <ul>{avisos_html}</ul>
      <div style="margin-top:10px;color:#94a3b8;font-size:12px">Tope por posición: 6 % consolidadas, 4 % growth, 2 % especulativas · Especulativas: {lim.get('peso_max_especulativas_pct', 12)} % · Especulativas ahora: {fnum(esp, 2)} %</div>
    </div>
    <div class="panel">
      <h2>Exposición por tema (solapamiento)</h2>
      <table><tbody>{temas_html}</tbody></table>
    </div>
  </div>

  <div class="panel">
    <h2>🚨 Radar de noticias</h2>
    <ul>{radar_html}</ul>
  </div>

  <div class="foot">
    {esc(DISCLAIMER)}<br>
    Los informes completos por empresa están en la carpeta <b>informes/</b> del repositorio (archivos .md).<br>
    Para cambiar la cartera: edita <b>cartera.json</b> en GitHub (botón lápiz → commit). El sistema se actualiza solo 2 veces al día.
  </div>
</div>
<script>
function ord(c) {{
  const tb = document.querySelector('#tabla tbody');
  const rows = Array.from(tb.rows);
  const dir = tb.dataset.col == c && tb.dataset.dir == 'desc' ? 1 : -1;
  rows.sort((a, b) => {{
    const x = a.cells[c].innerText.replace('\\.','').replace(',', '.').replace('%','').replace('x','').trim();
    const y = b.cells[c].innerText.replace('\\.','').replace(',', '.').replace('%','').replace('x','').trim();
    const nx = parseFloat(x), ny = parseFloat(y);
    if (!isNaN(nx) && !isNaN(ny)) return (nx - ny) * dir;
    return x.localeCompare(y) * dir;
  }});
  rows.forEach(r => tb.appendChild(r));
  tb.dataset.col = c; tb.dataset.dir = dir === -1 ? 'desc' : 'asc';
}}
</script>
</body>
</html>"""


def escribir(ruta, contenido):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as f:
        f.write(contenido)
