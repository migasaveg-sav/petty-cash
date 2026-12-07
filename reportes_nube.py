"""Reportes de la nube: lote por enviar y Excel del mes (mismo formato que el de la app anterior).

Funciones puras (no tocan la base): reciben datos ya consultados y devuelven filas o bytes.
"""
from __future__ import annotations

import datetime
from io import BytesIO
from typing import Any

import pandas as pd
from xlsxwriter.utility import xl_col_to_name

from cfdi_extra import combustible_en_efectivo, etiqueta_forma_pago

C_HEADER = "#DC143C"          # rojo de la bitácora
C_AMARILLO = "#FFF2CC"        # fila con diferencia (dentro de tolerancia)
C_GRIS = "#E5E7EB"
C_ROJO = "#FECACA"          # fila con combustible pagado en efectivo (solo Excel del revisor)
FORMATO_DINERO = "$#,##0.00"

NOMBRE_RESULTADO = {"aprobado": "Aprobado para pago", "devuelto": "Devuelto", "en_revision": "En revisión"}
ELEGIBLES = ("borrador", "con_pendientes")

# Cómo se comprobó un gasto: con el XML del CFDI (lectura automática) o capturando los datos a mano.
COLOR_COMPROBACION = {   # (fondo, texto)
    "XML": ("#E0F2FE", "#075985"), "Manual": ("#FFEDD5", "#9A3412"), "XML + manual": ("#FEF3C7", "#92400E")}
FONDO_FILA_MANUAL = "#FFF7ED"      # sombreado tenue de toda la fila cuando hay captura manual


def tipo_factura(f: dict) -> str:
    """'xml' o 'manual' (si la factura no trae la marca, un CFDI sin UUID se considera manual)."""
    fu = str(f.get("fuente") or "").strip().lower()
    if fu in ("xml", "manual"):
        return fu
    return "xml" if f.get("uuid_cfdi") else "manual"


def tipo_comprobacion(gastos: list[dict]) -> str:
    """«XML», «Manual», «XML + manual» o «—» (sin facturas) para uno o varios gastos."""
    tipos = {tipo_factura(f) for g in gastos for f in (g.get("facturas") or [])}
    if not tipos:
        return "—"
    if tipos == {"xml"}:
        return "XML"
    if tipos == {"manual"}:
        return "Manual"
    return "XML + manual"


# ----------------------------------------------------------------------
# Lote por enviar
# ----------------------------------------------------------------------
def solicitudes_por_enviar(solicitudes: list[dict], gastos: list[dict], con_pendiente_abierto: set[str]) -> list[dict]:
    """Solicitudes que entrarían al próximo envío: borrador o con pendientes ya atendidos, con al menos
    un gasto comprobado y sin pendientes abiertos. Mismo criterio que la función enviar_estado_cuenta."""
    por_sol: dict[str, list[dict]] = {}
    for g in gastos:
        if not g.get("eliminado"):
            por_sol.setdefault(g["solicitud_id"], []).append(g)
    return [s for s in solicitudes
            if not s.get("eliminado") and s["estado"] in ELEGIBLES
            and por_sol.get(s["id"]) and s["id"] not in con_pendiente_abierto]


def filas_por_enviar(solicitudes: list[dict], gastos: list[dict], con_pendiente_abierto: set[str]) -> pd.DataFrame:
    """Un renglón por gasto del lote por enviar (para la tabla de revisión del aplicante)."""
    sols = {s["id"]: s for s in solicitudes_por_enviar(solicitudes, gastos, con_pendiente_abierto)}
    filas = []
    for g in gastos:
        s = sols.get(g["solicitud_id"])
        if not s or g.get("eliminado"):
            continue
        movs = g.get("movimientos") or []
        filas.append({
            "Solicitud": int(s["numero"]),
            "Fecha": min((m["fecha"] for m in movs), default=s["fecha"]),
            "Empleado": s.get("employee_name") or "",
            "Categoría": g.get("categoria") or s.get("category") or "",
            "Descripción": s.get("description") or "",
            "Movimientos": len(movs),
            "Facturas": len(g.get("facturas") or []),
            "Monto": round(float(g["monto_estado"]), 2),
            "Diferencia": round(float(g.get("diferencia") or 0), 2),
            "Devuelto": "Sí" if s["estado"] == "con_pendientes" else "",
        })
    df = pd.DataFrame(filas, columns=["Solicitud", "Fecha", "Empleado", "Categoría", "Descripción", "Movimientos",
                                      "Facturas", "Monto", "Diferencia", "Devuelto"])
    return df.sort_values(["Solicitud", "Fecha"]).reset_index(drop=True) if not df.empty else df


# ----------------------------------------------------------------------
# Bitácora del mes: un renglón por registro, con su etiqueta
# ----------------------------------------------------------------------
ETIQUETA_REGISTRO = {"comprobado": "Comprobado", "no_necesario": "No necesario",
                     "sin_comprobar": "Sin comprobar", "pendiente": "Pendiente"}
PRIORIDAD_REGISTRO = {"sin_comprobar": 0, "pendiente": 1, "comprobado": 2, "no_necesario": 3}
SITUACION_SOLICITUD = {"borrador": "Borrador", "enviado_revision": "En revisión", "con_pendientes": "Devuelto por el revisor",
                       "en_lote": "Aprobado (lote cerrado)", "pagado": "Pagado"}


def _situacion_movimiento(estado: str, motivo: Any, nota: Any) -> str:
    """Texto de la columna «Situación» de un movimiento que no está comprobado."""
    base = (str(motivo) if estado == "pendiente" and isinstance(motivo, str) and motivo
            else "No requiere comprobación" if estado == "no_necesario" else "Movimiento del banco")
    return f"{base} · 💬 Revisor: {nota}" if isinstance(nota, str) and nota.strip() else base


def _conceptos(gastos: list[dict]) -> str:
    """Emisor / concepto de las facturas del gasto («FACEBOOK», «Aeroméxico»…), sin repetir."""
    vistos: list[str] = []
    for g in gastos:
        for f in g.get("facturas") or []:
            n = (f.get("nombre_emisor") or "").strip()
            if n and n not in vistos:
                vistos.append(n)
    return ", ".join(vistos[:3]) + (f" (+{len(vistos) - 3})" if len(vistos) > 3 else "")


def registros_bitacora(solicitudes: list[dict], gastos: list[dict], movs: pd.DataFrame) -> list[dict]:
    """Todo lo del mes en una sola lista:
      * cada solicitud: «comprobado» si ya tiene gasto, «sin comprobar» si todavía no;
      * cada movimiento del estado de cuenta que NO está comprobado: «no necesario», «sin comprobar» o «pendiente»
        (los comprobados ya salen dentro de su solicitud).
    Primero lo que falta por comprobar (rojo), luego lo comprobado (verde) y lo no necesario, por fecha."""
    por_sol: dict[str, list[dict]] = {}
    for g in gastos:
        if not g.get("eliminado"):
            por_sol.setdefault(g["solicitud_id"], []).append(g)
    filas: list[dict] = []
    for s in solicitudes:
        if s.get("eliminado"):
            continue
        gs = por_sol.get(s["id"], [])
        if gs:
            fechas = [m["fecha"] for g in gs for m in (g.get("movimientos") or [])]
            filas.append({
                "tipo": "solicitud", "id": s["id"], "estado": "comprobado", "fecha": min(fechas) if fechas else s["fecha"],
                "numero": int(s["numero"]), "descripcion": s.get("description") or "", "empleado": s.get("employee_name") or "",
                "concepto": _conceptos(gs), "movs": sum(len(g.get("movimientos") or []) for g in gs),
                "categoria": gs[0].get("categoria") or s.get("category") or "",
                "monto": round(sum(float(g["monto_estado"]) for g in gs), 2),
                "situacion": SITUACION_SOLICITUD.get(s["estado"], s["estado"])})
        else:
            filas.append({
                "tipo": "solicitud", "id": s["id"], "estado": "sin_comprobar", "fecha": s["fecha"], "numero": int(s["numero"]),
                "descripcion": s.get("description") or "", "empleado": s.get("employee_name") or "", "categoria": s.get("category") or "",
                "concepto": "", "movs": 0,
                "monto": round(float(s.get("monto_tentativo") or 0), 2), "situacion": "Solicitud sin movimiento ligado"})
    if len(movs):
        for r in movs.itertuples():
            if r.estado == "comprobado":
                continue
            estado = {"no_necesario": "no_necesario", "en_espera": "pendiente"}.get(r.estado, "sin_comprobar")
            motivo = getattr(r, "motivo_espera", None)
            filas.append({
                "tipo": "movimiento", "id": r.id, "estado": estado, "fecha": r.fecha, "numero": None,
                "descripcion": r.descripcion, "empleado": "", "categoria": "", "concepto": "", "movs": 1, "monto": round(abs(float(r.monto)), 2),
                "situacion": _situacion_movimiento(estado, motivo, getattr(r, "nota_revisor", None))})
    filas.sort(key=lambda f: (PRIORIDAD_REGISTRO[f["estado"]], str(f["fecha"]), f["numero"] or 0, str(f["id"])))
    return filas


# ----------------------------------------------------------------------
# Desglose del estado de cuenta, condensado por solicitud
# ----------------------------------------------------------------------
def filas_desglose(df: pd.DataFrame, gastos: list[dict]) -> list[dict]:
    """Una fila por solicitud comprobada (con el total de todos sus cargos) y una fila por cada movimiento que
    no está comprobado (no necesario, sin comprobar, pendiente). `df` es el estado de cuenta del mes con su
    solicitud/gasto/lote (v_movimientos_revision)."""
    gastos_por_id = {g["id"]: g for g in gastos}
    filas: list[dict] = []
    if df is None or df.empty:
        return filas
    comp = df[df["estado"] == "comprobado"]
    con_sol = comp[comp["solicitud_id"].notna()]
    for sid, sub in con_sol.groupby("solicitud_id", sort=False):
        movs = sub.drop_duplicates("id")
        gasto_ids = list(dict.fromkeys(sub["gasto_id"].dropna()))
        por_gasto = sub.drop_duplicates("gasto_id")
        r0 = sub.iloc[0]
        lote = ""
        if pd.notna(r0["lote_numero"]):
            lote = f"Lote de pago {int(r0['lote_numero'])}" + (f" · pagado el {r0['fecha_pago']}" if r0["lote_estado"] == "pagado" else " · por pagar")
        filas.append({
            "tipo": "solicitud", "id": sid, "estado": "comprobado", "fecha": min(str(x) for x in movs["fecha"]),
            "numero": int(r0["solicitud_numero"]), "solicitud_estado": str(r0["solicitud_estado"]), "gasto_ids": gasto_ids,
            "descripcion": (r0.get("solicitud_descripcion") or movs.iloc[0]["descripcion"] or ""),
            "concepto": _conceptos([gastos_por_id[g] for g in gasto_ids if g in gastos_por_id]),
            "comprobacion": tipo_comprobacion([gastos_por_id[g] for g in gasto_ids if g in gastos_por_id]),
            "movs": int(len(movs)), "monto": round(float(movs["monto"].abs().sum()), 2),
            "diferencia": round(float(pd.to_numeric(por_gasto["diferencia"], errors="coerce").fillna(0).sum()), 2),
            "tiene_diferencia": bool(por_gasto["tiene_diferencia"].fillna(False).astype(bool).any()),
            "dif_tc": any(gastos_por_id[g].get("dif_tc") for g in gasto_ids if g in gastos_por_id),
            "devolucion": round(sum(float(gastos_por_id[g].get("devolucion_total") or 0) for g in gasto_ids if g in gastos_por_id), 2),
            "detalle_tc": " | ".join(str(gastos_por_id[g]["detalle_tc"]) for g in gasto_ids
                                     if g in gastos_por_id and gastos_por_id[g].get("dif_tc") and gastos_por_id[g].get("detalle_tc")),
            "situacion": " · ".join(x for x in (SITUACION_SOLICITUD.get(r0["solicitud_estado"], str(r0["solicitud_estado"])), lote) if x)})
    resto = df[(df["estado"] != "comprobado") | (df["solicitud_id"].isna())].drop_duplicates("id")
    for r in resto.itertuples():
        estado = {"comprobado": "comprobado", "no_necesario": "no_necesario", "en_espera": "pendiente"}.get(r.estado, "sin_comprobar")
        motivo = getattr(r, "motivo_espera", None)
        filas.append({
            "tipo": "movimiento", "id": r.id, "estado": estado, "fecha": str(r.fecha), "numero": None, "descripcion": r.descripcion,
            "concepto": "", "comprobacion": "", "movs": 1, "monto": round(abs(float(r.monto)), 2), "diferencia": 0.0, "tiene_diferencia": False,
            "situacion": _situacion_movimiento(estado, motivo, getattr(r, "nota_revisor", None))})
    filas.sort(key=lambda f: (f["fecha"], f["numero"] or 0, str(f["id"])))
    return filas


# ----------------------------------------------------------------------
# Cuadre del estado de cuenta
# ----------------------------------------------------------------------
ESTADOS_CUADRE = (("comprobado", "Comprobados"), ("no_necesario", "No necesarios"),
                  ("pendiente", "Sin comprobar"), ("en_espera", "Pendientes"))


def con_devolucion(movs: pd.DataFrame, gastos: list[dict]) -> pd.DataFrame:
    """Copia del estado de cuenta con la columna `dev_monto`: lo que el colaborador debe devolver de un gasto comprobado
    (tip sin comprobación / sin comprobación, devolución). Se asigna al primer movimiento comprobado del gasto.
    En el cuadre y los overviews ese monto sale de «Comprobados» y entra a «Pendientes»; el total no cambia."""
    m = movs.copy()
    m["dev_monto"] = 0.0
    if m.empty or "id" not in m.columns:
        return m
    for g in gastos or []:
        total = float(g.get("devolucion_total") or 0)
        if total <= 0 or g.get("eliminado"):
            continue
        ids = [x["id"] for x in sorted(g.get("movimientos") or [], key=lambda x: str(x.get("fecha"))) if x.get("id") is not None]
        for mid in ids:
            fila = (m["id"] == mid) & (m["estado"] == "comprobado")
            if fila.any():
                m.loc[fila.idxmax(), "dev_monto"] += total
                break
    return m


def _dev_total(movs: pd.DataFrame) -> tuple[float, int]:
    if movs is None or len(movs) == 0 or "dev_monto" not in movs.columns:
        return 0.0, 0
    d = movs["dev_monto"].fillna(0.0)
    return round(float(d.sum()), 2), int((d > 0).sum())


def cuadre(movs: pd.DataFrame) -> dict[str, Any]:
    """comprobados + no necesarios + sin comprobar + pendientes debe ser igual al total del estado de cuenta.
    Si `movs` trae `dev_monto` (ver con_devolucion), ese monto pasa de comprobados a pendientes."""
    n_tot = int(len(movs))
    m_tot = round(float(movs["monto"].abs().sum()), 2) if n_tot else 0.0
    por: dict[str, dict[str, float]] = {}
    for est, _ in ESTADOS_CUADRE:
        sub = movs[movs["estado"] == est] if n_tot else movs
        por[est] = {"n": int(len(sub)), "monto": round(float(sub["monto"].abs().sum()), 2) if len(sub) else 0.0}
    dev_m, dev_n = _dev_total(movs)
    if dev_m:
        por["comprobado"]["monto"] = round(por["comprobado"]["monto"] - dev_m, 2)
        por["en_espera"]["monto"] = round(por["en_espera"]["monto"] + dev_m, 2)
    suma_n = sum(v["n"] for v in por.values())
    suma_m = round(sum(v["monto"] for v in por.values()), 2)
    return {"por_estado": por, "n_total": n_tot, "monto_total": m_tot, "n_suma": suma_n, "monto_suma": suma_m,
            "cuadra": suma_n == n_tot and abs(suma_m - m_tot) < 0.005,
            "dif_n": n_tot - suma_n, "dif_monto": round(m_tot - suma_m, 2),
            "devolucion": {"n": dev_n, "monto": dev_m}}


def saldo_final(movs: pd.DataFrame) -> float | None:
    """Saldo de la cuenta tras el último movimiento del estado de cuenta (None si no hay saldos).
    Con varios movimientos en la última fecha, toma el que no antecede a ningún otro (saldo_n = saldo_m + monto_n)."""
    if movs is None or len(movs) == 0 or "saldo" not in movs.columns:
        return None
    m = movs.copy()
    m["saldo"] = pd.to_numeric(m["saldo"], errors="coerce")
    m = m[m["saldo"].notna()]
    if m.empty:
        return None
    ultima = m[m["fecha"] == m["fecha"].max()]
    if len(ultima) > 1:
        filas = list(ultima.itertuples())
        finales = [a for a in filas
                   if not any(abs(float(b.saldo) - (float(a.saldo) + float(b.monto))) < 0.005 for b in filas if b is not a)]
        if len(finales) == 1:
            return round(float(finales[0].saldo), 2)
    return round(_num(ultima.iloc[-1]["saldo"]), 2)


def resumen_tarjeta(cu: dict, balance: float | None, limite: float | None) -> dict:
    """Resumen de la tarjeta: comprobados + pendientes (+ sin comprobar) = subtotal; + balance = suma; diferencia = límite − suma.
    `cu` es el resultado de cuadre(con_devolucion(...)); `limite` es el límite de la cuenta (Total card)."""
    por = cu["por_estado"]
    comp = round(por["comprobado"]["monto"], 2)
    pend = round(por["en_espera"]["monto"], 2)
    sin = round(por["pendiente"]["monto"], 2)
    subtotal = round(comp + pend + sin, 2)
    suma = round(subtotal + (balance or 0.0), 2)
    lim = float(limite) if limite else None
    return {"comprobados": comp, "pendientes": pend, "sin_comprobar": sin, "subtotal": subtotal,
            "balance": balance, "suma": suma, "limite": lim,
            "diferencia": round(lim - suma, 2) if lim is not None else None}


def acumulado_pagos(pagos: list[dict]) -> list[dict]:
    """Pagos por mes de aplicación: cuántos, cuánto se pagó en el mes y el acumulado corrido (de lo más antiguo a lo más reciente)."""
    por: dict[str, list[dict]] = {}
    for p in pagos:
        if p.get("anulado"):
            continue
        por.setdefault(str(p["mes"]), []).append(p)
    out, acum = [], 0.0
    for mes in sorted(por):
        m = round(sum(float(p["monto"]) for p in por[mes]), 2)
        acum = round(acum + m, 2)
        out.append({"mes": mes, "n": len(por[mes]), "monto": m, "acumulado": acum})
    return out


def disponibilidad(movs: pd.DataFrame, pagos: list[dict], corte, limite: float | None) -> dict:
    """Cruce de fondos de la cuenta a una fecha de corte (movimientos y pagos con fecha ≤ corte).
    gasto_neto = comprobados + pendientes + sin comprobar, SIN los «no necesarios».
    por_reponer = gasto_neto − pagos acumulados (negativo: hay fondos de sobra).
    saldo = saldo de la tarjeta tras el último movimiento a la fecha; gastado_limite = límite − saldo."""
    corte_s = str(corte)
    m = movs.copy() if movs is not None else pd.DataFrame(columns=["fecha", "monto", "estado", "saldo"])
    if len(m):
        m = m[m["fecha"].astype(str) <= corte_s]
    por: dict[str, float] = {}
    for est in ("comprobado", "en_espera", "pendiente"):
        sub = m[m["estado"] == est] if len(m) else m
        por[est] = round(float(sub["monto"].abs().sum()), 2) if len(sub) else 0.0
    no_nec = round(float(m[m["estado"] == "no_necesario"]["monto"].abs().sum()), 2) if len(m) else 0.0
    gasto = round(sum(por.values()), 2)
    pagado = round(sum(float(p["monto"]) for p in pagos if not p.get("anulado") and str(p["fecha_pago"]) <= corte_s), 2)
    saldo = saldo_final(m) if len(m) else None
    lim = float(limite) if limite else None
    return {"corte": corte_s, "por_estado": por, "no_necesarios": no_nec, "gasto_neto": gasto, "pagado": pagado,
            "por_reponer": round(gasto - pagado, 2), "saldo": saldo, "limite": lim,
            "gastado_limite": round(lim - saldo, 2) if lim is not None and saldo is not None else None}


def _es_abono(monto: float, descripcion) -> bool:
    """Abono = monto positivo, o un movimiento cuyo concepto dice «abono»."""
    return monto > 0 or "abono" in str(descripcion or "").lower()


def saldo_disponible(movs: pd.DataFrame, pagos: list[dict], saldo_inicial: float, mes: str) -> dict:
    """Saldo disponible de la cuenta en el mes = saldo del primer día + pagos realizados (aplicados a ese mes) − gastos del estado de cuenta.
    Gastos = cargos (monto negativo o que no dicen «abono») SIN contar los «no necesarios»; los abonos del banco no suman.
    Regresa el resumen y `corrido` {id de movimiento: saldo tras ese movimiento (con los pagos hasta su fecha)}."""
    pagos_mes = sorted((p for p in pagos if not p.get("anulado") and str(p.get("mes")) == str(mes)), key=lambda p: str(p["fecha_pago"]))
    m = movs.copy() if movs is not None else pd.DataFrame(columns=["id", "fecha", "descripcion", "monto"])
    if len(m):
        m = m.sort_values(["fecha"], kind="stable")
    gastos = no_nec = 0.0
    n_gastos = n_no_nec = 0
    corrido: dict[str, float] = {}
    i_pago, pagado_hasta = 0, 0.0
    for fila in m.itertuples():
        while i_pago < len(pagos_mes) and str(pagos_mes[i_pago]["fecha_pago"]) <= str(fila.fecha):
            pagado_hasta += _num(pagos_mes[i_pago]["monto"]); i_pago += 1
        monto = _num(fila.monto)
        if not _es_abono(monto, fila.descripcion):
            if getattr(fila, "estado", None) == "no_necesario":
                no_nec += abs(monto); n_no_nec += 1
            else:
                gastos += abs(monto); n_gastos += 1
        corrido[fila.id] = round(float(saldo_inicial) + pagado_hasta - gastos, 2)
    total_pagos = round(sum(_num(p["monto"]) for p in pagos_mes), 2)
    return {"saldo_inicial": round(float(saldo_inicial), 2), "gastos": round(gastos, 2), "n_gastos": n_gastos,
            "no_necesarios": round(no_nec, 2), "n_no_necesarios": n_no_nec,
            "pagos": total_pagos, "n_pagos": len(pagos_mes),
            "saldo": round(float(saldo_inicial) + total_pagos - gastos, 2), "corrido": corrido}


def detalle_por_movimiento(solicitudes: list[dict], gastos: list[dict]) -> dict[str, dict]:
    """Para cada movimiento comprobado: concepto (emisor / concepto de la factura), solicitud, categoría y empleado."""
    sol = {s["id"]: s for s in solicitudes}
    out: dict[str, dict] = {}
    for g in gastos:
        if g.get("eliminado"):
            continue
        s = sol.get(g.get("solicitud_id"), {})
        info = {"descripcion": s.get("description") or "", "concepto": _conceptos([g]), "solicitud": f"#{s['numero']} · {s.get('description') or ''}".strip(" ·") if s.get("numero") is not None else "",
                "categoria": g.get("categoria") or s.get("category") or "", "empleado": s.get("employee_name") or ""}
        for mv in g.get("movimientos") or []:
            if mv.get("id") is not None:
                out[mv["id"]] = info
    return out


def overview_categorias(movs: pd.DataFrame) -> list[dict]:
    """Estado de cuenta resumido: comprobados por categoría + no necesarios + sin comprobar + pendientes.
    Las filas suman exactamente el total del estado de cuenta. Cada fila: rubro, grupo, n, monto."""
    filas: list[dict] = []
    if movs is None or len(movs) == 0:
        return filas
    comp = movs[movs["estado"] == "comprobado"]
    cat = comp["categoria"].fillna("").astype(str).str.strip().replace("", "Sin categoría")
    dev = comp["dev_monto"].fillna(0.0) if "dev_monto" in comp.columns else pd.Series(0.0, index=comp.index)
    for nombre, sub in comp.groupby(cat, sort=True):
        filas.append({"rubro": nombre, "grupo": "Comprobado", "n": int(len(sub)),
                      "monto": round(float(sub["monto"].abs().sum()) - float(dev.loc[sub.index].sum()), 2)})
    for est, nombre in ESTADOS_CUADRE[1:]:
        sub = movs[movs["estado"] == est]
        if len(sub):
            filas.append({"rubro": nombre, "grupo": nombre, "n": int(len(sub)), "monto": round(float(sub["monto"].abs().sum()), 2)})
        if est == "en_espera":
            dev_m, dev_n = _dev_total(movs)
            if dev_m:
                filas.append({"rubro": f"Pendientes · devolución del colaborador ({dev_n} gasto(s))", "grupo": "Pendientes", "n": 0, "monto": dev_m})
    return filas


def overview_estados(movs: pd.DataFrame, comprobacion_de: dict | None = None) -> list[dict]:
    """Estado de cuenta por tipo de comprobación: comprobados (con su desglose XML / manual), no necesarios,
    sin comprobar y pendientes. Las filas de nivel 0 suman el total. Cada fila: rubro, nivel (0 total / 1 detalle), n, monto."""
    filas: list[dict] = []
    if movs is None or len(movs) == 0:
        return filas
    comprobacion_de = comprobacion_de or {}
    dev_m, dev_n = _dev_total(movs)
    for est, nombre in ESTADOS_CUADRE:
        sub = movs[movs["estado"] == est]
        if len(sub):
            monto = round(float(sub["monto"].abs().sum()), 2)
            if est == "comprobado":
                monto = round(monto - dev_m, 2)
            filas.append({"rubro": nombre, "nivel": 0, "n": int(len(sub)), "monto": monto})
        if est == "comprobado" and len(sub):
            tipo = sub["solicitud_id"].map(lambda x: comprobacion_de.get(x) if comprobacion_de.get(x) in ("XML", "Manual", "XML + manual") else "Sin dato")
            dev = sub["dev_monto"].fillna(0.0) if "dev_monto" in sub.columns else pd.Series(0.0, index=sub.index)
            for t in ("XML", "Manual", "XML + manual", "Sin dato"):
                ss = sub[tipo == t]
                if len(ss):
                    filas.append({"rubro": f"↳ {t}", "nivel": 1, "n": int(len(ss)),
                                  "monto": round(float(ss["monto"].abs().sum()) - float(dev.loc[ss.index].sum()), 2)})
        if est == "en_espera" and dev_m:
            filas.append({"rubro": f"Pendientes · devolución del colaborador ({dev_n} gasto(s))", "nivel": 0, "n": 0, "monto": dev_m})
    return filas


# ----------------------------------------------------------------------
# Excel del mes
# ----------------------------------------------------------------------
# La hoja tiene dos columnas «No.» (solicitud y banco); internamente la segunda se llama «No. (gasto)».
COLUMNAS_COMPROBADOS = [
    "No.", "Applicant", "Category", "Description", "Linked Request No.", "Number of Days", "Total Number of People",
    "Employee Name", "Material", "Payment Date", "Expense Outflow Amt", "Propina", "Límite reembolsable (Travel Meal)", "No. (gasto)", "Invoice date", "CFDI Folio",
    "IVA", "ISR Retenido", "IVA Retenido", "ISH", "Reimbursement Cap (With IVA)", "Diferencia", "Tip sin comprobación", "Devolución sin comprobación", "Status",
    "Lote enviado a revisión", "Resultado de la revisión", "Monto revisado y aprobado para pago", "Fecha de pago", "Lote de pago",
    "Cómo se comprobó", "Detalle de la diferencia (tipo de cambio)", "Descripción del gasto (aplicante)",
]
_DINERO = {"Diferencia", "Tip sin comprobación", "Devolución sin comprobación", "Expense Outflow Amt", "Propina", "Límite reembolsable (Travel Meal)", "IVA", "ISR Retenido", "IVA Retenido", "ISH",
           "Reimbursement Cap (With IVA)", "Monto revisado y aprobado para pago"}


TOPE_TRAVEL_MEAL = 500.0   # tope por persona
PCT_TIP_TRAVEL_MEAL = 10.0  # +10 % si el gasto tiene propina


def limite_travel_meal(personas, con_tip: bool) -> float:
    """Límite reembolsable de un gasto «Travel Meal»: personas × 500, o personas × 500 × 1.10 si tiene propina."""
    base = max(int(_num(personas)), 0) * TOPE_TRAVEL_MEAL
    return round(base * (1 + PCT_TIP_TRAVEL_MEAL / 100) if con_tip else base, 2)


def _encabezado(c: str) -> str:
    return "No." if c == "No. (gasto)" else c


def _fecha_corta(valor: Any) -> str:
    if not valor:
        return ""
    try:
        d = pd.to_datetime(valor)
        if d.tzinfo is not None:
            d = d.tz_convert("America/Mexico_City")
        return d.strftime("%d/%m/%Y")
    except Exception:
        return str(valor)[:10]


def _ultimo_envio_por_gasto(envio_gastos: list[dict]) -> dict[str, dict]:
    ultimo: dict[str, dict] = {}
    for r in sorted(envio_gastos, key=lambda x: (x["envio_numero"], str(x["enviado_en"]))):
        ultimo[r["gasto_id"]] = r
    return ultimo


def filas_comprobados(solicitudes: list[dict], gastos: list[dict], envio_gastos: list[dict],
                      applicant: str) -> tuple[list[dict], list[bool]]:
    """Filas de la hoja «Comprobados»: una por factura. Los datos de la solicitud van en la primera fila de la
    solicitud y los del gasto/pago en la primera fila de cada gasto. Ordenadas por lote enviado y solicitud.
    Regresa (filas, resaltar) donde resaltar marca los gastos con diferencia."""
    sols = {s["id"]: s for s in solicitudes if not s.get("eliminado")}
    ultimo = _ultimo_envio_por_gasto(envio_gastos)

    def clave(g: dict) -> tuple:
        e = ultimo.get(g["id"])
        s = sols[g["solicitud_id"]]
        return (e["envio_numero"] if e else 10_000, int(s["numero"]), min((m["fecha"] for m in g.get("movimientos") or []), default=""))

    gs = [g for g in gastos if not g.get("eliminado") and g["solicitud_id"] in sols]
    gs.sort(key=clave)
    filas: list[dict] = []
    resaltar: list[bool] = []
    vistas: set[str] = set()
    con_limite: set[str] = set()   # solicitudes que ya muestran su límite Travel Meal (una sola vez por solicitud)
    tip_sol = {sid for sid in sols if any(_num(x.get("propina")) > 0 for x in gs if x["solicitud_id"] == sid)}
    for g in gs:
        s = sols[g["solicitud_id"]]
        e = ultimo.get(g["id"])
        if e:
            lote_env = f"Lote #{e['envio_numero']} – {_fecha_corta(e['enviado_en'])}"
            resultado = NOMBRE_RESULTADO.get(e["resultado"], e["resultado"])
        else:
            lote_env, resultado = "Por enviar", ""
        aprobado = e.get("monto_aprobado") if e else None
        pagado = bool(e and e.get("lote_estado") == "pagado")
        lote_pago = ""
        if e and e.get("lote_numero") is not None:
            lote_pago = f"Lote {int(e['lote_numero'])} · " + ("pagado" if pagado else "por pagar") + (f" · ref. {e['referencia_pago']}" if pagado and e.get("referencia_pago") else "")
        if not e:
            estatus = "por_enviar"
        elif e["resultado"] == "aprobado":
            estatus = "pagado" if pagado else "aprobado"
        else:
            estatus = e["resultado"]
        movs = sorted(g.get("movimientos") or [], key=lambda m: m["fecha"])
        fecha_pago_mov = movs[0]["fecha"] if movs else s["fecha"]
        facturas = g.get("facturas") or [None]
        primera_sol = s["id"] not in vistas
        vistas.add(s["id"])
        for j, f in enumerate(facturas):
            primera_gasto = j == 0
            fila = {c: None for c in COLUMNAS_COMPROBADOS}
            fila["_estatus"] = estatus
            fila["_gasto"] = g["id"]
            fila["Descripción del gasto (aplicante)"] = s.get("description") or ""   # en todas las filas, para filtrar y ordenar
            if primera_sol and primera_gasto:
                fila.update({
                    "No.": int(s["numero"]), "Applicant": applicant, "Category": s.get("category") or g.get("categoria") or "",
                    "Description": s.get("description") or "", "Linked Request No.": s.get("request_number") or "",
                    "Number of Days": s.get("number_of_days") or 0, "Total Number of People": s.get("number_of_people") or 0,
                    "Employee Name": s.get("employee_name") or "", "Material": g.get("material") or s.get("material") or "",
                    "Status": "Comprobado"})
            if primera_gasto:
                lim_tm = None
                if (g.get("categoria") or s.get("category")) == "Travel Meal" and s["id"] not in con_limite:
                    lim_tm = limite_travel_meal(s.get("number_of_people"), s["id"] in tip_sol)
                    con_limite.add(s["id"])
                fila.update({
                    "Payment Date": fecha_pago_mov, "Expense Outflow Amt": round(_num(g.get("monto_estado")), 2),
                    "Propina": _propina_comprobada(g), "No. (gasto)": int(s["numero"]),
                    "Límite reembolsable (Travel Meal)": lim_tm,
                    "Diferencia": _diferencia_gasto(g),
                    "Tip sin comprobación": _devuelto_por_tipo(g, "tip_sin_comprobacion"),
                    "Devolución sin comprobación": _devuelto_por_tipo(g, "sin_comprobacion_devolucion"),
                    "Detalle de la diferencia (tipo de cambio)": ("Dif. por tipo de cambio: " + str(g.get("detalle_tc") or "")) if g.get("dif_tc") else "",
                    "Lote enviado a revisión": lote_env, "Resultado de la revisión": resultado,
                    "Monto revisado y aprobado para pago": round(_num(aprobado), 2) if aprobado is not None else None,
                    "Fecha de pago": _fecha_corta(e.get("fecha_pago")) if pagado else "", "Lote de pago": lote_pago})
            if f is not None:
                fila.update({
                    "Invoice date": f.get("fecha_factura") or "", "CFDI Folio": f.get("uuid_cfdi") or "sin factura",
                    "IVA": round(_num(f.get("iva_aplicado") if f.get("iva_aplicado") is not None else f.get("iva")), 2),
                    "ISR Retenido": round(_num(f.get("isr_aplicado") if f.get("isr_aplicado") is not None else f.get("isr_retenido")), 2),
                    "IVA Retenido": round(_num(f.get("iva_ret_aplicado") if f.get("iva_ret_aplicado") is not None else f.get("iva_retenido")), 2),
                    "ISH": round(_num(f.get("ish_aplicado") if f.get("ish_aplicado") is not None else f.get("ish")), 2),
                    "Reimbursement Cap (With IVA)": round(_num(f.get("monto_aplicado")), 2),
                    "Cómo se comprobó": "XML" if tipo_factura(f) == "xml" else "Manual",
                    # Solo se muestran en el Excel del revisor (el del aplicante no usa estas columnas)
                    "Forma de pago": etiqueta_forma_pago(f.get("forma_pago")), "Combustible": f.get("combustible") or "",
                    "_alerta_efectivo": combustible_en_efectivo(f)})
            filas.append(fila)
            resaltar.append(bool(g.get("tiene_diferencia")))
    return filas, resaltar


def _diferencia_gasto(g: dict) -> float:
    """Cargo del estado de cuenta − facturas − propina (positivo: el cargo es mayor que lo facturado)."""
    if g.get("diferencia") is not None:
        return round(float(g["diferencia"]), 2)
    suma = sum(_num((f or {}).get("monto_aplicado")) for f in g.get("facturas") or [])
    return round(_num(g.get("monto_estado")) - suma - _num(g.get("propina")), 2)


def _num(x, defecto: float = 0.0) -> float:
    """Número seguro: None, texto vacío o NaN dan `defecto` (los datos de la base pueden traer campos vacíos)."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return defecto
    return defecto if v != v or v in (float("inf"), float("-inf")) else v


def _propina_comprobada(g: dict) -> float:
    """Propina con comprobante; la que quedó como «tip sin comprobación» no cuenta como propina."""
    p = _num(g.get("propina")) - _devuelto_por_tipo_bruto(g, "tip_sin_comprobacion")
    return round(max(p, 0.0), 2)


def _devuelto_por_tipo_bruto(g: dict, tipo: str) -> float:
    """Igual que _devuelto_por_tipo pero incluye devoluciones anuladas (la propina sigue sin comprobarse)."""
    return sum(_num(d.get("monto")) for d in g.get("devoluciones") or [] if d.get("tipo") == tipo)


def _devuelto_por_tipo(g: dict, tipo: str) -> float:
    """Monto que el colaborador debe devolver de un gasto, por tipo (tip sin comprobación / sin comprobación, devolución)."""
    return round(sum(_num(d.get("monto")) for d in g.get("devoluciones") or [] if d.get("tipo") == tipo), 2)


def _tabla_movs(movs: pd.DataFrame, estado: str, con_motivo: bool = False) -> pd.DataFrame:
    sub = movs[movs["estado"] == estado].sort_values(["fecha", "descripcion"]) if len(movs) else movs
    if estado == "no_necesario":
        return pd.DataFrame({"Fecha Estado": sub["fecha"], "Descripción Estado": sub["descripcion"], "Monto Estado": sub["monto"].abs()})
    cols = {"Fecha": sub["fecha"], "Descripción": sub["descripcion"], "Monto": sub["monto"], "Saldo": sub["saldo"]}
    if con_motivo:
        cols["Motivo (por qué está pendiente)"] = sub["motivo_espera"]
        hoy = datetime.date.today()
        cols["Días pendiente"] = [
            (hoy - pd.to_datetime(d).date()).days if pd.notna(d) and d else None
            for d in sub["espera_desde"]]
        # Movimiento pendiente cuyo motivo es una devolución: su monto es lo que el colaborador debe regresar.
        cols["Devolución del colaborador"] = [
            abs(float(m)) if "devoluc" in str(mot or "").lower().replace("ó", "o") else None
            for m, mot in zip(sub["monto"], sub["motivo_espera"])]
    return pd.DataFrame(cols)


TIPO_DEVOLUCION_TXT = {"tip_sin_comprobacion": "Tip sin comprobación", "sin_comprobacion_devolucion": "Sin comprobación, devolución"}


def _filas_devolucion_gastos(solicitudes: list[dict], gastos: list[dict]) -> list[dict]:
    """Devoluciones del colaborador (tip sin comprobación y gastos «sin comprobación, devolución») como renglones de «Pendientes».
    No son movimientos del banco: no entran al cuadre del estado de cuenta; van en su propia columna de monto."""
    sols = {x["id"]: x for x in solicitudes if not x.get("eliminado")}
    hoy = datetime.date.today()
    filas: list[dict] = []
    for g in gastos:
        if g.get("eliminado") or g["solicitud_id"] not in sols:
            continue
        sol = sols[g["solicitud_id"]]
        movs = sorted(m["fecha"] for m in g.get("movimientos") or [])
        for d in g.get("devoluciones") or []:
            devuelto = d.get("estado") == "devuelto"
            motivo = f"{TIPO_DEVOLUCION_TXT.get(d['tipo'], d['tipo'])}: el colaborador debe devolverlo a la cuenta de la empresa"
            if devuelto:
                motivo = f"{TIPO_DEVOLUCION_TXT.get(d['tipo'], d['tipo'])}: YA DEVUELTO el {_fecha_corta(d.get('devuelto_en'))} (ref. {d.get('devuelto_ref') or '—'})"
            creado = pd.to_datetime(d.get("creado_en"), errors="coerce", utc=True)
            filas.append({"Fecha": movs[0] if movs else sol["fecha"],
                          "Descripción": f"[Devolución del colaborador] Sol. #{int(sol['numero'])} · {sol.get('employee_name') or '—'} · {sol.get('description') or ''}",
                          "Monto": None, "Saldo": None, "Motivo (por qué está pendiente)": motivo,
                          "Días pendiente": None if devuelto or pd.isna(creado) else (hoy - creado.date()).days,
                          "Devolución del colaborador": round(float(d["monto"]), 2)})
    return filas


def _pendientes_con_devoluciones(pe: pd.DataFrame, solicitudes: list[dict], gastos: list[dict]) -> pd.DataFrame:
    extra = _filas_devolucion_gastos(solicitudes, gastos)
    if not extra:
        return pe
    return pd.concat([pe, pd.DataFrame(extra, columns=list(pe.columns))], ignore_index=True)


def _formato_comprobacion(wb, ws, col: int, n: int) -> None:
    """Sombrea la columna «Cómo se comprobó»: XML en azul, manual en naranja."""
    if n <= 0:
        return
    for texto, (fondo, color) in COLOR_COMPROBACION.items():
        ws.conditional_format(1, col, n, col, {"type": "cell", "criteria": "==", "value": f'"{texto}"',
                                               "format": wb.add_format({"bg_color": fondo, "font_color": color, "bold": True})})


def excel_mes(cuenta_nombre: str, periodo: str, applicant: str, movs: pd.DataFrame, solicitudes: list[dict],
              gastos: list[dict], envio_gastos: list[dict], envios_resumen: list[dict]) -> bytes:
    """Excel del mes: Comprobados (con la columna del lote enviado a revisión), No necesarios, Sin comprobar,
    Pendientes, Solicitudes abiertas y Resumen (cuadre + lotes enviados vs. aprobados)."""
    filas, resaltar = filas_comprobados(solicitudes, gastos, envio_gastos, applicant)
    df = pd.DataFrame(filas, columns=COLUMNAS_COMPROBADOS)
    out = BytesIO()
    with pd.ExcelWriter(out, engine="xlsxwriter") as w:
        wb = w.book
        head = wb.add_format({"bold": True, "bg_color": C_HEADER, "font_color": "white", "border": 1,
                              "align": "center", "valign": "vcenter", "text_wrap": True})
        head_gris = wb.add_format({"bold": True, "bg_color": "#374151", "font_color": "white", "border": 1,
                                   "align": "center", "valign": "vcenter", "text_wrap": True})
        dinero = wb.add_format({"num_format": FORMATO_DINERO})
        dinero_am = wb.add_format({"num_format": FORMATO_DINERO, "bg_color": C_AMARILLO})
        texto_am = wb.add_format({"bg_color": C_AMARILLO})
        negrita = wb.add_format({"bold": True})
        titulo = wb.add_format({"bold": True, "font_size": 14})
        total_f = wb.add_format({"bold": True, "num_format": FORMATO_DINERO, "top": 1})
        total_t = wb.add_format({"bold": True, "top": 1})
        ok_f = wb.add_format({"bold": True, "font_color": "#15803D"})
        mal_f = wb.add_format({"bold": True, "font_color": "#DC2626"})

        # ---- Comprobados ----
        df.to_excel(w, index=False, sheet_name="Comprobados", header=False, startrow=1)
        ws = w.sheets["Comprobados"]
        for i, c in enumerate(COLUMNAS_COMPROBADOS):
            ws.write(0, i, _encabezado(c), head_gris if i >= COLUMNAS_COMPROBADOS.index("Lote enviado a revisión") else head)
        anchos = {"No.": 6, "No. (gasto)": 6, "Applicant": 12, "Category": 20, "Description": 26, "Linked Request No.": 18, "Number of Days": 10,
                  "Total Number of People": 12, "Employee Name": 28, "Material": 12, "Payment Date": 13, "Invoice date": 13,
                  "CFDI Folio": 38, "Status": 13, "Lote enviado a revisión": 24, "Resultado de la revisión": 20,
                  "Fecha de pago": 13, "Lote de pago": 30, "Cómo se comprobó": 16, "Detalle de la diferencia (tipo de cambio)": 44,
                  "Descripción del gasto (aplicante)": 48}
        for i, c in enumerate(COLUMNAS_COMPROBADOS):
            ws.set_column(i, i, anchos.get(c, 16), dinero if c in _DINERO else None)
        ws.set_row(0, 42)
        ws.freeze_panes(1, 0)
        ws.autofilter(0, 0, max(len(df), 1), len(COLUMNAS_COMPROBADOS) - 1)
        _formato_comprobacion(wb, ws, COLUMNAS_COMPROBADOS.index("Cómo se comprobó"), len(df))
        for r, marcar in enumerate(resaltar, start=1):     # diferencia dentro de tolerancia: fila en amarillo tenue
            if not marcar:
                continue
            for i, c in enumerate(COLUMNAS_COMPROBADOS):
                v = df.iloc[r - 1, i]
                v = v.item() if hasattr(v, "item") else v
                if pd.isna(v):
                    ws.write_blank(r, i, None, texto_am)
                elif c in _DINERO:
                    ws.write_number(r, i, float(v), dinero_am)
                else:
                    ws.write(r, i, v, texto_am)
        # Totales al pie
        fin = len(df) + 2
        ws.write(fin, COLUMNAS_COMPROBADOS.index("Expense Outflow Amt") - 1, "Total", total_t)
        for c in ("Expense Outflow Amt", "Propina", "Reimbursement Cap (With IVA)", "Diferencia", "Tip sin comprobación",
                  "Devolución sin comprobación", "Monto revisado y aprobado para pago"):
            i = COLUMNAS_COMPROBADOS.index(c)
            col = xl_col_to_name(i)
            ws.write_formula(fin, i, f"=SUBTOTAL(109,{col}2:{col}{len(df) + 1})", total_f)

        # ---- No necesarios / Sin comprobar / Pendientes ----
        nn = _tabla_movs(movs, "no_necesario")
        nn.to_excel(w, index=False, sheet_name="No necesarios", header=False, startrow=1)
        sc = _tabla_movs(movs, "pendiente")
        sc.to_excel(w, index=False, sheet_name="Sin comprobar", header=False, startrow=1)
        pe = _pendientes_con_devoluciones(_tabla_movs(movs, "en_espera", con_motivo=True), solicitudes, gastos)
        pe.to_excel(w, index=False, sheet_name="Pendientes", header=False, startrow=1)
        for nombre, tabla, anchos_h in (("No necesarios", nn, [14, 46, 16]), ("Sin comprobar", sc, [14, 46, 16, 16]),
                                         ("Pendientes", pe, [14, 56, 16, 16, 60, 14, 20])):
            h = w.sheets[nombre]
            for i, c in enumerate(tabla.columns):
                h.write(0, i, c, head)
                h.set_column(i, i, anchos_h[i], dinero if c in ("Monto", "Monto Estado", "Saldo", "Devolución del colaborador") else None)
            h.freeze_panes(1, 0)
            h.autofilter(0, 0, max(len(tabla), 1), len(tabla.columns) - 1)
            if nombre == "Pendientes" and "Devolución del colaborador" in tabla.columns and len(tabla):
                j = list(tabla.columns).index("Devolución del colaborador")
                h.write(len(tabla) + 2, j - 1, "Total a devolver por el colaborador", total_t)
                h.write_formula(len(tabla) + 2, j, f"=SUBTOTAL(109,{xl_col_to_name(j)}2:{xl_col_to_name(j)}{len(tabla) + 1})", total_f)

        # ---- Solicitudes abiertas (bitácora sin gasto) ----
        con_gasto = {g["solicitud_id"] for g in gastos if not g.get("eliminado")}
        abiertas = [{"No.": int(s["numero"]), "Fecha": s["fecha"], "Category": s.get("category") or "", "Description": s.get("description") or "",
                     "Employee Name": s.get("employee_name") or "", "Linked Request No.": s.get("request_number") or "",
                     "Monto tentativo": float(s.get("monto_tentativo") or 0)}
                    for s in sorted(solicitudes, key=lambda x: int(x["numero"])) if not s.get("eliminado") and s["id"] not in con_gasto]
        sa = pd.DataFrame(abiertas, columns=["No.", "Fecha", "Category", "Description", "Employee Name", "Linked Request No.", "Monto tentativo"])
        sa.to_excel(w, index=False, sheet_name="Solicitudes sin comprobar", header=False, startrow=1)
        h = w.sheets["Solicitudes sin comprobar"]
        for i, c in enumerate(sa.columns):
            h.write(0, i, c, head)
            h.set_column(i, i, [6, 13, 22, 34, 28, 20, 16][i], dinero if c == "Monto tentativo" else None)

        # ---- Resumen ----
        rs = wb.add_worksheet("Resumen")
        rs.set_column(0, 0, 30); rs.set_column(1, 8, 17)
        rs.write(0, 0, f"Comprobación de caja chica · {cuenta_nombre} · {periodo}", titulo)
        rs.write(1, 0, f"Generado el {datetime.date.today().strftime('%d/%m/%Y')}")
        c = cuadre(con_devolucion(movs, gastos))
        rs.write(3, 0, "Cuadre del estado de cuenta", negrita)
        for i, t in enumerate(("Clasificación", "Movimientos", "Monto")):
            rs.write(4, i, t, head)
        fila = 5
        for est, nombre in ESTADOS_CUADRE:
            rs.write(fila, 0, nombre); rs.write_number(fila, 1, c["por_estado"][est]["n"]); rs.write_number(fila, 2, c["por_estado"][est]["monto"], dinero)
            fila += 1
        rs.write(fila, 0, "Suma de las 4 clasificaciones", total_t); rs.write_number(fila, 1, c["n_suma"], total_t); rs.write_number(fila, 2, c["monto_suma"], total_f)
        rs.write(fila + 1, 0, "Total del estado de cuenta", negrita); rs.write_number(fila + 1, 1, c["n_total"]); rs.write_number(fila + 1, 2, c["monto_total"], dinero)
        rs.write(fila + 2, 0, "Resultado", negrita)
        rs.write(fila + 2, 1, "✔ Cuadra" if c["cuadra"] else f"✘ No cuadra (dif. {c['dif_n']} mov. / {c['dif_monto']:,.2f})", ok_f if c["cuadra"] else mal_f)
        if c["devolucion"]["monto"]:
            rs.write(fila + 3, 0, f"Nota: «Pendientes» incluye {c['devolucion']['monto']:,.2f} de devolución del colaborador "
                                  f"({c['devolucion']['n']} gasto(s): tip sin comprobación / sin comprobación). Ese monto salió de «Comprobados».", negrita)

        fila += 5
        rs.write(fila, 0, "Lotes enviados a revisión", negrita)
        enc = ["Lote enviado", "Fecha de envío", "Gastos", "Monto enviado", "Monto revisado y aprobado para pago",
               "Devuelto", "En revisión", "Pagado", "Fecha de pago"]
        for i, t in enumerate(enc):
            rs.write(fila + 1, i, t, head)
        rs.set_row(fila + 1, 44)
        r = fila + 2
        for e in envios_resumen:
            rs.write(r, 0, f"Lote enviado #{e['numero']}"); rs.write(r, 1, _fecha_corta(e["enviado_en"]))
            rs.write_number(r, 2, int(_num(e.get("gastos_enviados"))))
            for i, k in enumerate(("monto_enviado", "monto_aprobado", "monto_devuelto", "monto_en_revision", "monto_pagado"), start=3):
                rs.write_number(r, i, _num(e.get(k)), dinero)
            if e.get("ultimo_pago"):
                p1, p2 = _fecha_corta(e.get("primer_pago")), _fecha_corta(e["ultimo_pago"])
                rs.write(r, 8, p1 if p1 == p2 else f"{p1} a {p2}")
            r += 1
        if envios_resumen:
            rs.write(r, 0, "Total", total_t); rs.write(r, 1, "", total_t)
            rs.write_number(r, 2, sum(int(_num(e.get("gastos_enviados"))) for e in envios_resumen), total_t)
            for i, k in enumerate(("monto_enviado", "monto_aprobado", "monto_devuelto", "monto_en_revision", "monto_pagado"), start=3):
                rs.write_number(r, i, sum(_num(e.get(k)) for e in envios_resumen), total_f)
            rs.write(r + 2, 0, "Un gasto devuelto y reenviado aparece en el lote donde se envió por primera vez como «devuelto» y de nuevo en el lote en que se reenvía.")
        else:
            rs.write(r, 0, "Aún no hay lotes enviados a revisión este mes.")
    return out.getvalue()


# ----------------------------------------------------------------------
# Excel completo del revisor (varias cuentas y meses, total o parcial)
# ----------------------------------------------------------------------
ESTATUS_GASTO = {"por_enviar": "Por enviar", "en_revision": "En revisión", "devuelto": "Devuelto",
                 "aprobado": "Aprobado · por pagar", "pagado": "Pagado"}


def excel_revisor(conjuntos: list[dict], hojas: set[str] | None = None, estatus: set[str] | None = None) -> bytes:
    """Excel con el desglose de comprobación de una o varias cuentas y meses.

    conjuntos: lista de {cuenta, periodo, applicant, movs, sols, gastos, env_g}.
    hojas: subconjunto de {'comprobados','no_necesarios','sin_comprobar','pendientes','resumen'} (por omisión, todas).
    estatus: de los comprobados, solo los gastos con estos estatus (claves de ESTATUS_GASTO); por omisión, todos."""
    hojas = hojas or {"comprobados", "no_necesarios", "sin_comprobar", "pendientes", "resumen"}
    estatus = estatus or set(ESTATUS_GASTO)
    cols_c = ["Cuenta", "Mes", *COLUMNAS_COMPROBADOS, "Forma de pago", "Combustible", "Estatus del gasto"]
    filas_c: list[dict] = []
    marcar: list[bool] = []
    efectivo: list[bool] = []      # combustible pagado en efectivo → fila en rojo
    resumen_filas: list[dict] = []
    nn, sc, pe = [], [], []
    resumenes_tarjeta: list[tuple[str, str, dict]] = []
    for c in conjuntos:
        filas, resaltar = filas_comprobados(c["sols"], c["gastos"], c["env_g"], c.get("applicant") or "")
        por_gasto: dict[str, tuple[str, float]] = {}
        for f, r in zip(filas, resaltar):
            if f["_estatus"] not in estatus:
                continue
            f = {**f, "Cuenta": c["cuenta"], "Mes": c["periodo"], "Estatus del gasto": ESTATUS_GASTO.get(f["_estatus"], f["_estatus"])}
            filas_c.append(f)
            marcar.append(r)
            efectivo.append(bool(f.get("_alerta_efectivo")))
            if f.get("Expense Outflow Amt") is not None:
                por_gasto[f["_gasto"]] = (f["_estatus"], float(f["Expense Outflow Amt"]))
        cu = cuadre(con_devolucion(c["movs"], c["gastos"]))
        rt = resumen_tarjeta(cu, saldo_final(c["movs"]), c.get("limite"))
        resumenes_tarjeta.append((c["cuenta"], c["periodo"], rt))
        fila = {"Cuenta": c["cuenta"], "Mes": c["periodo"]}
        for est, nombre in ESTADOS_CUADRE:
            fila[f"{nombre} (mov.)"] = cu["por_estado"][est]["n"]
            fila[f"{nombre} ($)"] = cu["por_estado"][est]["monto"]
        fila["Pendientes: devolución del colaborador ($)"] = cu["devolucion"]["monto"]
        fila["Balance ($)"] = rt["balance"]
        fila["Total card / límite ($)"] = rt["limite"]
        fila["Diferencia vs. tarjeta ($)"] = rt["diferencia"]
        fila["Total (mov.)"] = cu["n_total"]
        fila["Total ($)"] = cu["monto_total"]
        fila["Cuadra"] = "Sí" if cu["cuadra"] else "No"
        for k, nombre in ESTATUS_GASTO.items():
            fila[f"Gastos {nombre.lower()} ($)"] = round(sum(m for e, m in por_gasto.values() if e == k), 2)
        resumen_filas.append(fila)
        for lista, est, con_motivo in ((nn, "no_necesario", False), (sc, "pendiente", False), (pe, "en_espera", True)):
            t = _tabla_movs(c["movs"], est, con_motivo)
            if len(t):
                t.insert(0, "Mes", c["periodo"]); t.insert(0, "Cuenta", c["cuenta"])
                if "nota_revisor" in c["movs"].columns:
                    sub = c["movs"][c["movs"]["estado"] == est].sort_values(["fecha", "descripcion"])
                    t["Nota del revisor"] = sub["nota_revisor"].values
                lista.append(t)
        # Devoluciones del colaborador por gastos (tip sin comprobación, sin comprobación) → también en «Pendientes»
        extra = _filas_devolucion_gastos(c["sols"], c["gastos"])
        if extra:
            tx = pd.DataFrame(extra)
            tx.insert(0, "Mes", c["periodo"]); tx.insert(0, "Cuenta", c["cuenta"])
            tx["Nota del revisor"] = ""
            pe.append(tx)

    out = BytesIO()
    with pd.ExcelWriter(out, engine="xlsxwriter") as w:
        wb = w.book
        head = wb.add_format({"bold": True, "bg_color": C_HEADER, "font_color": "white", "border": 1, "align": "center", "valign": "vcenter", "text_wrap": True})
        head_gris = wb.add_format({"bold": True, "bg_color": "#374151", "font_color": "white", "border": 1, "align": "center", "valign": "vcenter", "text_wrap": True})
        dinero = wb.add_format({"num_format": FORMATO_DINERO})
        dinero_am = wb.add_format({"num_format": FORMATO_DINERO, "bg_color": C_AMARILLO})
        texto_am = wb.add_format({"bg_color": C_AMARILLO})
        titulo = wb.add_format({"bold": True, "font_size": 14})
        escritas = 0
        if "comprobados" in hojas:
            df = pd.DataFrame(filas_c, columns=cols_c)
            df.to_excel(w, index=False, sheet_name="Comprobados", header=False, startrow=1)
            ws = w.sheets["Comprobados"]
            ini_gris = cols_c.index("Lote enviado a revisión")
            for i, c in enumerate(cols_c):
                ws.write(0, i, _encabezado(c), head_gris if i >= ini_gris else head)
            for i, c in enumerate(cols_c):
                ws.set_column(i, i, {"Cuenta": 16, "Mes": 9, "Estatus del gasto": 22, "Forma de pago": 26, "Combustible": 18}.get(c, 14 if c in _DINERO else {
                    "No.": 6, "No. (gasto)": 6, "Description": 26, "Employee Name": 28, "CFDI Folio": 38, "Lote enviado a revisión": 24,
                    "Resultado de la revisión": 20, "Lote de pago": 30, "Category": 20, "Detalle de la diferencia (tipo de cambio)": 44, "Descripción del gasto (aplicante)": 48}.get(c, 14)), dinero if c in _DINERO else None)
            ws.set_row(0, 42)
            ws.freeze_panes(1, 2)
            ws.autofilter(0, 0, max(len(df), 1), len(cols_c) - 1)
            _formato_comprobacion(wb, ws, cols_c.index("Cómo se comprobó"), len(df))
            dinero_rj = wb.add_format({"num_format": FORMATO_DINERO, "bg_color": C_ROJO, "font_color": "#7F1D1D", "bold": True})
            texto_rj = wb.add_format({"bg_color": C_ROJO, "font_color": "#7F1D1D", "bold": True})
            for r, (m, ef) in enumerate(zip(marcar, efectivo), start=1):
                if not (m or ef):
                    continue
                f_txt, f_din = (texto_rj, dinero_rj) if ef else (texto_am, dinero_am)    # el rojo (efectivo) pesa más que el amarillo (diferencia)
                for i, c in enumerate(cols_c):
                    v = df.iloc[r - 1, i]
                    v = v.item() if hasattr(v, "item") else v
                    if pd.isna(v):
                        ws.write_blank(r, i, None, f_txt)
                    elif c in _DINERO:
                        ws.write_number(r, i, float(v), f_din)
                    else:
                        ws.write(r, i, v, f_txt)
            ws.write(len(df) + 1, 0, "Fila en ROJO: combustible (Magna / Premium / Diésel) pagado en efectivo. Fila en amarillo: diferencia dentro de la tolerancia.",
                     wb.add_format({"italic": True, "font_color": "#7F1D1D"}))
            # Resumen de la tarjeta (uno por cuenta y mes) al pie de la hoja
            fila_x = len(df) + 3
            lbl = wb.add_format({"bold": True}); lbl_g = wb.add_format({"bold": True, "top": 1})
            val = wb.add_format({"num_format": FORMATO_DINERO}); val_g = wb.add_format({"bold": True, "top": 1, "num_format": FORMATO_DINERO})
            tit = wb.add_format({"bold": True, "bg_color": "#E5E7EB", "border": 1})
            for cta_n, mes_n, rt in resumenes_tarjeta:
                ws.merge_range(fila_x, 0, fila_x, 3, f"Resumen de la tarjeta · {cta_n} · {mes_n}", tit)
                lineas = [("Total comprobados", rt["comprobados"], False), ("PENDIENTE DE REEMBOLSO", rt["pendientes"], False)]
                if rt["sin_comprobar"]:
                    lineas.append(("SIN COMPROBAR", rt["sin_comprobar"], False))
                r0 = fila_x + 1
                for k, (n, v, _) in enumerate(lineas):
                    ws.merge_range(r0 + k, 0, r0 + k, 2, n, lbl); ws.write_number(r0 + k, 3, v, val)
                r = r0 + len(lineas)
                ws.merge_range(r, 0, r, 2, "Subtotal", lbl_g); ws.write_formula(r, 3, f"=SUM(D{r0 + 1}:D{r})", val_g, rt["subtotal"])
                if rt["balance"] is not None:
                    ws.merge_range(r + 1, 0, r + 1, 2, "BALANCE (saldo de la cuenta)", lbl); ws.write_number(r + 1, 3, rt["balance"], val)
                    ws.merge_range(r + 2, 0, r + 2, 2, "Subtotal + balance", lbl); ws.write_formula(r + 2, 3, f"=D{r + 1}+D{r + 2}", val, rt["suma"])
                    r += 2
                if rt["limite"] is not None:
                    ws.merge_range(r + 1, 0, r + 1, 2, "DIFERENCIA", lbl); ws.write_formula(r + 1, 3, f"=D{r + 3}-D{r + 1}", val, rt["diferencia"])
                    ws.merge_range(r + 2, 0, r + 2, 2, "Total card (límite)", lbl_g); ws.write_number(r + 2, 3, rt["limite"], val_g)
                    r += 2
                fila_x = r + 3
            escritas += 1
        for clave, nombre, listas, anchos in (
                ("no_necesarios", "No necesarios", nn, {"Cuenta": 16, "Mes": 9, "Fecha Estado": 14, "Descripción Estado": 46, "Monto Estado": 16, "Nota del revisor": 40}),
                ("sin_comprobar", "Sin comprobar", sc, {"Cuenta": 16, "Mes": 9, "Fecha": 14, "Descripción": 46, "Monto": 16, "Saldo": 16, "Nota del revisor": 40}),
                ("pendientes", "Pendientes", pe, {"Cuenta": 16, "Mes": 9, "Fecha": 14, "Descripción": 46, "Monto": 16, "Saldo": 16,
                                                  "Motivo (por qué está pendiente)": 60, "Días pendiente": 14, "Devolución del colaborador": 20, "Nota del revisor": 40})):
            if clave not in hojas:
                continue
            t = pd.concat(listas, ignore_index=True) if listas else pd.DataFrame(columns=["Cuenta", "Mes", "Fecha", "Descripción", "Monto"])
            t.to_excel(w, index=False, sheet_name=nombre, header=False, startrow=1)
            h = w.sheets[nombre]
            for i, c in enumerate(t.columns):
                h.write(0, i, c, head)
                h.set_column(i, i, anchos.get(c, 14), dinero if c in ("Monto", "Monto Estado", "Saldo", "Devolución del colaborador") else None)
            h.freeze_panes(1, 0)
            h.autofilter(0, 0, max(len(t), 1), len(t.columns) - 1)
            if nombre == "Pendientes" and "Devolución del colaborador" in t.columns and len(t):
                j = list(t.columns).index("Devolución del colaborador")
                tot_pe = wb.add_format({"bold": True, "top": 1, "num_format": FORMATO_DINERO})
                h.write(len(t) + 2, j - 1, "Total a devolver por el colaborador", wb.add_format({"bold": True, "top": 1}))
                h.write_formula(len(t) + 2, j, f"=SUBTOTAL(109,{xl_col_to_name(j)}2:{xl_col_to_name(j)}{len(t) + 1})", tot_pe)
            escritas += 1
        if "resumen" in hojas or escritas == 0:
            rs = pd.DataFrame(resumen_filas)
            rs.to_excel(w, index=False, sheet_name="Resumen", startrow=3)
            h = w.sheets["Resumen"]
            h.write(0, 0, "Comprobación de caja chica · desglose del revisor", titulo)
            h.write(1, 0, f"Generado el {datetime.date.today().strftime('%d/%m/%Y')} · {len(conjuntos)} cuenta(s)/mes(es)")
            for i, c in enumerate(rs.columns):
                h.write(3, i, c, head)
                h.set_column(i, i, 16 if i < 2 else 15, dinero if "($)" in c else None)
            h.set_row(3, 44)
            if len(rs):
                fin = len(rs) + 4
                tot = wb.add_format({"bold": True, "top": 1, "num_format": FORMATO_DINERO})
                tot_t = wb.add_format({"bold": True, "top": 1})
                h.write(fin, 0, "Total", tot_t)
                for i, c in enumerate(rs.columns):
                    if i < 2 or c == "Cuadra":
                        continue
                    col = xl_col_to_name(i)
                    h.write_formula(fin, i, f"=SUM({col}5:{col}{fin})", tot if "($)" in c else tot_t)
    return out.getvalue()


# ----------------------------------------------------------------------
# Búsqueda del aplicante (todos los meses de su cuenta)
# ----------------------------------------------------------------------
COLUMNAS_BUSQUEDA = ["Tipo", "Mes", "Fecha", "Sol. #", "Descripción", "Concepto", "Empleado", "Categoría", "Request", "Monto",
                     "UUID", "Cómo se comprobó", "Estado", "Lote enviado", "Resultado de la revisión", "Lote de pago",
                     "Fecha de pago", "Referencia de pago"]


def filas_busqueda(solicitudes: list[dict], gastos: list[dict], movs: pd.DataFrame, envio_gastos: list[dict],
                   etiqueta_periodo: dict[str, str]) -> list[dict]:
    """Un renglón por solicitud (con o sin gasto) y por cada movimiento del banco que no está comprobado,
    de todos los meses; sirve para buscar un pago por monto, concepto, request, empleado o categoría."""
    sols = {s["id"]: s for s in solicitudes if not s.get("eliminado")}
    por_sol: dict[str, list[dict]] = {}
    for g in gastos:
        if not g.get("eliminado") and g["solicitud_id"] in sols:
            por_sol.setdefault(g["solicitud_id"], []).append(g)
    ultimo = _ultimo_envio_por_gasto(envio_gastos)
    filas: list[dict] = []
    for sid, s in sols.items():
        gs = por_sol.get(sid, [])
        base = {"Mes": etiqueta_periodo.get(s.get("periodo_id"), str(s["fecha"])[:7]), "Sol. #": int(s["numero"]),
                "Descripción": s.get("description") or "", "Empleado": s.get("employee_name") or "",
                "Categoría": s.get("category") or "", "Request": s.get("request_number") or ""}
        if not gs:
            filas.append({**base, "Tipo": "Solicitud sin comprobar", "Fecha": str(s["fecha"])[:10], "Concepto": "",
                          "Monto": round(float(s.get("monto_tentativo") or 0), 2), "UUID": "", "Cómo se comprobó": "",
                          "Estado": "Sin comprobar", "Lote enviado": "", "Resultado de la revisión": "", "Lote de pago": "",
                          "Fecha de pago": "", "Referencia de pago": ""})
            continue
        es = [ultimo[g["id"]] for g in gs if g["id"] in ultimo]
        e = max(es, key=lambda x: x["envio_numero"]) if es else None
        pagado = bool(e and e.get("lote_estado") == "pagado")
        uuids = [f["uuid_cfdi"] for g in gs for f in g.get("facturas") or [] if f.get("uuid_cfdi")]
        fechas = [m["fecha"] for g in gs for m in g.get("movimientos") or []]
        filas.append({
            **base, "Tipo": "Gasto comprobado", "Fecha": min(fechas) if fechas else str(s["fecha"])[:10], "Concepto": _conceptos(gs),
            "Categoría": gs[0].get("categoria") or base["Categoría"],
            "Monto": round(sum(float(g["monto_estado"]) for g in gs), 2), "UUID": ", ".join(uuids),
            "Cómo se comprobó": tipo_comprobacion(gs), "Estado": SITUACION_SOLICITUD.get(s["estado"], s["estado"]),
            "Lote enviado": f"#{e['envio_numero']} – {_fecha_corta(e['enviado_en'])}" if e else "Por enviar",
            "Resultado de la revisión": NOMBRE_RESULTADO.get(e["resultado"], e["resultado"]) if e else "",
            "Lote de pago": (f"Lote {int(e['lote_numero'])} · " + ("pagado" if pagado else "por pagar")) if e and e.get("lote_numero") is not None else "",
            "Fecha de pago": _fecha_corta(e.get("fecha_pago")) if pagado else "",
            "Referencia de pago": (e.get("referencia_pago") or "") if pagado else ""})
    if movs is not None and len(movs):
        for r in movs.itertuples():
            if r.estado == "comprobado":
                continue
            estado = {"no_necesario": "No necesario", "en_espera": "Pendiente"}.get(r.estado, "Sin comprobar")
            motivo = getattr(r, "motivo_espera", None)
            filas.append({"Tipo": "Movimiento del banco", "Mes": etiqueta_periodo.get(r.periodo_id, str(r.fecha)[:7]), "Fecha": str(r.fecha)[:10],
                          "Sol. #": None, "Descripción": r.descripcion, "Concepto": str(motivo) if isinstance(motivo, str) and motivo else "",
                          "Empleado": "", "Categoría": "", "Request": "", "Monto": round(abs(float(r.monto)), 2), "UUID": "",
                          "Cómo se comprobó": "", "Estado": estado, "Lote enviado": "", "Resultado de la revisión": "", "Lote de pago": "",
                          "Fecha de pago": "", "Referencia de pago": ""})
    filas.sort(key=lambda f: (str(f["Fecha"]), f["Sol. #"] or 0), reverse=True)
    return filas


def excel_tabla(tabla: pd.DataFrame, nombre_hoja: str = "Resultados") -> bytes:
    """Excel simple de una tabla (resultados de una búsqueda)."""
    out = BytesIO()
    with pd.ExcelWriter(out, engine="xlsxwriter") as w:
        tabla.to_excel(w, index=False, sheet_name=nombre_hoja)
        h = w.sheets[nombre_hoja]
        head = w.book.add_format({"bold": True, "bg_color": C_HEADER, "font_color": "white", "border": 1, "align": "center", "text_wrap": True})
        dinero = w.book.add_format({"num_format": FORMATO_DINERO})
        for i, c in enumerate(tabla.columns):
            h.write(0, i, c, head)
            h.set_column(i, i, 16 if c != "Descripción" else 34, dinero if c == "Monto" else None)
        h.freeze_panes(1, 0)
        h.autofilter(0, 0, max(len(tabla), 1), len(tabla.columns) - 1)
    return out.getvalue()
