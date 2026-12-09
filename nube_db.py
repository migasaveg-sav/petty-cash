"""Capa de datos del Petty Cash en la nube (Supabase).

Todas las funciones reciben el cliente de Supabase `sb` ya autenticado con el
usuario (los permisos por cuenta los aplica la base de datos, no esta capa).
No importa Streamlit: se puede probar fuera de la interfaz.

Convención: los errores de la base de datos se convierten en `ErrorNube` con un
mensaje en español listo para mostrar al usuario.
"""
from __future__ import annotations

import datetime
import re
import uuid
from typing import Any

import pandas as pd
from postgrest.exceptions import APIError

BUCKET = "comprobantes"
_PAGINA = 1000


class ErrorNube(Exception):
    """Error de base de datos / red con mensaje amable para el usuario.
    `uuid_repetido`: UUID de CFDI que provocó el error de duplicado (si aplica)."""
    uuid_repetido: str | None = None


# ----------------------------------------------------------------------
# Utilidades
# ----------------------------------------------------------------------
def _mensaje(e: Exception) -> str:
    if isinstance(e, APIError):
        msg = (getattr(e, "message", None) or str(e) or "").strip()
        if "facturas_uuid_unico" in msg or "facturas_uuid_unico" in str(e):
            return "Una de las facturas (UUID) ya fue usada en otro gasto."
        if "row-level security" in msg:
            return "No tienes permiso para hacer este cambio (o el registro está bloqueado)."
        if "permission denied" in msg:
            return "No tienes permiso para esta operación."
        return msg or "Error de base de datos."
    texto = str(e)
    if "JWT" in texto or "expired" in texto.lower():
        return "Tu sesión expiró. Vuelve a iniciar sesión."
    return texto or e.__class__.__name__


def _ejecutar(consulta) -> Any:
    import time
    for intento in range(3):
        try:
            return consulta.execute().data
        except APIError as e:
            # Respuesta que no es JSON de error de PostgREST (gateway 502/520, corte de red momentáneo): se reintenta.
            txt = (str(e) + " " + (getattr(e, "message", "") or "")).lower()
            transitorio = "json could not be generated" in txt or "<html" in txt or "bad gateway" in txt or "timeout" in txt
            if transitorio and intento < 2:
                time.sleep(0.7 * (intento + 1))
                continue
            err = ErrorNube(_mensaje(e))
            m_uuid = re.search(r"\(uuid_cfdi\)=\(([^)]+)\)", f"{getattr(e, 'details', '') or ''} {e}")
            if m_uuid and "facturas_uuid_unico" in f"{e} {getattr(e, 'message', '')}":
                err.uuid_repetido = m_uuid.group(1).strip()
            raise err from e
        except ErrorNube:
            raise
        except Exception as e:  # red, timeout, token...
            if intento < 2 and "remote" in str(e).lower() + e.__class__.__name__.lower():
                time.sleep(0.7 * (intento + 1))
                continue
            raise ErrorNube(_mensaje(e)) from e


def _paginado(construir) -> list[dict]:
    """`construir()` debe regresar un query builder NUEVO (select ya aplicado).
    Pagina de 1000 en 1000 para no truncar resultados grandes."""
    filas: list[dict] = []
    inicio = 0
    while True:
        lote = _ejecutar(construir().range(inicio, inicio + _PAGINA - 1)) or []
        filas.extend(lote)
        if len(lote) < _PAGINA:
            return filas
        inicio += _PAGINA


# ----------------------------------------------------------------------
# Sesión y perfil
# ----------------------------------------------------------------------
def iniciar_sesion(sb, email: str, password: str) -> str:
    """Regresa el id del usuario. Lanza ErrorNube si las credenciales no sirven."""
    try:
        resp = sb.auth.sign_in_with_password({"email": email.strip(), "password": password})
    except Exception as e:
        texto = str(e)
        bajo = texto.lower()
        if "invalid login credentials" in bajo or "invalid_credentials" in bajo:
            raise ErrorNube("Correo o contraseña incorrectos.") from e
        if "not confirmed" in bajo:
            raise ErrorNube("El correo aún no está confirmado. En Supabase marca el usuario como confirmado.") from e
        raise ErrorNube("No se pudo iniciar sesión por un problema de conexión o configuración "
                        f"(revisa SUPABASE_URL y SUPABASE_KEY en Secrets). Detalle: {texto[:200]}") from e
    if not getattr(resp, "user", None):
        raise ErrorNube("Correo o contraseña incorrectos.")
    return str(resp.user.id)


def cerrar_sesion(sb) -> None:
    try:
        sb.auth.sign_out()
    except Exception:
        pass


def sesion_vigente(sb) -> bool:
    """True si hay sesión; refresca el token si ya venció."""
    try:
        return sb.auth.get_session() is not None
    except Exception:
        return False


def cargar_perfil(sb, user_id: str) -> dict | None:
    filas = _ejecutar(sb.table("perfiles").select("*").eq("id", user_id))
    return filas[0] if filas else None


def cargar_cuenta(sb, cuenta_id: str) -> dict | None:
    filas = _ejecutar(sb.table("cuentas").select("*").eq("id", cuenta_id))
    return filas[0] if filas else None


def listar_cuentas(sb) -> list[dict]:
    return _ejecutar(sb.table("cuentas").select("*").order("nombre")) or []


def cuentas_de_consulta(sb) -> list[dict]:
    """Cuentas que el usuario de consulta tiene asignadas."""
    return _ejecutar(sb.rpc("cuentas_de_consulta", {})) or []


def fijar_cuenta_activa(sb, cuenta_id: str) -> None:
    _ejecutar(sb.rpc("fijar_cuenta_activa", {"p_cuenta": cuenta_id}))


def tolerancia(sb, por_defecto: float = 0.50) -> float:
    filas = _ejecutar(sb.table("configuracion").select("valor").eq("clave", "diferencia_aceptable"))
    return float(filas[0]["valor"]) if filas else por_defecto


# ----------------------------------------------------------------------
# Periodos
# ----------------------------------------------------------------------
def obtener_o_crear_periodo(sb, anio: int, mes: int) -> str:
    return _ejecutar(sb.rpc("obtener_o_crear_periodo", {"p_anio": anio, "p_mes": mes}))


def listar_periodos(sb) -> list[dict]:
    return _ejecutar(sb.table("periodos").select("*").order("anio", desc=True).order("mes", desc=True)) or []


def etiqueta_periodo(p: dict) -> str:
    return f"{p['anio']}-{int(p['mes']):02d}"


def estado_cierre(sb, cuenta_id: str) -> dict[str, str]:
    """{periodo_id: 'abierto'|'cerrado'} para la cuenta."""
    filas = _ejecutar(sb.table("periodos_cuenta").select("periodo_id,estado").eq("cuenta_id", cuenta_id)) or []
    return {f["periodo_id"]: f["estado"] for f in filas}


def saldo_inicial(sb, cuenta_id: str, periodo_id: str) -> float | None:
    """Saldo inicial del mes de la cuenta (script 019). None si no se ha fijado o aún no existe la columna."""
    try:
        filas = _ejecutar(sb.table("periodos_cuenta").select("saldo_inicial").eq("cuenta_id", cuenta_id).eq("periodo_id", periodo_id)) or []
    except Exception:
        return None
    v = filas[0].get("saldo_inicial") if filas else None
    return float(v) if v is not None else None


def fijar_saldo_inicial(sb, cuenta_id: str, periodo_id: str, saldo: float) -> None:
    _ejecutar(sb.rpc("fijar_saldo_inicial", {"p_cuenta": cuenta_id, "p_periodo": periodo_id, "p_saldo": round(float(saldo), 2)}))


# ----------------------------------------------------------------------
# Catálogos
# ----------------------------------------------------------------------
def asegurar_catalogos(sb, defaults: dict[str, list[str]]) -> None:
    """Si un catálogo está vacío, lo llena con los valores por defecto (idempotente)."""
    for tipo, valores in defaults.items():
        hay = _ejecutar(sb.table("catalogos").select("id").eq("tipo", tipo).limit(1))
        if hay:
            continue
        filas = [{"tipo": tipo, "valor": v} for v in dict.fromkeys(valores) if str(v).strip()]
        if filas:
            _ejecutar(sb.table("catalogos").upsert(filas, on_conflict="tipo,valor", ignore_duplicates=True))


def cargar_catalogo(sb, tipo: str) -> list[str]:
    filas = _ejecutar(
        sb.table("catalogos").select("valor").eq("tipo", tipo).eq("activo", True).order("valor")
    ) or []
    return [f["valor"] for f in filas]


def agregar_catalogo(sb, tipo: str, valor: str) -> str:
    valor = (valor or "").strip()
    if not valor:
        raise ErrorNube("El valor no puede estar vacío.")
    _ejecutar(sb.table("catalogos").upsert(
        [{"tipo": tipo, "valor": valor}], on_conflict="tipo,valor", ignore_duplicates=True))
    return valor


# ----------------------------------------------------------------------
# Estado de cuenta (movimientos)
# ----------------------------------------------------------------------
def movimientos_desde_df(df: pd.DataFrame) -> tuple[list[dict], int]:
    """Convierte el DataFrame de bank.cargar_estado_cuenta en filas para la base.
    Asigna `ocurrencia` (1,2,3...) a movimientos idénticos (misma fecha, descripción y
    monto) para que cada línea tenga una llave única y se pueda volver a cargar un
    estado de cuenta más reciente sin duplicar lo ya cargado.
    Regresa (filas, n_descartadas_sin_fecha)."""
    filas: list[dict] = []
    vistos: dict[tuple, int] = {}
    descartadas = 0
    for _, r in df.iterrows():
        fecha = pd.to_datetime(r.get("Fecha"), errors="coerce")
        monto = r.get("Monto")
        if pd.isna(fecha) or pd.isna(monto):
            descartadas += 1
            continue
        descripcion = "" if pd.isna(r.get("Descripción")) else str(r.get("Descripción")).strip()
        llave = (fecha.date().isoformat(), descripcion, round(float(monto), 2))
        vistos[llave] = vistos.get(llave, 0) + 1
        saldo = r.get("Saldo")
        concepto = r.get("Concepto") if "Concepto" in df.columns else None
        concepto = None if concepto is None or pd.isna(concepto) or not str(concepto).strip() else str(concepto).strip()
        filas.append({
            **({"concepto_banco": concepto} if concepto else {}),
            "fecha": llave[0],
            "descripcion": descripcion or "(sin descripción)",
            "monto": llave[2],
            "saldo": None if saldo is None or pd.isna(saldo) else round(float(saldo), 2),
            "ocurrencia": vistos[llave],
        })
    return filas, descartadas


def _norm_desc(t) -> str:
    """Descripción comparable: sin espacios, signos ni mayúsculas (el mismo movimiento puede venir con distinto formato)."""
    return re.sub(r"[^A-Z0-9]", "", str(t or "").upper())


def _filtrar_nuevos(filas: list[dict], existentes: list[dict]) -> tuple[list[dict], int, int]:
    """Quita de `filas` lo que ya está cargado. Regresa (nuevas, ya_exactas, coincidieron_con_otra_descripcion).

    Un movimiento ya existe si coincide:
      1. exacto: fecha + descripción + monto + ocurrencia (y, si ambos traen saldo, el mismo saldo);
      2. con otra descripción: fecha + monto + saldo (el saldo del banco identifica el movimiento), o fecha + monto + descripción
         normalizada cuando alguno de los dos no trae saldo.
    Así subir un estado de cuenta distinto o más reciente (otro formato, otra descripción) no duplica lo ya cargado ni lo ya comprobado.
    Los movimientos realmente nuevos que chocarían con la llave única reciben la siguiente ocurrencia libre."""
    def _igual_saldo(e: dict, f: dict) -> bool:
        if e.get("saldo") is None or f.get("saldo") is None:
            return True
        return abs(float(e["saldo"]) - float(f["saldo"])) < 0.005

    usados: set[str] = set()
    por_llave = {(e["fecha"], e["descripcion"], round(float(e["monto"]), 2), int(e["ocurrencia"])): e for e in existentes}
    ya_exactas, resto = 0, []
    for f in filas:
        e = por_llave.get((f["fecha"], f["descripcion"], f["monto"], f["ocurrencia"]))
        if e is not None and e["id"] not in usados and _igual_saldo(e, f):
            usados.add(e["id"]); ya_exactas += 1
        else:
            resto.append(f)

    por_saldo: dict[tuple, list[dict]] = {}
    por_desc: dict[tuple, list[dict]] = {}
    for e in existentes:
        if e["id"] in usados:
            continue
        if e.get("saldo") is not None:
            por_saldo.setdefault((e["fecha"], round(float(e["monto"]), 2), round(float(e["saldo"]), 2)), []).append(e)
        por_desc.setdefault((e["fecha"], round(float(e["monto"]), 2), _norm_desc(e["descripcion"])), []).append(e)

    otra, nuevas = 0, []
    for f in resto:
        hallado = None
        if f.get("saldo") is not None:
            hallado = next((e for e in por_saldo.get((f["fecha"], f["monto"], f["saldo"]), []) if e["id"] not in usados), None)
        if hallado is None:
            hallado = next((e for e in por_desc.get((f["fecha"], f["monto"], _norm_desc(f["descripcion"])), [])
                            if e["id"] not in usados and (e.get("saldo") is None or f.get("saldo") is None)), None)
        if hallado is not None:
            usados.add(hallado["id"]); otra += 1
        else:
            nuevas.append(f)

    tomadas = set(por_llave)
    for f in nuevas:      # ocurrencia libre para no chocar con la llave única de un movimiento distinto ya cargado
        while (f["fecha"], f["descripcion"], f["monto"], f["ocurrencia"]) in tomadas:
            f["ocurrencia"] += 1
        tomadas.add((f["fecha"], f["descripcion"], f["monto"], f["ocurrencia"]))
    return nuevas, ya_exactas, otra


def _conceptos_por_completar(filas: list[dict], existentes: list[dict]) -> list[dict]:
    """[{id, c}] de movimientos ya cargados que no tienen concepto del banco y que coinciden con una fila del archivo
    (misma fecha, descripción, monto y repetición; o misma fecha, monto y saldo)."""
    sin = [e for e in existentes if not (e.get("concepto_banco") or "").strip()]
    por_llave = {(e["fecha"], e["descripcion"], round(float(e["monto"]), 2), int(e["ocurrencia"])): e for e in sin}
    por_saldo = {}
    for e in sin:
        if e.get("saldo") is not None:
            por_saldo.setdefault((e["fecha"], round(float(e["monto"]), 2), round(float(e["saldo"]), 2)), e)
    usados: set[str] = set()
    out: list[dict] = []
    for f in filas:
        c = f.get("concepto_banco")
        if not c:
            continue
        e = por_llave.get((f["fecha"], f["descripcion"], f["monto"], f["ocurrencia"]))
        if e is None and f.get("saldo") is not None:
            e = por_saldo.get((f["fecha"], f["monto"], f["saldo"]))
        if e is not None and e["id"] not in usados:
            usados.add(e["id"])
            out.append({"id": e["id"], "c": c})
    return out


def subir_estado_cuenta(sb, cuenta_id: str, df: pd.DataFrame) -> dict[str, int]:
    """Inserta solo los movimientos que todavía no existen (ver `_filtrar_nuevos`: por fecha+monto+saldo aunque cambie la descripción).
    Cada movimiento se liga al periodo (mes) de su propia fecha."""
    filas, descartadas = movimientos_desde_df(df)
    if not filas:
        raise ErrorNube("No se encontraron movimientos con fecha y monto válidos.")
    fmin, fmax = min(f["fecha"] for f in filas), max(f["fecha"] for f in filas)

    con_concepto = any(f.get("concepto_banco") for f in filas)
    columnas = "id,fecha,descripcion,monto,saldo,ocurrencia" + (",concepto_banco" if con_concepto else "")

    def construir():
        return (sb.table("movimientos").select(columnas).eq("cuenta_id", cuenta_id)
                .gte("fecha", fmin).lte("fecha", fmax).order("fecha").order("id"))
    try:
        existentes = _paginado(construir)
    except ErrorNube as e:
        if con_concepto and "concepto_banco" in str(e):
            raise ErrorNube("Falta correr el script 027 en Supabase (agrega la columna del concepto del banco).") from e
        raise
    completados = 0
    if con_concepto:   # movimientos ya cargados sin concepto: se les completa (sin tocar nada más)
        faltan = _conceptos_por_completar(filas, existentes)
        for i in range(0, len(faltan), 300):
            completados += int(_ejecutar(sb.rpc("completar_conceptos", {"p_cuenta": cuenta_id, "p_items": faltan[i:i + 300]})) or 0)
    nuevas, ya_exactas, otra = _filtrar_nuevos(filas, existentes)
    periodos: dict[tuple[int, int], str] = {}
    for f in nuevas:
        anio, mes = int(f["fecha"][:4]), int(f["fecha"][5:7])
        if (anio, mes) not in periodos:
            periodos[(anio, mes)] = obtener_o_crear_periodo(sb, anio, mes)
        f["cuenta_id"] = cuenta_id
        f["periodo_id"] = periodos[(anio, mes)]
    insertados_n = 0
    for i in range(0, len(nuevas), 500):
        lote = nuevas[i:i + 500]
        insertados = _ejecutar(sb.table("movimientos").upsert(
            lote, on_conflict="cuenta_id,fecha,descripcion,monto,ocurrencia", ignore_duplicates=True))
        insertados_n += len(insertados or [])
    return {"nuevos": insertados_n, "ya_existian": len(filas) - insertados_n, "sin_fecha_o_monto": descartadas,
            "con_otra_descripcion": otra, "conceptos_completados": completados}


def listar_movimientos(sb, cuenta_id: str, estado: "str | list[str] | None" = None,
                       periodo_id: str | None = None) -> pd.DataFrame:
    def construir():
        q = sb.table("movimientos").select("*").eq("cuenta_id", cuenta_id)
        if isinstance(estado, (list, tuple)):
            q = q.in_("estado", list(estado))
        elif estado:
            q = q.eq("estado", estado)
        if periodo_id:
            q = q.eq("periodo_id", periodo_id)
        # `creado_en` es igual para todos los movimientos cargados en un mismo archivo: `id` desempata para que el orden sea siempre el mismo
        return q.order("fecha", desc=False).order("creado_en", desc=False).order("id", desc=False)
    filas = _paginado(construir)
    cols = ["id", "fecha", "descripcion", "monto", "saldo", "estado", "periodo_id", "ocurrencia", "motivo_espera", "espera_desde", "nota_revisor", "concepto_banco"]
    df = pd.DataFrame(filas, columns=cols) if filas else pd.DataFrame(columns=cols)
    if not df.empty:
        df["monto"] = df["monto"].astype(float)
    return df


def cambiar_estado_movimientos(sb, ids: list[str], estado: str, motivo: str | None = None) -> None:
    """estado: 'pendiente' (sin comprobar), 'no_necesario' o 'en_espera' (la cuarta clasificación,
    «Pendiente»: exige un motivo que explique por qué)."""
    if estado not in ("pendiente", "no_necesario", "en_espera"):
        raise ErrorNube("Estado no permitido.")
    if estado == "en_espera" and not (motivo or "").strip():
        raise ErrorNube("Explica por qué el movimiento queda pendiente.")
    if ids:
        cambios = {"estado": estado, "motivo_espera": (motivo or "").strip() or None if estado == "en_espera" else None}
        _ejecutar(sb.table("movimientos").update(cambios).in_("id", ids))


# ----------------------------------------------------------------------
# Solicitudes (bitácora)
# ----------------------------------------------------------------------
def crear_solicitud(sb, cuenta_id: str, periodo_id: str, datos: dict) -> dict:
    fila = {
        "cuenta_id": cuenta_id,
        "periodo_id": periodo_id,
        "fecha": str(datos["fecha"]),
        "monto_tentativo": float(datos.get("monto") or 0),
        "category": datos.get("category") or None,
        "material": datos.get("material") or None,
        "employee_name": datos.get("employee_name") or None,
        "description": (datos.get("description") or "").strip() or None,
        "request_number": (datos.get("request_number") or "").strip() or None,
        "number_of_days": int(datos.get("number_of_days") or 0),
        "number_of_people": int(datos.get("number_of_people") or 0),
    }
    return _ejecutar(sb.table("solicitudes").insert(fila))[0]


def listar_solicitudes(sb, cuenta_id: str, periodo_id: str | None = None) -> list[dict]:
    def construir():
        q = sb.table("solicitudes").select("*").eq("cuenta_id", cuenta_id).eq("eliminado", False)
        if periodo_id:
            q = q.eq("periodo_id", periodo_id)
        return q.order("numero", desc=True)
    return _paginado(construir)


def solicitudes_acumulables(sb, cuenta_id: str) -> list[dict]:
    """Solicitudes aún sin lote cerrado (lo que cuenta para el límite de reembolso)."""
    def construir():
        return (sb.table("solicitudes").select("fecha,monto_tentativo,estado")
                .eq("cuenta_id", cuenta_id).eq("eliminado", False)
                .in_("estado", ["borrador", "enviado_revision", "con_pendientes"]))
    return _paginado(construir)


def actualizar_solicitud(sb, solicitud_id: str, cambios: dict) -> None:
    _ejecutar(sb.table("solicitudes").update(cambios).eq("id", solicitud_id))


def obtener_solicitud(sb, solicitud_id: str) -> dict:
    """Una solicitud con todos sus campos (días, personas, comentarios...)."""
    filas = _ejecutar(sb.table("solicitudes").select("*").eq("id", solicitud_id)) or []
    return filas[0] if filas else {}


def enviar_comprobado_revisor(sb, solicitud_id: str) -> None:
    """El revisor envía a revisión la solicitud que él mismo comprobó (queda marcada «comprobado por el revisor»). Requiere el script 027."""
    _ejecutar(sb.rpc("enviar_comprobado_revisor", {"p_solicitud": solicitud_id}))


def solicitudes_por_revisor(sb, cuenta_id: str) -> list[str]:
    filas = _ejecutar(sb.table("solicitudes").select("id").eq("cuenta_id", cuenta_id).eq("comprobado_por_revisor", True)) or []
    return [f["id"] for f in filas]


def eliminar_solicitud(sb, solicitud_id: str) -> None:
    filas = _ejecutar(sb.table("solicitudes").update({"eliminado": True}).eq("id", solicitud_id))
    if not filas:
        raise ErrorNube("La solicitud no se pudo eliminar (¿ya está en revisión o en un lote?).")


def enviar_a_revision(sb, solicitud_id: str) -> None:
    filas = _ejecutar(sb.table("solicitudes").update({"estado": "enviado_revision"}).eq("id", solicitud_id))
    if not filas:
        raise ErrorNube("No se pudo enviar a revisión.")


# ----------------------------------------------------------------------
# Gastos
# ----------------------------------------------------------------------
def _en_trozos(sb, tabla: str, columnas: str, campo: str, valores: list[str], tam: int = 80) -> list[dict]:
    """select ... where campo in (valores), en trozos para no rebasar el largo de la URL."""
    filas: list[dict] = []
    for i in range(0, len(valores), tam):
        filas += _ejecutar(sb.table(tabla).select(columnas).in_(campo, valores[i:i + tam])) or []
    return filas


def listar_gastos(sb, solicitud_ids: list[str]) -> list[dict]:
    """Gastos (con suma de facturas y diferencia) de las solicitudes dadas, con los
    movimientos y facturas que los componen."""
    if not solicitud_ids:
        return []
    gastos = [g for g in _en_trozos(sb, "v_gastos", "*", "solicitud_id", solicitud_ids) if not g.get("eliminado")]
    if not gastos:
        return []
    ids = [g["id"] for g in gastos]
    movs = _en_trozos(sb, "gasto_movimientos", "gasto_id,movimiento_id", "gasto_id", ids)
    mov_ids = list({m["movimiento_id"] for m in movs})
    detalle_mov = {m["id"]: m for m in _en_trozos(sb, "movimientos", "id,fecha,descripcion,monto", "id", mov_ids)} if mov_ids else {}
    gf = _en_trozos(sb, "gasto_facturas", "*", "gasto_id", ids)
    fact_ids = list({x["factura_id"] for x in gf})
    detalle_fact = {f["id"]: f for f in _en_trozos(sb, "facturas", "*", "id", fact_ids)} if fact_ids else {}
    adj_ids = list({f["adjunto_id"] for f in detalle_fact.values() if f.get("adjunto_id")})
    adj = {a["id"]: a for a in _en_trozos(sb, "adjuntos", "id,ruta,bytes_original,bytes_final", "id", adj_ids)} if adj_ids else {}
    for f in detalle_fact.values():
        f["adjunto"] = adj.get(f.get("adjunto_id"))
    movs_por_gasto: dict[str, list[dict]] = {}
    for m in movs:
        if m["movimiento_id"] in detalle_mov:
            movs_por_gasto.setdefault(m["gasto_id"], []).append(detalle_mov[m["movimiento_id"]])
    fact_por_gasto: dict[str, list[dict]] = {}
    for x in gf:
        if x["factura_id"] in detalle_fact:
            fact_por_gasto.setdefault(x["gasto_id"], []).append(
                {**detalle_fact[x["factura_id"]], "monto_aplicado": x["monto_total"], "iva_aplicado": x.get("iva", 0),
                 "isr_aplicado": x.get("isr_retenido", 0), "iva_ret_aplicado": x.get("iva_retenido", 0), "ish_aplicado": x.get("ish", 0)})
    try:
        tc = {x["gasto_id"]: x.get("detalle") for x in _en_trozos(sb, "gasto_tc", "gasto_id,detalle", "gasto_id", ids)}
    except Exception:
        tc = {}   # todavía no se corrió el script 013
    try:
        devs = [d for d in _en_trozos(sb, "gasto_devoluciones", "*", "gasto_id", ids) if not d.get("anulada")]
        tips = _en_trozos(sb, "gasto_tip", "gasto_id,adjunto_id", "gasto_id", ids)
        adj_tip = {a["id"]: a for a in _en_trozos(sb, "adjuntos", "id,ruta", "id", list({t["adjunto_id"] for t in tips}))} if tips else {}
        tip_por_gasto = {t["gasto_id"]: adj_tip.get(t["adjunto_id"]) for t in tips}
    except Exception:
        devs, tip_por_gasto = [], {}   # todavía no se corrió el script 015
    devs_por_gasto: dict[str, list[dict]] = {}
    for d in devs:
        devs_por_gasto.setdefault(d["gasto_id"], []).append(d)
    for g in gastos:
        g["movimientos"] = movs_por_gasto.get(g["id"], [])
        g["facturas"] = fact_por_gasto.get(g["id"], [])
        g["dif_tc"] = g["id"] in tc
        g["detalle_tc"] = tc.get(g["id"])
        g["devoluciones"] = devs_por_gasto.get(g["id"], [])
        g["devolucion_total"] = round(sum(float(d["monto"]) for d in g["devoluciones"]), 2)
        g["tip_adjunto"] = tip_por_gasto.get(g["id"])
    return gastos


def corregir_gasto_clasificacion(sb, gasto_id: str, categoria: str | None, material: str | None) -> None:
    """El revisor corrige categoría/material de un gasto (script 030)."""
    _ejecutar(sb.rpc("corregir_gasto_clasificacion", {"p_gasto": gasto_id, "p_categoria": categoria, "p_material": material}))


def notas_revisor(sb, gasto_ids: list[str]) -> dict[str, str]:
    """Comentarios internos del revisor por gasto (solo el revisor puede leerlos)."""
    if not gasto_ids:
        return {}
    try:
        return {n["gasto_id"]: n["texto"] for n in _en_trozos(sb, "gasto_notas_revisor", "gasto_id,texto", "gasto_id", gasto_ids)}
    except Exception:
        return {}   # todavía no se corrió el script 030


def guardar_nota_revisor(sb, gasto_id: str, texto: str) -> None:
    _ejecutar(sb.rpc("guardar_nota_revisor", {"p_gasto": gasto_id, "p_texto": texto or ""}))


def guardar_gasto(sb, solicitud_id: str, movimiento_ids: list[str], categoria: str | None,
                  material: str | None, propina: float, facturas: list[dict],
                  dif_tc: bool = False, detalle_tc: str | None = None, propina_adjunto: dict | None = None) -> str:
    """Guarda un gasto. dif_tc=True marca «factura con diferencia de tipo de cambio» (exige detalle; ignora la tolerancia)."""
    if dif_tc and not (detalle_tc or "").strip():
        raise ErrorNube("Explica en «Detalles» por qué hay diferencia por tipo de cambio.")
    params = {
        "p_solicitud": solicitud_id,
        "p_movimientos": movimiento_ids,
        "p_categoria": categoria,
        "p_material": material,
        "p_propina": round(float(propina or 0), 2),
        "p_facturas": facturas,
    }
    if dif_tc:   # sin la marca se llama igual que antes (compatible aunque aún no se corra el script 013)
        params["p_dif_tc"] = True
        params["p_detalle_tc"] = detalle_tc.strip()
    if propina_adjunto:   # comprobante de la propina; sin él, la propina queda como «tip sin comprobación»
        params["p_propina_adjunto"] = propina_adjunto
    try:
        return _ejecutar(sb.rpc("guardar_gasto", params))
    except ErrorNube as e:
        if e.uuid_repetido:
            usos = detalle_uuids_usados(sb, [e.uuid_repetido])
            err = ErrorNube(f"Esta factura ya fue usada en otro gasto. {texto_uso_uuid(e.uuid_repetido, usos.get(e.uuid_repetido))}")
            err.uuid_repetido = e.uuid_repetido
            raise err from e
        raise


def revertir_gasto(sb, gasto_id: str) -> None:
    _ejecutar(sb.rpc("revertir_gasto", {"p_gasto": gasto_id}))


def factura_a_json(f: dict, adjunto: dict | None = None) -> dict:
    """Convierte la factura del parser (parse_cfdi / captura manual) al formato de guardar_gasto."""
    uuid_cfdi = f.get("UUID")
    if not uuid_cfdi or uuid_cfdi == "SIN-UUID":
        uuid_cfdi = None
    fecha = str(f.get("Fecha Factura") or "")[:10] or None
    return {
        "uuid_cfdi": uuid_cfdi,
        "rfc_emisor": f.get("RFC Emisor") or None,
        # Una factura manual (sin XML) no trae razón social: se guarda el concepto («FACEBOOK») para poder identificarla.
        "nombre_emisor": (f.get("Razón Social") or f.get("Razon Social") or f.get("Nombre Emisor")
                          or ((f.get("Concepto") or "").strip()[:80] if uuid_cfdi is None else None) or None),
        "fecha_factura": fecha,
        "monto_total": round(float(f.get("Monto Total") or 0), 2),
        "iva": round(float(f.get("IVA") or 0), 2),
        "isr_retenido": round(float(f.get("ISR Retenido") or 0), 2),
        "iva_retenido": round(float(f.get("IVA Retenido") or 0), 2),
        "ish": round(float(f.get("ISH") or 0), 2),
        "incompleta": bool(f.get("Incompleta")),
        # Datos del XML para el revisor (los lee cfdi_extra al subir el XML; en facturas manuales van vacíos)
        "rfc_receptor": f.get("rfc_receptor") or None, "forma_pago": f.get("forma_pago") or None, "metodo_pago": f.get("metodo_pago") or None,
        "claves_prod": f.get("claves_prod") or None, "combustible": f.get("combustible") or None,
        "fuente": "manual" if str(f.get("Fuente") or "").strip().lower() == "manual" or uuid_cfdi is None else "xml",
        "adjunto": adjunto,
    }


# ----------------------------------------------------------------------
# Pendientes y comentarios
# ----------------------------------------------------------------------
def listar_pendientes_abiertos(sb, cuenta_id: str) -> list[dict]:
    pend = _ejecutar(sb.table("gastos_pendientes").select("*").eq("cuenta_id", cuenta_id)
                     .neq("estado", "resuelto").order("creado_en", desc=True).order("id", desc=False)) or []
    if not pend:
        return []
    gastos = {g["id"]: g for g in (_ejecutar(sb.table("gastos").select("id,solicitud_id,monto_estado")
                                              .in_("id", list({p["gasto_id"] for p in pend}))) or [])}
    sol_ids = list({g["solicitud_id"] for g in gastos.values()})
    sols = {s["id"]: s for s in (_ejecutar(sb.table("solicitudes").select("id,numero,description")
                                            .in_("id", sol_ids)) or [])} if sol_ids else {}
    coment = _ejecutar(sb.table("comentarios").select("*").in_("pendiente_id", [p["id"] for p in pend])
                       .order("creado_en")) or []
    autores = {}
    ids_autores = list({c["autor_id"] for c in coment})
    if ids_autores:
        autores = {a["id"]: a["nombre"] for a in (_ejecutar(sb.table("perfiles").select("id,nombre").in_("id", ids_autores)) or [])}
    for p in pend:
        g = gastos.get(p["gasto_id"], {})
        s = sols.get(g.get("solicitud_id"), {})
        p["solicitud_numero"] = s.get("numero")
        p["solicitud_descripcion"] = s.get("description")
        p["monto_estado"] = g.get("monto_estado")
        p["comentarios"] = [{**c, "autor": autores.get(c["autor_id"], "—")} for c in coment if c["pendiente_id"] == p["id"]]
    return pend


def agregar_comentario(sb, cuenta_id: str, pendiente_id: str, texto: str) -> None:
    if not (texto or "").strip():
        raise ErrorNube("Escribe el comentario.")
    _ejecutar(sb.table("comentarios").insert({"cuenta_id": cuenta_id, "pendiente_id": pendiente_id, "texto": texto.strip()}))


def resolver_pendiente(sb, pendiente_id: str, comentario: str | None = None) -> None:
    _ejecutar(sb.rpc("resolver_pendiente", {"p_pendiente": pendiente_id, "p_comentario": comentario or None}))


# ----------------------------------------------------------------------
# Lotes
# ----------------------------------------------------------------------
def listar_lotes(sb, cuenta_id: str | None = None) -> list[dict]:
    q = sb.table("lotes").select("*")
    if cuenta_id:
        q = q.eq("cuenta_id", cuenta_id)
    return _ejecutar(q.order("cerrado_en", desc=True).order("id", desc=False)) or []


# ----------------------------------------------------------------------
# Revisor: visto bueno, devolución, pagos y cierre de mes
# ----------------------------------------------------------------------
def cerrar_lote(sb, cuenta_id: str, periodo_id: str, solicitud_ids: list[str]) -> str:
    """Visto bueno: crea y cierra (bloquea) el lote de pago de una cuenta y un mes. Regresa el id del lote."""
    return _ejecutar(sb.rpc("cerrar_lote", {"p_cuenta": cuenta_id, "p_periodo": periodo_id, "p_solicitudes": solicitud_ids}))


def pagar_lote(sb, lote_id: str, fecha, referencia: str) -> None:
    _ejecutar(sb.rpc("pagar_lote", {"p_lote": lote_id, "p_fecha": str(fecha), "p_referencia": referencia}))


def registrar_pago_lote(sb, lote_id: str, fecha, monto: float, referencia: str, adjunto: dict | None = None) -> None:
    """Registra un pago (total o parcial) de un lote. El lote queda «pagado» cuando lo pagado alcanza su monto.
    `adjunto` (opcional, requiere el script 017): {ruta, nombre_original, bytes_original, bytes_final, sha256} del comprobante ya subido."""
    if not (referencia or "").strip():
        raise ErrorNube("Escribe la referencia / folio del pago.")
    if not monto or float(monto) <= 0:
        raise ErrorNube("El monto del pago debe ser mayor a cero.")
    params = {"p_lote": lote_id, "p_fecha": str(fecha), "p_monto": round(float(monto), 2), "p_referencia": referencia.strip()}
    if adjunto:
        params["p_adjunto"] = adjunto
    _ejecutar(sb.rpc("registrar_pago_lote", params))


def adjuntar_comprobante_pago(sb, pago_id: str, adjunto: dict) -> None:
    _ejecutar(sb.rpc("adjuntar_comprobante_pago", {"p_pago": pago_id, "p_adjunto": adjunto}))


def adjuntar_comprobante_devolucion(sb, dev_id: str, adjunto: dict) -> None:
    _ejecutar(sb.rpc("adjuntar_comprobante_devolucion", {"p_dev": dev_id, "p_adjunto": adjunto}))


def _adjuntos_por_id(sb, ids: list[str]) -> dict[str, dict]:
    ids = [i for i in dict.fromkeys(ids) if i]
    if not ids:
        return {}
    return {a["id"]: a for a in _en_trozos(sb, "adjuntos", "id,ruta,nombre_original,bytes_final", "id", ids)}


def listar_pagos_cuenta(sb, cuenta_id: str | None = None, incluir_anulados: bool = False) -> list[dict]:
    """Pagos libres (script 018) de una cuenta o de todas, del más reciente al más antiguo, con su comprobante."""
    def construir():
        q = sb.table("pagos_cuenta").select("*")
        if cuenta_id:
            q = q.eq("cuenta_id", cuenta_id)
        if not incluir_anulados:
            q = q.eq("anulado", False)
        return q.order("fecha_pago", desc=True).order("creado_en", desc=True).order("id", desc=False)
    pagos = _paginado(construir)
    adj = _adjuntos_por_id(sb, [p.get("adjunto_id") for p in pagos])
    return [{**p, "adjunto": adj.get(p.get("adjunto_id"))} for p in pagos]


def registrar_pago_cuenta(sb, cuenta_id: str, mes: str, fecha, referencia: str, monto: float,
                          nota: str | None = None, adjunto: dict | None = None) -> str:
    if not (referencia or "").strip():
        raise ErrorNube("Escribe el número de AP o PY.")
    if not monto or float(monto) <= 0:
        raise ErrorNube("El monto del pago debe ser mayor a cero.")
    params = {"p_cuenta": cuenta_id, "p_mes": mes, "p_fecha": str(fecha), "p_referencia": referencia.strip(),
              "p_monto": round(float(monto), 2), "p_nota": (nota or "").strip() or None}
    if adjunto:
        params["p_adjunto"] = adjunto
    return _ejecutar(sb.rpc("registrar_pago_cuenta", params))


def editar_pago_cuenta(sb, pago_id: str, mes: str, fecha, referencia: str, monto: float, nota: str | None, motivo: str) -> None:
    if not (motivo or "").strip():
        raise ErrorNube("Escribe el motivo del cambio.")
    if not (referencia or "").strip():
        raise ErrorNube("Escribe el número de AP o PY.")
    if not monto or float(monto) <= 0:
        raise ErrorNube("El monto del pago debe ser mayor a cero.")
    _ejecutar(sb.rpc("editar_pago_cuenta", {"p_pago": pago_id, "p_mes": mes, "p_fecha": str(fecha), "p_referencia": referencia.strip(),
                                            "p_monto": round(float(monto), 2), "p_nota": (nota or "").strip() or None, "p_motivo": motivo.strip()}))


def anular_pago_cuenta(sb, pago_id: str, motivo: str) -> None:
    if not (motivo or "").strip():
        raise ErrorNube("Escribe el motivo de la anulación.")
    _ejecutar(sb.rpc("anular_pago_cuenta", {"p_pago": pago_id, "p_motivo": motivo.strip()}))


def listar_pagos_aplicados(sb, cuenta_id: str) -> list[dict]:
    """Qué parte de cada pago libre ya se aplicó a algún lote (script 028)."""
    return _paginado(lambda: sb.table("pagos_aplicados").select("*").eq("cuenta_id", cuenta_id).order("creado_en"))


def aplicar_pagos_a_lote(sb, lote_id: str, aplicaciones: list[dict]) -> str:
    """aplicaciones = [{"pago_id": ..., "monto": ...}]. Regresa 'pagado' si el lote quedó saldado o 'parcial'."""
    filas = [{"pago_id": a["pago_id"], "monto": round(float(a["monto"]), 2)} for a in aplicaciones if float(a.get("monto") or 0) > 0]
    if not filas:
        raise ErrorNube("Elige al menos un pago y un monto mayor a cero.")
    return _ejecutar(sb.rpc("aplicar_pagos_a_lote", {"p_lote": lote_id, "p_aplicaciones": filas}))


def aplicar_pagos_a_varios_lotes(sb, asignaciones: list[dict]) -> dict:
    """asignaciones = [{"lote_id", "pago_id", "monto"}]. Atómico (script 032). Regresa {lote_id: 'pagado' | 'parcial'}."""
    filas = [{"lote_id": a["lote_id"], "pago_id": a["pago_id"], "monto": round(float(a["monto"]), 2)} for a in asignaciones if float(a.get("monto") or 0) > 0]
    if not filas:
        raise ErrorNube("Elige al menos un pago y un monto mayor a cero.")
    return _ejecutar(sb.rpc("aplicar_pagos_a_varios_lotes", {"p_asignaciones": filas})) or {}


def ajustar_pago_aplicado(sb, pago_id: str, lote_id: str, monto: float, motivo: str) -> str:
    """Cambia el monto de un pago ya aplicado a un lote (script 033). Regresa 'pagado' o 'parcial'."""
    if not (motivo or "").strip():
        raise ErrorNube("El motivo es obligatorio.")
    if not monto or float(monto) <= 0:
        raise ErrorNube("El monto nuevo debe ser mayor a cero (para quitar el pago usa «Quitar del lote»).")
    return _ejecutar(sb.rpc("ajustar_pago_aplicado", {"p_pago": pago_id, "p_lote": lote_id, "p_monto": round(float(monto), 2), "p_motivo": motivo.strip()}))


def quitar_pago_de_lote(sb, pago_id: str, lote_id: str, motivo: str) -> None:
    if not (motivo or "").strip():
        raise ErrorNube("Escribe el motivo.")
    _ejecutar(sb.rpc("quitar_pago_de_lote", {"p_pago": pago_id, "p_lote": lote_id, "p_motivo": motivo.strip()}))


def adjuntar_comprobante_pago_cuenta(sb, pago_id: str, adjunto: dict) -> None:
    _ejecutar(sb.rpc("adjuntar_comprobante_pago_cuenta", {"p_pago": pago_id, "p_adjunto": adjunto}))


def reclasificar_fuente_facturas(sb, factura_ids: list[str], fuente: str, motivo: str) -> int:
    """El revisor corrige si una factura se comprobó con XML o a mano. Regresa cuántas cambió."""
    if fuente not in ("xml", "manual"):
        raise ErrorNube("Tipo de comprobación no válido.")
    if not (motivo or "").strip():
        raise ErrorNube("Escribe el motivo del cambio.")
    return int(_ejecutar(sb.rpc("reclasificar_fuente_facturas", {"p_facturas": factura_ids, "p_fuente": fuente, "p_motivo": motivo.strip()})) or 0)


def marcar_devolucion(sb, gasto_id: str, monto: float, nota: str) -> None:
    """El revisor cataloga un gasto (completo o parcial) como «sin comprobación, devolución»."""
    if not monto or float(monto) <= 0:
        raise ErrorNube("Captura el monto a devolver.")
    if not (nota or "").strip():
        raise ErrorNube("Explica el motivo de la devolución.")
    _ejecutar(sb.rpc("marcar_devolucion", {"p_gasto": gasto_id, "p_monto": round(float(monto), 2), "p_nota": nota.strip()}))


def anular_devolucion(sb, dev_id: str, motivo: str) -> None:
    if not (motivo or "").strip():
        raise ErrorNube("Escribe el motivo.")
    _ejecutar(sb.rpc("anular_devolucion", {"p_dev": dev_id, "p_motivo": motivo.strip()}))


def retirar_devoluciones(sb, dev_ids: list[str], motivo: str) -> int:
    """El revisor retira devoluciones mal clasificadas (solo las que siguen por devolver). Regresa cuántas retiró."""
    if not (motivo or "").strip():
        raise ErrorNube("El motivo es obligatorio.")
    return int(_ejecutar(sb.rpc("retirar_devoluciones", {"p_ids": dev_ids, "p_motivo": motivo.strip()})) or 0)


def forzar_lote_pagado(sb, lote_id: str, fecha, referencia: str, motivo: str) -> None:
    for valor, msg in ((referencia, "Indica la referencia del pago (AP/PY)."), (motivo, "El motivo es obligatorio.")):
        if not (valor or "").strip():
            raise ErrorNube(msg)
    _ejecutar(sb.rpc("forzar_lote_pagado", {"p_lote": lote_id, "p_fecha": str(fecha), "p_referencia": referencia.strip(), "p_motivo": motivo.strip()}))


def revertir_pago_forzado(sb, lote_id: str, motivo: str) -> None:
    if not (motivo or "").strip():
        raise ErrorNube("El motivo es obligatorio.")
    _ejecutar(sb.rpc("revertir_pago_forzado", {"p_lote": lote_id, "p_motivo": motivo.strip()}))


def registrar_devolucion_recibida(sb, dev_id: str, fecha, referencia: str, adjunto: dict | None = None) -> None:
    if not (referencia or "").strip():
        raise ErrorNube("Escribe la referencia de la devolución.")
    params = {"p_dev": dev_id, "p_fecha": str(fecha), "p_referencia": referencia.strip()}
    if adjunto:
        params["p_adjunto"] = adjunto   # requiere el script 017
    _ejecutar(sb.rpc("registrar_devolucion_recibida", params))


def listar_devoluciones(sb, cuenta_id: str | None = None) -> list[dict]:
    """Devoluciones vigentes (no anuladas) con los datos de su gasto y solicitud. Una fila por devolución."""
    def construir():
        q = sb.table("gasto_devoluciones").select("*").eq("anulada", False)
        if cuenta_id:
            q = q.eq("cuenta_id", cuenta_id)
        return q.order("creado_en", desc=True).order("id", desc=False)
    devs = _paginado(construir)
    if not devs:
        return []
    gastos = {g["id"]: g for g in _en_trozos(sb, "gastos", "id,solicitud_id,monto_estado,categoria,eliminado", "id", list({d["gasto_id"] for d in devs}))}
    sols = {x["id"]: x for x in _en_trozos(sb, "solicitudes", "id,numero,description,employee_name,periodo_id", "id",
                                           list({g["solicitud_id"] for g in gastos.values()}))}
    adj = _adjuntos_por_id(sb, [d.get("devuelto_adjunto_id") for d in devs])
    out = []
    for d in devs:
        g = gastos.get(d["gasto_id"])
        if not g or g.get("eliminado"):
            continue
        out.append({**d, "gasto": g, "solicitud": sols.get(g["solicitud_id"], {}), "devuelto_adjunto": adj.get(d.get("devuelto_adjunto_id"))})
    return out


def desbloquear_lote(sb, lote_id: str, motivo: str) -> None:
    _ejecutar(sb.rpc("desbloquear_lote", {"p_lote": lote_id, "p_motivo": motivo}))


def marcar_pendiente(sb, gasto_id: str, motivo: str, comentario: str | None = None) -> str:
    """El revisor devuelve un gasto al aplicante con un pendiente (la solicitud regresa a «con pendientes»)."""
    return _ejecutar(sb.rpc("marcar_pendiente", {"p_gasto": gasto_id, "p_motivo": motivo, "p_comentario": comentario or None}))


def reclasificar_movimientos(sb, ids: list[str], estado: str, nota: str, motivo_espera: str | None = None) -> int:
    """El revisor cambia la clasificación de movimientos (también los ya comprobados: se revierte su gasto).
    estado: 'pendiente' (sin comprobar) | 'no_necesario' | 'en_espera' (pendiente, exige motivo_espera).
    Regresa cuántos gastos comprobados se revirtieron."""
    if estado not in ("pendiente", "no_necesario", "en_espera"):
        raise ErrorNube("Clasificación no permitida.")
    if not (nota or "").strip():
        raise ErrorNube("Escribe la nota para el aplicante: por qué se reclasifica.")
    if estado == "en_espera" and not (motivo_espera or "").strip():
        raise ErrorNube("Explica por qué el movimiento queda pendiente.")
    return int(_ejecutar(sb.rpc("reclasificar_movimientos", {"p_movimientos": ids, "p_estado": estado, "p_nota": nota,
                                                             "p_motivo_espera": (motivo_espera or "").strip() or None})) or 0)


def gastos_de_lote(sb, lote_id: str) -> list[dict]:
    """Gastos incluidos en un lote, con los datos de su solicitud."""
    gastos = _ejecutar(sb.table("v_gastos").select("*").eq("lote_id", lote_id).eq("eliminado", False)) or []
    if not gastos:
        return []
    sol_ids = list({g["solicitud_id"] for g in gastos})
    sols = {x["id"]: x for x in (_ejecutar(sb.table("solicitudes").select("id,numero,fecha,description,employee_name,category")
                                           .in_("id", sol_ids)) or [])}
    for g in gastos:
        g["solicitud"] = sols.get(g["solicitud_id"], {})
    return sorted(gastos, key=lambda g: (g["solicitud"].get("numero") or 0, str(g["id"])))


def listar_cobertura(sb, periodo_id: str) -> list[dict]:
    return _ejecutar(sb.table("v_cobertura_mes").select("*").eq("periodo_id", periodo_id)) or []


def estados_cierre_periodo(sb, periodo_id: str) -> dict[str, str]:
    """{cuenta_id: 'abierto'|'cerrado'} del mes dado, para todas las cuentas (vista del revisor)."""
    filas = _ejecutar(sb.table("periodos_cuenta").select("cuenta_id,estado").eq("periodo_id", periodo_id)) or []
    return {f["cuenta_id"]: f["estado"] for f in filas}


def cerrar_mes_cuenta(sb, periodo_id: str, cuenta_id: str) -> None:
    _ejecutar(sb.rpc("cerrar_mes_cuenta", {"p_periodo": periodo_id, "p_cuenta": cuenta_id}))


def reabrir_mes_cuenta(sb, periodo_id: str, cuenta_id: str, motivo: str) -> None:
    _ejecutar(sb.rpc("reabrir_mes_cuenta", {"p_periodo": periodo_id, "p_cuenta": cuenta_id, "p_motivo": motivo}))


def aplicantes_por_cuenta(sb) -> dict[str, str]:
    """{cuenta_id: nombre del aplicante}."""
    filas = _ejecutar(sb.table("perfiles").select("nombre,cuenta_id,rol").eq("rol", "aplicante")) or []
    return {f["cuenta_id"]: f["nombre"] for f in filas if f.get("cuenta_id")}


# ----------------------------------------------------------------------
# Adjuntos (Storage)
# ----------------------------------------------------------------------
def subir_adjunto(sb, cuenta_id: str, etiqueta_mes: str, pdf: bytes) -> str:
    ruta = f"{cuenta_id}/{etiqueta_mes}/{uuid.uuid4().hex}.pdf"
    try:
        sb.storage.from_(BUCKET).upload(path=ruta, file=pdf, file_options={"content-type": "application/pdf"})
    except Exception as e:
        raise ErrorNube(f"No se pudo subir el archivo: {_mensaje(e)}") from e
    return ruta


def borrar_adjuntos_huerfanos(sb, rutas: list[str]) -> None:
    if rutas:
        try:
            sb.storage.from_(BUCKET).remove(rutas)
        except Exception:
            pass


def url_firmada(sb, ruta: str, segundos: int = 3600) -> str | None:
    """Enlace temporal al PDF (para abrirlo en una pestaña nueva). None si no se pudo generar."""
    try:
        r = sb.storage.from_(BUCKET).create_signed_url(ruta, segundos)
        url = r.get("signedURL") or r.get("signedUrl") or r.get("signed_url") if isinstance(r, dict) else None
        if url and url.startswith("/"):
            base = str(getattr(sb, "supabase_url", "") or "").rstrip("/")
            url = f"{base}/storage/v1{url}" if "/storage/v1" not in url else f"{base}{url}"
        return url
    except Exception:
        return None


def descargar_adjunto(sb, ruta: str) -> bytes:
    try:
        return sb.storage.from_(BUCKET).download(ruta)
    except Exception as e:
        raise ErrorNube(f"No se pudo descargar el archivo: {_mensaje(e)}") from e


# ----------------------------------------------------------------------
# Envío del estado de cuenta a revisión (005_envios_estado_cuenta.sql)
# ----------------------------------------------------------------------
def enviar_estado_cuenta(sb, periodo_id: str, nota: str | None = None, solicitud_ids: list[str] | None = None) -> str:
    """Envía a revisión las solicitudes del mes con gastos comprobados y guarda la foto del avance.
    Con `solicitud_ids` solo se envían esas (requiere el script 011); sin él, todas las elegibles."""
    params = {"p_periodo": periodo_id, "p_nota": nota}
    if solicitud_ids is not None:
        params["p_solicitudes"] = solicitud_ids
    try:
        return _ejecutar(sb.rpc("enviar_estado_cuenta", params))
    except ErrorNube as e:
        if solicitud_ids is not None and "p_solicitudes" in str(e):
            raise ErrorNube("Falta correr el script 011_enviar_seleccion.sql en Supabase para enviar solo las solicitudes marcadas.") from e
        raise


def listar_envios(sb, cuenta_id: str | None = None, periodo_id: str | None = None) -> list[dict]:
    q = sb.table("envios_estado_cuenta").select("*")
    if cuenta_id:
        q = q.eq("cuenta_id", cuenta_id)
    if periodo_id:
        q = q.eq("periodo_id", periodo_id)
    return _ejecutar(q.order("enviado_en", desc=True)) or []


COLUMNAS_REVISION = [
    "id", "cuenta_id", "periodo_id", "fecha", "descripcion", "monto", "saldo", "estado", "gasto_id", "categoria",
    "material", "monto_estado", "suma_facturas", "diferencia", "tiene_diferencia", "propina", "solicitud_id",
    "solicitud_numero", "solicitud_estado", "employee_name", "solicitud_descripcion", "request_number",
    "lote_id", "lote_numero", "lote_estado", "fecha_pago", "referencia_pago", "motivo_espera", "espera_desde",
    "nota_revisor", "nota_revisor_en",
]


def listar_movimientos_revision(sb, cuenta_id: str, periodo_id: str) -> pd.DataFrame:
    """Todo el estado de cuenta del mes, un renglón por movimiento, con su solicitud/gasto/lote."""
    def construir():
        return (sb.table("v_movimientos_revision").select("*").eq("cuenta_id", cuenta_id)
                .eq("periodo_id", periodo_id).order("fecha", desc=False).order("id", desc=False))
    filas = _paginado(construir)
    df = pd.DataFrame(filas, columns=COLUMNAS_REVISION) if filas else pd.DataFrame(columns=COLUMNAS_REVISION)
    if not df.empty:
        df["monto"] = df["monto"].astype(float)
    return df


def detalle_uuids_usados(sb, uuids: list[str]) -> dict[str, list[dict]]:
    """Dónde está usado cada UUID: cuenta, periodo, solicitud, fecha de comprobación y envío (script 020).
    Regresa {} si el script todavía no se corre (el mensaje de error sale igual, pero sin detalle)."""
    lista = [u for u in dict.fromkeys(uuids) if u]
    if not lista:
        return {}
    try:
        filas = _ejecutar(sb.rpc("detalle_uuids_usados", {"p_uuids": lista})) or []
    except ErrorNube:
        return {}
    out: dict[str, list[dict]] = {}
    for f in filas:
        out.setdefault(f["uuid_cfdi"], []).append(f)
    return out


def texto_uso_uuid(uuid_cfdi: str, usos: list[dict] | None) -> str:
    """Texto legible de dónde se usó un UUID (en Markdown)."""
    if not usos:
        return f"UUID {uuid_cfdi}"
    partes = []
    for u in usos:
        t = f"cuenta **{u.get('cuenta')}**"
        if u.get("periodo"):
            t += f" · periodo **{u['periodo']}**"
        if u.get("solicitud_numero") is not None:
            t += f" · solicitud **#{u['solicitud_numero']}**"
            if u.get("solicitud_descripcion"):
                t += f" ({str(u['solicitud_descripcion'])[:60]})"
            if u.get("aplicante"):
                t += f" de {u['aplicante']}"
        if u.get("comprobado_en"):
            t += f" · comprobada el {u['comprobado_en']}"
        if u.get("envio_numero") is not None:
            t += f" · enviada a revisión en el envío **#{u['envio_numero']}** el **{u['enviado_en']}**"
        else:
            t += " · todavía no se manda a revisión"
        if u.get("nombre_emisor") or u.get("monto_total") is not None:
            t += f" · factura de {u.get('nombre_emisor') or 's/n'} por ${float(u.get('monto_total') or 0):,.2f}"
        partes.append(t)
    return f"UUID {uuid_cfdi}\n\n" + "\n".join(f"- {p}" for p in partes)


def uuids_usados(sb, uuids: list[str]) -> set[str]:
    """Cuáles de estos UUID de CFDI ya están en alguna factura (que no esté eliminada)."""
    usados: set[str] = set()
    lista = [u for u in dict.fromkeys(uuids) if u]
    for i in range(0, len(lista), 100):
        filas = _ejecutar(sb.table("facturas").select("uuid_cfdi").in_("uuid_cfdi", lista[i:i + 100]).eq("eliminado", False)) or []
        usados |= {f["uuid_cfdi"] for f in filas}
    return usados


# ----------------------------------------------------------------------
# Lotes enviados a revisión (envíos numerados) y reportes
# ----------------------------------------------------------------------
def listar_envio_gastos(sb, cuenta_id: str, periodo_id: str | None = None) -> list[dict]:
    """Cada gasto de cada envío (del mes dado, o de todos) con su resultado (en_revision / aprobado / devuelto)."""
    def construir():
        q = sb.table("v_envio_gastos").select("*").eq("cuenta_id", cuenta_id)
        if periodo_id:
            q = q.eq("periodo_id", periodo_id)
        return q.order("envio_numero", desc=False).order("gasto_id", desc=False)
    return _paginado(construir)


def listar_envios_resumen(sb, cuenta_id: str, periodo_id: str) -> list[dict]:
    """Un renglón por envío: monto enviado vs. aprobado para pago, devuelto, en revisión, pagado y fecha de pago."""
    return _ejecutar(sb.table("v_envios_resumen").select("*").eq("cuenta_id", cuenta_id)
                     .eq("periodo_id", periodo_id).order("numero", desc=False)) or []


def solicitudes_con_pendiente_abierto(sb, cuenta_id: str) -> set[str]:
    """Ids de solicitudes que tienen algún pendiente abierto del revisor (no se pueden reenviar)."""
    pend = _ejecutar(sb.table("gastos_pendientes").select("gasto_id").eq("cuenta_id", cuenta_id).neq("estado", "resuelto")) or []
    if not pend:
        return set()
    ids = list({p["gasto_id"] for p in pend})
    gastos = _ejecutar(sb.table("gastos").select("solicitud_id").in_("id", ids)) or []
    return {g["solicitud_id"] for g in gastos}
