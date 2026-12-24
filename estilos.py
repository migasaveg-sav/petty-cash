"""Estilo visual de la app en la nube (tema morado: barra lateral degradada, pestañas tipo píldora, tarjetas con borde inferior).

Colores pedidos por el usuario para la bitácora: encabezado rojo #DC143C y borde #344B4A.
"""
from __future__ import annotations

import streamlit as st

C_FONDO = "#F6F7FB"
C_TARJETA = "#FFFFFF"
C_TARJETA_ALT = "#F8FAFC"
C_BORDE = "#CBD2E1"
C_BORDE_SUAVE = "#E6E9F2"
C_TEXTO_OSCURO = "#111827"
C_TEXTO_SECUNDARIO = "#5B6478"
C_BORDE_BITACORA = "#344B4A"
C_NAVY = "#1F1B3A"
C_NAVY_SUAVE = "#2E2A52"
C_SLATE = "#64748B"
C_ACENTO = "#6D28D9"
C_ACENTO_HOVER = "#5B21B6"
C_ACENTO_SUAVE = "#F1EAFE"
C_MORADO_BARRA = "#4C1D95"
C_MORADO_BARRA_2 = "#3B1578"
C_CORAL_ALERTA = "#DC2626"
C_AMARILLO_ACENTO = "#D97706"
C_AMBAR = "#F59E0B"
C_GRIS_INACTIVO = "#94A3B8"
C_VERDE_OK = "#10B981"
C_VERDE_TEXTO = "#15803D"
C_BITACORA_HEADER = "#DC143C"
C_DIFERENCIA_AMARILLO = "#FFF2CC"
C_PENDIENTE = "#7C3AED"

TONOS = {  # color del borde inferior de las tarjetas según el estado
    "pendiente": C_AMBAR, "comprobado": C_VERDE_OK, "no_necesario": C_GRIS_INACTIVO, "en_espera": C_PENDIENTE,
    "alerta": C_AMARILLO_ACENTO, "acento": C_ACENTO, "rojo": C_BITACORA_HEADER,
}


def aplicar() -> None:
    st.markdown(f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
html, body, [class*="css"] {{ font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; }}
.stApp {{ background-color: {C_FONDO}; color: {C_TEXTO_OSCURO}; }}
.block-container {{ padding-top: 3.4rem; max-width: 1400px; }}
h1, h2, h3, h4, h5 {{ color: {C_NAVY}; font-weight: 700; letter-spacing: -0.01em; }}
[data-testid="stCaptionContainer"], small {{ color: {C_TEXTO_SECUNDARIO} !important; }}

/* -------- Encabezado -------- */
.app-header {{ display: flex; align-items: center; gap: 14px; padding-bottom: 14px; margin-bottom: 8px; }}
.app-header-icon {{ width: 44px; height: 44px; border-radius: 12px; flex-shrink: 0; font-size: 1.4rem;
    background: linear-gradient(135deg, {C_ACENTO}, {C_MORADO_BARRA}); display: flex; align-items: center; justify-content: center; }}
.app-header-text h1 {{ margin: 0; font-size: 1.5rem; line-height: 1.2; }}
.app-header-text p {{ margin: 2px 0 0 0; color: {C_TEXTO_SECUNDARIO}; font-size: 0.88rem; }}
.usuario-chip {{ text-align: right; line-height: 1.25; color: {C_NAVY}; }}
.usuario-chip small {{ color: {C_TEXTO_SECUNDARIO}; }}

/* -------- Navegación por secciones: pestañas tipo píldora (la activa en blanco, con letra morada) -------- */
[data-testid="stButtonGroup"] {{ background: #ECEEF5; border: 1px solid {C_BORDE_SUAVE}; border-radius: 12px; padding: 4px; display: inline-flex; gap: 2px; max-width: 100%; flex-wrap: wrap; }}
[data-testid="stButtonGroup"] button {{ background: transparent !important; border: none !important; border-radius: 9px !important; box-shadow: none !important; min-height: 2.2rem; }}
[data-testid="stButtonGroup"] button p, [data-testid="stButtonGroup"] button span {{ color: {C_TEXTO_SECUNDARIO} !important; font-weight: 500; }}
[data-testid="stButtonGroup"] button:hover {{ background: rgba(109,40,217,.08) !important; }}
[data-testid="stButtonGroup"] button[aria-checked="true"], [data-testid="stButtonGroup"] button[aria-pressed="true"], [data-testid="stButtonGroup"] button[kind$="Active"] {{
    background: #FFFFFF !important; box-shadow: 0 1px 3px rgba(16,24,40,.14) !important; }}
[data-testid="stButtonGroup"] button[aria-checked="true"] p, [data-testid="stButtonGroup"] button[aria-checked="true"] span,
[data-testid="stButtonGroup"] button[aria-pressed="true"] p, [data-testid="stButtonGroup"] button[aria-pressed="true"] span,
[data-testid="stButtonGroup"] button[kind$="Active"] p, [data-testid="stButtonGroup"] button[kind$="Active"] span {{ color: {C_ACENTO} !important; font-weight: 600; }}

/* -------- Secciones plegables y recuadros: encabezado claro con línea inferior -------- */
[data-testid="stExpander"] {{ border: 1px solid {C_BORDE_SUAVE}; border-radius: 12px; overflow: hidden;
    background-color: {C_TARJETA}; box-shadow: 0 1px 3px rgba(16, 24, 40, 0.05); }}
[data-testid="stExpander"] summary {{ background-color: {C_TARJETA}; color: {C_NAVY} !important; font-weight: 600; padding: 12px 18px; border-bottom: 1px solid {C_BORDE_SUAVE}; }}
[data-testid="stExpander"] summary p {{ color: {C_NAVY} !important; }}
[data-testid="stExpander"] summary svg {{ fill: {C_NAVY}; color: {C_NAVY}; }}
[data-testid="stExpander"] summary:hover {{ background-color: {C_ACENTO_SUAVE}; }}
[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]) {{ border-radius: 12px; }}
div[data-testid="stVerticalBlockBorderWrapper"] {{ border-color: {C_BORDE_SUAVE}; }}

/* Renglones compactos del desglose: encabezado claro con borde de color del estado */
[class*="st-key-mv-"] [data-testid="stExpander"] {{ border-radius: 8px; border-left: 5px solid {C_SLATE}; margin-bottom: -6px; }}
[class*="st-key-mv-"] [data-testid="stExpander"] summary {{ background-color: {C_TARJETA}; color: {C_TEXTO_OSCURO} !important; font-weight: 500;
    padding: 6px 12px; font-size: 0.86rem; border-bottom: none; }}
[class*="st-key-mv-"] [data-testid="stExpander"] summary p {{ color: {C_TEXTO_OSCURO} !important; font-size: 0.86rem; }}
[class*="st-key-mv-"] [data-testid="stExpander"] summary svg {{ fill: {C_NAVY}; color: {C_NAVY}; }}
[class*="st-key-mv-"] [data-testid="stExpander"] summary:hover {{ background-color: {C_ACENTO_SUAVE}; }}
[class*="st-key-mv-comprobado-"] [data-testid="stExpander"] {{ border-left-color: {C_VERDE_OK}; }}
[class*="st-key-mv-no_necesario-"] [data-testid="stExpander"] {{ border-left-color: {C_GRIS_INACTIVO}; }}
[class*="st-key-mv-pendiente-"] [data-testid="stExpander"] {{ border-left-color: {C_AMBAR}; }}
[class*="st-key-mv-"][class*="-dif-"] [data-testid="stExpander"] summary {{ background-color: {C_DIFERENCIA_AMARILLO}; }}

/* -------- Botones -------- */
.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {{
    background-color: {C_TARJETA}; color: {C_NAVY}; border: 1.5px solid {C_BORDE}; border-radius: 9px; font-weight: 600; transition: all 0.12s ease; }}
.stButton > button:hover, .stDownloadButton > button:hover, .stFormSubmitButton > button:hover {{
    background-color: {C_ACENTO_SUAVE}; color: {C_ACENTO_HOVER}; border-color: {C_ACENTO}; }}
.stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primary"] {{
    background-color: {C_ACENTO}; color: #FFFFFF; border: 1.5px solid {C_ACENTO}; font-weight: 700; }}
.stButton > button[kind="primary"]:hover, .stFormSubmitButton > button[kind="primary"]:hover {{
    background-color: {C_ACENTO_HOVER}; color: #FFFFFF; border-color: {C_ACENTO_HOVER}; }}
.stButton > button[kind="primary"] p {{ color: #FFFFFF !important; }}

/* -------- Barra lateral morada con degradado -------- */
section[data-testid="stSidebar"] {{ background: linear-gradient(180deg, {C_MORADO_BARRA} 0%, {C_MORADO_BARRA_2} 100%); }}
section[data-testid="stSidebar"] label, section[data-testid="stSidebar"] p, section[data-testid="stSidebar"] span,
section[data-testid="stSidebar"] h1, section[data-testid="stSidebar"] h2, section[data-testid="stSidebar"] h3,
section[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] {{ color: #FFFFFF; }}
section[data-testid="stSidebar"] [data-testid="stCaptionContainer"], section[data-testid="stSidebar"] small {{ color: #D9CCF5 !important; }}
section[data-testid="stSidebar"] [data-baseweb="select"] * {{ color: {C_TEXTO_OSCURO}; }}
section[data-testid="stSidebar"] [data-baseweb="select"] > div {{ border-radius: 9px !important; }}
section[data-testid="stSidebar"] [data-testid="stWidgetLabel"] p {{ color: #FFFFFF; font-weight: 600; font-size: 0.88rem; }}
section[data-testid="stSidebar"] hr {{ border-color: rgba(255,255,255,0.14); }}
/* «Ir a»: opciones como botones de menú (sin el circulito) */
section[data-testid="stSidebar"] [data-testid="stRadio"] label[data-baseweb="radio"] {{ padding: 8px 12px; border-radius: 9px; margin: 0 0 2px 0; width: 100%; cursor: pointer; }}
section[data-testid="stSidebar"] [data-testid="stRadio"] label[data-baseweb="radio"] > div:first-child {{ display: none; }}
section[data-testid="stSidebar"] [data-testid="stRadio"] label[data-baseweb="radio"]:hover {{ background: rgba(255,255,255,0.08); }}
section[data-testid="stSidebar"] [data-testid="stRadio"] label[data-baseweb="radio"]:has(input:checked) {{ background: {C_ACENTO}; }}
.sidebar-header {{ display: flex; align-items: center; gap: 10px; padding: 2px 0 16px 0; margin-bottom: 14px; border-bottom: 1px solid rgba(255,255,255,0.14); }}
.sidebar-header-icon {{ width: 34px; height: 34px; border-radius: 9px; background-color: {C_ACENTO}; display: flex; align-items: center; justify-content: center; font-size: 1.05rem; flex-shrink: 0; }}
.sidebar-header span {{ color: #FFFFFF; font-weight: 700; font-size: 1.02rem; }}

/* -------- Tarjetas de resumen: borde inferior de color y etiqueta tipo chip -------- */
.summary-box {{ background-color: {C_TARJETA}; border-radius: 12px; padding: 14px 16px 12px 16px; border: 1px solid {C_BORDE_SUAVE};
    border-bottom: 4px solid var(--accent-color, {C_ACENTO}); box-shadow: 0 1px 3px rgba(16, 24, 40, 0.06); margin-bottom: 8px; }}
.summary-title {{ font-size: 0.74rem; font-weight: 700; letter-spacing: 0.04em; text-transform: uppercase; color: {C_TEXTO_SECUNDARIO}; margin-bottom: 6px; }}
.summary-count {{ font-size: 1.8rem; font-weight: 800; color: {C_TEXTO_OSCURO}; line-height: 1.1; }}
.summary-amount {{ display: inline-block; margin-top: 8px; padding: 2px 10px; border-radius: 999px; font-size: 0.8rem; font-weight: 600; color: {C_TEXTO_OSCURO};
    background: color-mix(in srgb, var(--accent-color, {C_ACENTO}) 14%, #FFFFFF); }}
.progreso {{ height: 12px; background: {C_BORDE_SUAVE}; border-radius: 6px; overflow: hidden; display: flex; margin: 6px 0 4px 0; }}
.progreso > div {{ height: 100%; }}
.leyenda-progreso {{ font-size: 0.82rem; color: {C_TEXTO_SECUNDARIO}; margin-bottom: 16px; }}

/* -------- Bitácora: encabezado rojo y celdas con borde {C_BORDE_BITACORA} (colores pedidos por el usuario) -------- */
.bitacora-head {{ display: grid; grid-template-columns: 0.5fr 1.1fr 1.1fr 2.6fr 1.4fr 1.6fr; background-color: {C_BITACORA_HEADER}; color: #FFFFFF;
    border: 1px solid {C_BORDE_BITACORA}; border-bottom: 3px solid {C_BORDE_BITACORA}; border-radius: 8px 8px 0 0; margin-bottom: 4px; }}
.bitacora-head div {{ padding: 5px 8px; font-size: 0.78rem; font-weight: 600; text-align: center; }}
[class*="st-key-sol-"], [class*="st-key-sol-"] [data-testid="stVerticalBlockBorderWrapper"] {{ border: 1px solid {C_BORDE_BITACORA}; border-radius: 6px; background: {C_TARJETA}; }}

/* -------- Mensajes -------- */
[data-testid="stAlert"] {{ border-radius: 10px; }}

/* -------- Ventana «Comprobar gasto» (diálogo): fondo sólido y cálido, distinto del resto de la página -------- */
[data-testid="stDialog"] {{ background: rgba(25,35,51,.68) !important; }}
[data-testid="stDialog"] > div {{ background: transparent !important; }}
section[role="dialog"], div[role="dialog"] {{ background: #F6BE4F !important; border: 4px solid #8A4B00; border-radius: 16px;
    box-shadow: 0 24px 70px rgba(0,0,0,.6); opacity: 1 !important; }}
section[role="dialog"] *, div[role="dialog"] * {{ opacity: 1; }}
section[role="dialog"] h1, section[role="dialog"] h2, section[role="dialog"] h3, section[role="dialog"] h4, section[role="dialog"] h5,
div[role="dialog"] h1, div[role="dialog"] h2, div[role="dialog"] h3, div[role="dialog"] h4, div[role="dialog"] h5 {{ color: #2B1700 !important; }}
section[role="dialog"] h2 {{ font-weight: 800; border-bottom: 3px solid #8A4B00; padding-bottom: 6px; }}
section[role="dialog"] label, section[role="dialog"] label p, section[role="dialog"] [data-testid="stWidgetLabel"] p,
section[role="dialog"] [data-testid="stMarkdownContainer"] p, section[role="dialog"] [data-testid="stCaptionContainer"],
section[role="dialog"] [data-testid="stMetricLabel"], section[role="dialog"] [data-testid="stMetricValue"], section[role="dialog"] small {{ color: #2B1700 !important; }}
/* campos: blancos y con borde oscuro para que resalten sobre el fondo ámbar */
section[role="dialog"] [data-testid="stTextInputRootElement"], section[role="dialog"] [data-testid="stNumberInputContainer"],
section[role="dialog"] [data-testid="stDateInputField"], section[role="dialog"] [data-testid="stSelectbox"] [role="group"], section[role="dialog"] [data-testid="stSelectbox"] [data-baseweb="select"] > div,
section[role="dialog"] [data-testid="stTextArea"] textarea, section[role="dialog"] [data-testid="stFileUploaderDropzone"] {{
    background: #FFFFFF !important; border: 1.5px solid #8A4B00 !important; }}
section[role="dialog"] input, section[role="dialog"] textarea {{ color: #111827 !important; }}
/* tarjetas y avisos opacos (sin transparencia) */
section[role="dialog"] [class*="st-key-cmp_tarjeta_"] {{ background: #FFFFFF !important; border: 1.5px solid #8A4B00 !important; border-radius: 10px; padding: 8px; }}
section[role="dialog"] [class*="st-key-cmp_tarjeta_"] * {{ color: #111827; }}
section[role="dialog"] [data-testid="stForm"] {{ background: #FFFFFF !important; border: 1.5px solid #8A4B00 !important; }}
section[role="dialog"] [data-testid="stAlert"] {{ background: #FFFFFF !important; border: 1.5px solid #8A4B00; }}
section[role="dialog"] [data-testid="stExpander"] details {{ border: 2px solid #8A4B00 !important; background: #FFFFFF !important; }}
section[role="dialog"] [data-testid="stExpander"] summary {{ background-color: {C_NAVY} !important; }}
section[role="dialog"] [data-testid="stExpander"] summary, section[role="dialog"] [data-testid="stExpander"] summary * {{ color: #FFFFFF !important; }}
</style>
""", unsafe_allow_html=True)


def money_html(x) -> str:
    v = float(x or 0)
    t = f"-${abs(v):,.2f}" if v < 0 else f"${v:,.2f}"
    return t.replace("$", "&#36;")


def encabezado(subtitulo: str = "Concilia estados de cuenta contra CFDI y lleva el avance de comprobación") -> str:
    return ('<div class="app-header"><div class="app-header-icon">💰</div><div class="app-header-text">'
            f'<h1>Comprobación de Caja Chica</h1><p>{subtitulo}</p></div></div>')


def tarjeta(titulo: str, valor: str, sub: str = "", tono: str = "acento") -> str:
    color = TONOS.get(tono, C_ACENTO)
    chip = f'<div class="summary-amount">{sub}</div>' if sub else '<div class="summary-amount" style="visibility:hidden">&nbsp;</div>'
    return (f'<div class="summary-box" style="--accent-color:{color}"><div class="summary-title">{titulo}</div>'
            f'<div class="summary-count">{valor}</div>{chip}</div>')


def barra_progreso(comprobados: int, no_necesarios: int, sin_comprobar: int, pendientes: int = 0) -> str:
    total = max(comprobados + no_necesarios + sin_comprobar + pendientes, 1)
    p = lambda n: f"{n / total * 100:.2f}%"
    resuelto = (comprobados + no_necesarios) / total
    return (f'<div class="progreso"><div style="width:{p(comprobados)};background:{C_VERDE_OK}"></div>'
            f'<div style="width:{p(no_necesarios)};background:{C_GRIS_INACTIVO}"></div>'
            f'<div style="width:{p(pendientes)};background:{C_PENDIENTE}"></div>'
            f'<div style="width:{p(sin_comprobar)};background:{C_BORDE_SUAVE}"></div></div>'
            f'<div class="leyenda-progreso"><b>{resuelto:.0%} resuelto</b> · {comprobados} comprobados · '
            f'{no_necesarios} no necesarios · {pendientes} pendientes · {sin_comprobar} sin comprobar</div>')


def cuadre_html(c: dict) -> str:
    """Línea de validación: comprobados + no necesarios + sin comprobar + pendientes = total del estado de cuenta."""
    html = _cuadre_html(c)
    dev = (c.get("devolucion") or {}).get("monto") or 0
    if dev:
        html += (f'<div style="color:#92400E;font-size:0.85rem;margin:-2px 0 6px 4px">↳ «Pendientes» incluye {money_html(dev)} de devolución del colaborador '
                 f'({c["devolucion"]["n"]} gasto(s): tip sin comprobación / sin comprobación) que salió de «Comprobados».</div>')
    return html


def resumen_tarjeta_html(r: dict) -> str:
    """Resumen de la tarjeta: comprobados + pendientes = subtotal; + balance; diferencia contra el límite (Total card)."""
    def fila(txt, v, fuerte=False, color=None):
        est = "font-weight:700;border-top:1px solid #CBD5E1;" if fuerte else ""
        col = f"color:{color};" if color else ""
        return (f'<tr style="{est}{col}"><td style="padding:3px 18px 3px 0">{txt}</td>'
                f'<td style="text-align:right;padding:3px 0">{money_html(v)}</td></tr>')
    h = fila("Total comprobados", r["comprobados"]) + fila("Pendiente de reembolso", r["pendientes"])
    if r["sin_comprobar"]:
        h += fila("Sin comprobar", r["sin_comprobar"])
    h += fila("Subtotal", r["subtotal"], True)
    if r["balance"] is not None:
        h += fila("Balance (saldo de la cuenta)", r["balance"]) + fila("Subtotal + balance", r["suma"], True)
    if r["limite"] is not None:
        dif = r["diferencia"]
        h += fila("Diferencia", dif, False, "#B91C1C" if abs(dif) >= 0.005 else "#15803D") + fila("Total card (límite de la cuenta)", r["limite"], True)
    else:
        h += '<tr><td colspan="2" style="color:#64748B;font-size:0.82rem;padding-top:4px">Esta cuenta no tiene límite configurado (Total card).</td></tr>'
    return (f'<div style="border:1px solid #E2E8F0;background:#F8FAFC;border-radius:10px;padding:8px 14px;margin:6px 0;display:inline-block;min-width:360px">'
            f'<div style="font-weight:700;margin-bottom:4px">💳 Resumen de la tarjeta</div><table style="border-collapse:collapse">{h}</table></div>')


def _cuadre_html(c: dict) -> str:
    por = c["por_estado"]
    n = lambda k: por[k]["n"]
    suma = f'{n("comprobado")} + {n("no_necesario")} + {n("pendiente")} + {n("en_espera")}'
    if c["cuadra"]:
        return (f'<div style="border-left:5px solid {C_VERDE_OK};background:#ECFDF5;padding:8px 12px;border-radius:8px;margin:6px 0">'
                f'<b style="color:{C_VERDE_TEXTO}">✔ El estado de cuenta cuadra</b> · comprobados + no necesarios + sin comprobar + pendientes = '
                f'{suma} = <b>{c["n_total"]}</b> movimientos · {money_html(c["monto_total"])}</div>')
    return (f'<div style="border-left:5px solid {C_CORAL_ALERTA};background:#FEF2F2;padding:8px 12px;border-radius:8px;margin:6px 0">'
            f'<b style="color:{C_CORAL_ALERTA}">✘ No cuadra</b> · {suma} = {c["n_suma"]} y el estado de cuenta tiene {c["n_total"]} movimientos '
            f'(diferencia {c["dif_n"]} mov. / {money_html(c["dif_monto"])})</div>')


C_NARANJA = "#EA6A1E"
C_NARANJA_HOVER = "#C2540F"
C_NARANJA_SUAVE = "#FFF1E6"
C_OSCURO = "#161B26"
C_OSCURO_2 = "#0E121A"


def aplicar_revisor() -> None:
    """Tema solo para el revisor (naranja y oscuro). Se inyecta después del tema base y lo sobrescribe."""
    st.markdown(f"""
<style>
section[data-testid="stSidebar"] {{ background: linear-gradient(180deg, {C_OSCURO} 0%, {C_OSCURO_2} 100%); }}
section[data-testid="stSidebar"] [data-testid="stCaptionContainer"], section[data-testid="stSidebar"] small {{ color: #A9B1C3 !important; }}
.sidebar-header-icon, .app-header-icon {{ background: {C_NARANJA}; }}
section[data-testid="stSidebar"] [data-testid="stRadio"] label[data-baseweb="radio"]:has(input:checked) {{ background: {C_NARANJA}; }}
/* pestañas */
[data-testid="stButtonGroup"] {{ background: #EDEEF2; }}
[data-testid="stButtonGroup"] button:hover {{ background: rgba(234,106,30,.10) !important; }}
[data-testid="stButtonGroup"] button[aria-checked="true"] p, [data-testid="stButtonGroup"] button[aria-checked="true"] span,
[data-testid="stButtonGroup"] button[aria-pressed="true"] p, [data-testid="stButtonGroup"] button[aria-pressed="true"] span,
[data-testid="stButtonGroup"] button[kind$="Active"] p, [data-testid="stButtonGroup"] button[kind$="Active"] span {{ color: {C_NARANJA} !important; }}
[data-testid="stButtonGroup"] button[aria-checked="true"], [data-testid="stButtonGroup"] button[aria-pressed="true"], [data-testid="stButtonGroup"] button[kind$="Active"] {{
    box-shadow: 0 1px 3px rgba(16,24,40,.14), inset 0 -2px 0 {C_NARANJA} !important; }}
/* botones */
.stButton > button:hover, .stDownloadButton > button:hover, .stFormSubmitButton > button:hover {{ background-color: {C_NARANJA_SUAVE}; color: {C_NARANJA_HOVER}; border-color: {C_NARANJA}; }}
.stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primary"] {{ background-color: {C_NARANJA}; border-color: {C_NARANJA}; }}
.stButton > button[kind="primary"]:hover, .stFormSubmitButton > button[kind="primary"]:hover {{ background-color: {C_NARANJA_HOVER}; border-color: {C_NARANJA_HOVER}; }}
/* secciones plegables oscuras */
[data-testid="stExpander"] summary {{ background-color: {C_OSCURO}; border-bottom: 3px solid {C_NARANJA}; }}
[data-testid="stExpander"] summary, [data-testid="stExpander"] summary p {{ color: #FFFFFF !important; }}
[data-testid="stExpander"] summary svg {{ fill: #FFFFFF; color: #FFFFFF; }}
[data-testid="stExpander"] summary:hover {{ background-color: #232A3A; }}
[class*="st-key-mv-"] [data-testid="stExpander"] summary {{ background-color: #FFFFFF; border-bottom: none; }}
[class*="st-key-mv-"] [data-testid="stExpander"] summary, [class*="st-key-mv-"] [data-testid="stExpander"] summary p {{ color: {C_TEXTO_OSCURO} !important; }}
[class*="st-key-mv-"] [data-testid="stExpander"] summary svg {{ fill: {C_OSCURO}; color: {C_OSCURO}; }}
[class*="st-key-mv-"] [data-testid="stExpander"] summary:hover {{ background-color: {C_NARANJA_SUAVE}; }}
/* tarjetas: el color de acento pasa de morado a naranja */
.summary-box[style*="{C_ACENTO}"] {{ --accent-color: {C_NARANJA} !important; }}
h1, h2, h3, h4, h5 {{ color: {C_OSCURO}; }}
</style>
""", unsafe_allow_html=True)
