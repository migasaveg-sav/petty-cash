"""Consulta del estatus de un CFDI en el SAT (servicio público «Consulta de CFDI»; no requiere certificado ni usuario).

Se necesitan 4 datos de la factura: UUID, RFC del emisor, RFC del receptor y total. Lógica pura (sin Streamlit), solo biblioteca estándar.
"""
from __future__ import annotations

import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

URL = "https://consultaqr.facturaelectronica.sat.gob.mx/ConsultaCFDIService.svc"
SOAP_ACTION = "http://tempuri.org/IConsultaCFDIService/Consulta"
TIMEOUT = 15

VIGENTE, CANCELADO, NO_ENCONTRADO, ERROR = "vigente", "cancelado", "no_encontrado", "error"


class ErrorSAT(Exception):
    """No se pudo consultar al SAT (red, caída del servicio, respuesta ilegible)."""


def expresion_impresa(uuid: str, rfc_emisor: str, rfc_receptor: str, total: float) -> str:
    """Cadena que pide el SAT: ?re=…&rr=…&tt=0000001234.560000&id=… (total con 10 enteros y 6 decimales)."""
    return f"?re={(rfc_emisor or '').strip().upper()}&rr={(rfc_receptor or '').strip().upper()}&tt={float(total):017.6f}&id={(uuid or '').strip().upper()}"


def _sobre(expresion: str) -> bytes:
    return ('<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" xmlns:tem="http://tempuri.org/">'
            '<soapenv:Header/><soapenv:Body><tem:Consulta><tem:expresionImpresa>'
            f'<![CDATA[{expresion}]]></tem:expresionImpresa></tem:Consulta></soapenv:Body></soapenv:Envelope>').encode("utf-8")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def interpretar(respuesta: bytes) -> dict:
    """Convierte la respuesta XML del SAT en {'estado': vigente|cancelado|no_encontrado, 'texto', 'codigo', 'es_cancelable',
    'estatus_cancelacion', 'efos'}. Lanza ErrorSAT si no trae el resultado."""
    try:
        raiz = ET.fromstring(respuesta)
    except ET.ParseError as e:
        raise ErrorSAT(f"Respuesta ilegible del SAT: {e}") from e
    campos = {}
    for el in raiz.iter():
        t = _local(el.tag)
        if t in ("CodigoEstatus", "EsCancelable", "Estado", "EstatusCancelacion", "ValidacionEFOS", "VerificacionEFOS"):
            campos[t] = (el.text or "").strip()
    if "Estado" not in campos and "CodigoEstatus" not in campos:
        raise ErrorSAT("El SAT no regresó el resultado de la consulta.")
    est = campos.get("Estado", "").lower()
    estado = VIGENTE if est == "vigente" else CANCELADO if est == "cancelado" else NO_ENCONTRADO
    return {"estado": estado, "texto": campos.get("Estado") or "No encontrado", "codigo": campos.get("CodigoEstatus", ""),
            "es_cancelable": campos.get("EsCancelable", ""), "estatus_cancelacion": campos.get("EstatusCancelacion", ""),
            "efos": campos.get("ValidacionEFOS") or campos.get("VerificacionEFOS") or ""}


def consultar(uuid: str, rfc_emisor: str, rfc_receptor: str, total: float, abrir=urllib.request.urlopen) -> dict:
    """Consulta un CFDI. `abrir` se puede cambiar en pruebas. Lanza ErrorSAT si el servicio no responde."""
    if not (uuid and rfc_emisor and rfc_receptor and total is not None):
        raise ErrorSAT("Faltan datos de la factura (UUID, RFC emisor, RFC receptor o total).")
    req = urllib.request.Request(URL, data=_sobre(expresion_impresa(uuid, rfc_emisor, rfc_receptor, total)), method="POST",
                                 headers={"Content-Type": 'text/xml;charset="utf-8"', "SOAPAction": SOAP_ACTION})
    try:
        with abrir(req, timeout=TIMEOUT) as r:
            cuerpo = r.read()
    except urllib.error.URLError as e:
        raise ErrorSAT(f"No se pudo conectar con el SAT: {getattr(e, 'reason', e)}") from e
    except Exception as e:   # timeout, corte de red…
        raise ErrorSAT(f"No se pudo consultar al SAT: {e}") from e
    return interpretar(cuerpo)


def etiqueta(res: dict) -> tuple[str, str]:
    """(nivel, texto) para mostrar: nivel = 'ok' | 'error' | 'aviso'."""
    if res["estado"] == VIGENTE:
        extra = f" · {res['estatus_cancelacion']}" if res.get("estatus_cancelacion") else ""
        return ("aviso" if res.get("estatus_cancelacion", "").lower() == "en proceso" else "ok",
                f"Vigente en el SAT{extra}" + (" (cancelación en proceso: espera la respuesta del receptor)" if "proceso" in extra.lower() else ""))
    if res["estado"] == CANCELADO:
        return "error", "CANCELADA en el SAT" + (f" · {res['estatus_cancelacion']}" if res.get("estatus_cancelacion") else "")
    return "aviso", f"No encontrada en el SAT ({res.get('codigo') or 'sin detalle'}). Si la factura es de hoy puede tardar unas horas en aparecer."
