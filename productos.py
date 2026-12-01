from datetime import datetime
import streamlit as st
import streamlit.components.v1 as components
from db import get_connection


# ==========================================================================
# CALLBACKS DE LIMPIEZA DE FILTROS
# ==========================================================================
def _cb_limpiar_prod_p1() -> None:
    st.session_state.pop("filtro_producto_recursos", None)
    st.session_state.filtro_producto_recursos = "-- Seleccione un Producto --"
    st.session_state.filtro_prod_aplicado = False
    st.session_state.accion_productos = None
    st.session_state.filtro_producto_pendiente = None


def _cb_limpiar_asig_p2() -> None:
    st.session_state.pop("filtro_asig_recursos", None)
    st.session_state.filtro_asig_recursos = "-- Seleccione una Asignación --"
    st.session_state.filtro_asig_aplicado = False
    st.session_state.accion_asignaciones = None


# ==========================================================================
# OPERACIONES DE BASE DE DATOS: PRODUCTOS
# ==========================================================================
def listar_productos() -> list[dict]:
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, codigo, nombre, categoria, cantidad_total,
                       cantidad_disponible, estado_catalogo, creado_en
                FROM productos
                ORDER BY id ASC
                """
            )
            return cur.fetchall()
    finally:
        conn.close()


def _comprometido_producto(cursor, producto_id: int) -> int:
    cursor.execute(
        """
        SELECT COALESCE(SUM(cantidad_asignada), 0) AS comprometido
        FROM asignaciones
        WHERE producto_id = %s AND estado = 'ACTIVA'
        """,
        (producto_id,),
    )
    return int(cursor.fetchone()["comprometido"] or 0)


def _crear_producto(
    codigo: str,
    nombre: str,
    categoria: str,
    cantidad_total: int,
    cantidad_disponible: int,
    estado_catalogo: str,
) -> tuple[bool, str]:
    if int(cantidad_disponible) > int(cantidad_total):
        return False, "La cantidad disponible no puede superar la cantidad total."

    cod_limpio = codigo.strip().upper()
    nom_limpio = nombre.strip()
    cat_limpia = categoria.strip()

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO productos
                    (codigo, nombre, categoria, cantidad_total, cantidad_disponible, estado_catalogo)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (
                    cod_limpio, nom_limpio, cat_limpia,
                    int(cantidad_total), int(cantidad_disponible), estado_catalogo,
                ),
            )
        conn.commit()
        st.session_state.filtro_producto_pendiente = f"{cod_limpio} - {nom_limpio}"
        st.session_state.filtro_prod_aplicado = True
        st.session_state.accion_productos = None
        return True, "Producto registrado correctamente."
    except Exception as exc:
        conn.rollback()
        return False, f"No se pudo crear el producto: {exc}"
    finally:
        conn.close()


def _actualizar_producto(
    producto_id: int,
    codigo: str,
    nombre: str,
    categoria: str,
    cantidad_total: int,
    cantidad_disponible: int,
    estado_catalogo: str,
) -> tuple[bool, str]:
    if int(cantidad_disponible) > int(cantidad_total):
        return False, "La cantidad disponible no puede superar la cantidad total."

    cod_limpio = codigo.strip().upper()
    nom_limpio = nombre.strip()
    cat_limpia = categoria.strip()

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            comprometido = _comprometido_producto(cur, producto_id)
            if int(cantidad_total) < comprometido:
                conn.rollback()
                return False, (
                    f"No puedes reducir la cantidad total por debajo de {comprometido} ud. "
                    f"comprometidas en asignaciones ACTIVAS."
                )

            cur.execute(
                """
                UPDATE productos
                SET codigo = %s, nombre = %s, categoria = %s,
                    cantidad_total = %s, cantidad_disponible = %s, estado_catalogo = %s
                WHERE id = %s
                """,
                (
                    cod_limpio, nom_limpio, cat_limpia,
                    int(cantidad_total), int(cantidad_disponible),
                    estado_catalogo, producto_id,
                ),
            )
        conn.commit()
        st.session_state.filtro_producto_pendiente = f"{cod_limpio} - {nom_limpio}"
        st.session_state.filtro_prod_aplicado = True
        st.session_state.accion_productos = None
        return True, "Producto actualizado correctamente."
    except Exception as exc:
        conn.rollback()
        return False, f"No se pudo actualizar el producto: {exc}"
    finally:
        conn.close()


def _eliminar_producto(producto_id: int) -> tuple[bool, str]:
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM productos WHERE id = %s", (producto_id,))
        conn.commit()
        _cb_limpiar_prod_p1()
        return True, "Producto eliminado correctamente."
    except Exception as exc:
        conn.rollback()
        return (
            False,
            "No se pudo eliminar el producto (puede tener asignaciones registradas). "
            "Puedes marcarlo como INACTIVO. Detalle: " + str(exc),
        )
    finally:
        conn.close()


# ==========================================================================
# OPERACIONES DE BASE DE DATOS: ASIGNACIONES
# ==========================================================================
def _listar_usuarios_activos() -> list[dict]:
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, cedula, nombre, usuario, rol, activo
                FROM usuarios
                WHERE activo = 1
                  AND bloqueado_permanente = 0
                  AND (bloqueado_hasta IS NULL OR bloqueado_hasta < NOW())
                ORDER BY nombre ASC
                """
            )
            return cur.fetchall()
    finally:
        conn.close()


def listar_asignaciones(filtro_usuario_id: int | None = None) -> list[dict]:
    """
    Lista asignaciones. Si filtro_usuario_id se provee, filtra por usuario_id
    (para ASIGNACIONES_VER_PROPIAS).
    """
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            base_sql = """
                SELECT
                    a.id,
                    a.usuario_id,
                    u.cedula AS usuario_cedula,
                    u.nombre AS usuario_nombre,
                    u.usuario AS usuario_login,
                    a.producto_id,
                    p.codigo AS producto_codigo,
                    p.nombre AS producto_nombre,
                    a.cantidad_asignada,
                    a.asignado_por,
                    adm.nombre AS asignado_por_nombre,
                    a.fecha_asignacion,
                    a.fecha_devolucion_real,
                    a.estado,
                    a.observaciones
                FROM asignaciones a
                INNER JOIN usuarios u ON u.id = a.usuario_id
                INNER JOIN productos p ON p.id = a.producto_id
                LEFT JOIN usuarios adm ON adm.id = a.asignado_por
            """
            if filtro_usuario_id is not None:
                cur.execute(
                    base_sql + " WHERE a.usuario_id = %s ORDER BY a.fecha_asignacion DESC, a.id DESC",
                    (filtro_usuario_id,),
                )
            else:
                cur.execute(base_sql + " ORDER BY a.fecha_asignacion DESC, a.id DESC")
            return cur.fetchall()
    finally:
        conn.close()


def _registrar_asignacion(
    usuario_id: int,
    producto_id: int,
    cantidad: int,
    asignado_por: int,
    observaciones: str = "",
) -> tuple[bool, str]:
    if int(cantidad) <= 0:
        return False, "La cantidad a asignar debe ser mayor a cero."

    cant = int(cantidad)
    obs = observaciones.strip() or None
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, activo, bloqueado_permanente, bloqueado_hasta
                FROM usuarios WHERE id = %s FOR UPDATE
                """,
                (usuario_id,),
            )
            usr = cur.fetchone()
            if not usr:
                conn.rollback()
                return False, "El usuario destino no existe."
            if not usr.get("activo") or usr.get("bloqueado_permanente"):
                conn.rollback()
                return False, "El usuario destino no está activo o está bloqueado."
            bh = usr.get("bloqueado_hasta")
            if bh and bh > datetime.now():
                conn.rollback()
                return False, "El usuario destino está bloqueado temporalmente."

            cur.execute(
                """
                SELECT id, nombre, cantidad_disponible, estado_catalogo
                FROM productos WHERE id = %s FOR UPDATE
                """,
                (producto_id,),
            )
            prod = cur.fetchone()
            if not prod:
                conn.rollback()
                return False, "El producto seleccionado no existe."
            if prod.get("estado_catalogo") != "ACTIVO":
                conn.rollback()
                return False, "El producto está INACTIVO en el catálogo."
            disp = int(prod.get("cantidad_disponible") or 0)
            if cant > disp:
                conn.rollback()
                return False, f"Stock insuficiente. Disponibles: {disp}, solicitados: {cant}."

            cur.execute(
                """
                UPDATE productos
                SET cantidad_disponible = cantidad_disponible - %s
                WHERE id = %s AND cantidad_disponible >= %s
                """,
                (cant, producto_id, cant),
            )
            if cur.rowcount == 0:
                conn.rollback()
                return False, "No fue posible descontar el stock disponible."

            cur.execute(
                """
                INSERT INTO asignaciones
                    (usuario_id, producto_id, cantidad_asignada, asignado_por, estado, observaciones)
                VALUES (%s, %s, %s, %s, 'ACTIVA', %s)
                """,
                (usuario_id, producto_id, cant, asignado_por, obs),
            )
        conn.commit()
        st.session_state.accion_asignaciones = None
        return True, f"Asignación registrada ({cant} ud. de '{prod['nombre']}')."
    except Exception as exc:
        conn.rollback()
        return False, f"Error al registrar la asignación: {exc}"
    finally:
        conn.close()


def _devolver_asignacion(asignacion_id: int, observaciones_extra: str = "") -> tuple[bool, str]:
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, producto_id, cantidad_asignada, estado, observaciones
                FROM asignaciones WHERE id = %s FOR UPDATE
                """,
                (asignacion_id,),
            )
            asig = cur.fetchone()
            if not asig:
                conn.rollback()
                return False, "La asignación no existe."
            if asig.get("estado") != "ACTIVA":
                conn.rollback()
                return False, "Esta asignación ya está marcada como DEVUELTA."

            cant = int(asig["cantidad_asignada"])
            prod_id = asig["producto_id"]

            cur.execute(
                """
                SELECT id, nombre, cantidad_total, cantidad_disponible
                FROM productos WHERE id = %s FOR UPDATE
                """,
                (prod_id,),
            )
            prod = cur.fetchone()
            if not prod:
                conn.rollback()
                return False, "Producto asociado no encontrado."

            nuevo_disp = int(prod["cantidad_disponible"]) + cant
            if nuevo_disp > int(prod["cantidad_total"]):
                conn.rollback()
                return False, "La devolución excedería el stock total del producto."

            partes = []
            if asig.get("observaciones"):
                partes.append(asig["observaciones"])
            if observaciones_extra.strip():
                partes.append(f"Devuelto: {observaciones_extra.strip()}")
            obs_actual = " | ".join(partes) if partes else None

            cur.execute(
                """
                UPDATE asignaciones
                SET estado = 'DEVUELTA',
                    fecha_devolucion_real = %s,
                    observaciones = %s
                WHERE id = %s
                """,
                (datetime.now(), obs_actual, asignacion_id),
            )
            cur.execute(
                "UPDATE productos SET cantidad_disponible = %s WHERE id = %s",
                (nuevo_disp, prod_id),
            )
        conn.commit()
        st.session_state.accion_asignaciones = None
        return True, f"Devolución registrada. Se reintegraron {cant} ud. a '{prod['nombre']}'."
    except Exception as exc:
        conn.rollback()
        return False, f"Error al devolver la asignación: {exc}"
    finally:
        conn.close()


def _actualizar_asignacion(
    asignacion_id: int,
    cantidad_nueva: int,
    estado_nuevo: str,
    observaciones: str = "",
) -> tuple[bool, str]:
    if int(cantidad_nueva) <= 0:
        return False, "La cantidad asignada debe ser mayor a cero."

    cant_nueva = int(cantidad_nueva)
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, producto_id, cantidad_asignada, estado, fecha_devolucion_real
                FROM asignaciones WHERE id = %s FOR UPDATE
                """,
                (asignacion_id,),
            )
            asig = cur.fetchone()
            if not asig:
                conn.rollback()
                return False, "La asignación no existe."

            prod_id = asig["producto_id"]
            cant_ant = int(asig["cantidad_asignada"])
            est_ant = asig["estado"]

            cur.execute(
                """
                SELECT id, cantidad_total, cantidad_disponible
                FROM productos WHERE id = %s FOR UPDATE
                """,
                (prod_id,),
            )
            prod = cur.fetchone()
            if not prod:
                conn.rollback()
                return False, "Producto asociado no encontrado."

            comprometido_ant = cant_ant if est_ant == "ACTIVA" else 0
            comprometido_nuevo = cant_nueva if estado_nuevo == "ACTIVA" else 0
            delta_disponible = comprometido_ant - comprometido_nuevo

            nuevo_disp = int(prod["cantidad_disponible"]) + delta_disponible
            if nuevo_disp < 0:
                conn.rollback()
                return False, "No hay suficiente stock disponible para aumentar esta asignación activa."
            if nuevo_disp > int(prod["cantidad_total"]):
                conn.rollback()
                return False, "El ajuste excedería la cantidad total del producto."

            fecha_dev = asig.get("fecha_devolucion_real")
            if estado_nuevo == "DEVUELTA" and fecha_dev is None:
                fecha_dev = datetime.now()
            elif estado_nuevo == "ACTIVA":
                fecha_dev = None

            cur.execute(
                """
                UPDATE asignaciones
                SET cantidad_asignada = %s, estado = %s,
                    fecha_devolucion_real = %s, observaciones = %s
                WHERE id = %s
                """,
                (cant_nueva, estado_nuevo, fecha_dev,
                 observaciones.strip() or None, asignacion_id),
            )
            cur.execute(
                "UPDATE productos SET cantidad_disponible = %s WHERE id = %s",
                (nuevo_disp, prod_id),
            )
        conn.commit()
        st.session_state.accion_asignaciones = None
        return True, "Asignación actualizada correctamente."
    except Exception as exc:
        conn.rollback()
        return False, f"Error al actualizar asignación: {exc}"
    finally:
        conn.close()


def _eliminar_asignacion(asignacion_id: int) -> tuple[bool, str]:
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, producto_id, cantidad_asignada, estado
                FROM asignaciones WHERE id = %s FOR UPDATE
                """,
                (asignacion_id,),
            )
            asig = cur.fetchone()
            if not asig:
                conn.rollback()
                return False, "La asignación no existe."

            if asig.get("estado") == "ACTIVA":
                cur.execute(
                    """
                    UPDATE productos
                    SET cantidad_disponible = LEAST(cantidad_total, cantidad_disponible + %s)
                    WHERE id = %s
                    """,
                    (int(asig["cantidad_asignada"]), asig["producto_id"]),
                )

            cur.execute("DELETE FROM asignaciones WHERE id = %s", (asignacion_id,))
        conn.commit()
        _cb_limpiar_asig_p2()
        return True, "Asignación eliminada correctamente."
    except Exception as exc:
        conn.rollback()
        return False, f"Error al eliminar asignación: {exc}"
    finally:
        conn.close()


# ==========================================================================
# RENDERIZADO DE TABLAS HTML
# ==========================================================================
def _tabla_productos_html(datos: list[dict]) -> None:
    html_lineas = [
        """
        <style>
            .tabla-recursos-prod { width: 100%; border-collapse: collapse; font-family: Arial, sans-serif; }
            .tabla-recursos-prod th {
                background-color: #064e3b !important;
                color: #FFFFFF !important;
                font-weight: bold !important;
                text-align: center !important;
                padding: 12px 10px;
                border: 1px solid #dee2e6 !important;
                font-size: 13px;
                text-transform: uppercase;
            }
            .tabla-recursos-prod td {
                color: #0f172a !important;
                border: 1px solid #dee2e6 !important;
                padding: 10px;
                text-align: left;
                font-size: 13px;
            }
            .tabla-recursos-prod tr:nth-child(even) { background-color: #f8faf9; }
        </style>
        """,
        '<table class="tabla-recursos-prod"><thead><tr>'
        '<th style="width: 14%;">CÓDIGO</th>'
        '<th style="width: 28%;">PRODUCTO</th>'
        '<th style="width: 20%;">CATEGORÍA</th>'
        '<th style="width: 12%;">TOTAL</th>'
        '<th style="width: 13%;">DISPONIBLE</th>'
        '<th style="width: 13%;">ESTATUS</th>'
        "</tr></thead><tbody>",
    ]

    for p in datos:
        activo = p.get("estado_catalogo") == "ACTIVO"
        estado_html = (
            '<span style="color: #047857; font-weight: bold;">ACTIVO</span>'
            if activo
            else '<span style="color: #b91c1c; font-weight: bold;">INACTIVO</span>'
        )
        html_lineas.append("<tr>")
        html_lineas.append(f'<td style="text-align: center;"><code>{p["codigo"]}</code></td>')
        html_lineas.append(f'<td><b>{p["nombre"]}</b></td>')
        html_lineas.append(f'<td>{p["categoria"]}</td>')
        html_lineas.append(f'<td style="text-align: center;">{int(p["cantidad_total"])}</td>')
        html_lineas.append(f'<td style="text-align: center;"><b>{int(p["cantidad_disponible"])}</b></td>')
        html_lineas.append(f'<td style="text-align: center;">{estado_html}</td>')
        html_lineas.append("</tr>")

    html_lineas.append("</tbody></table>")
    components.html(
        "".join(html_lineas),
        height=max(140, len(datos) * 44 + 62),
        scrolling=True,
    )


def _tabla_asignaciones_html(datos: list[dict]) -> None:
    html_lineas = [
        """
        <style>
            .tabla-recursos-asig { width: 100%; border-collapse: collapse; font-family: Arial, sans-serif; }
            .tabla-recursos-asig th {
                background-color: #064e3b !important;
                color: #FFFFFF !important;
                font-weight: bold !important;
                text-align: center !important;
                padding: 12px 10px;
                border: 1px solid #dee2e6 !important;
                font-size: 13px;
                text-transform: uppercase;
            }
            .tabla-recursos-asig td {
                color: #0f172a !important;
                border: 1px solid #dee2e6 !important;
                padding: 10px;
                text-align: left;
                font-size: 13px;
            }
            .tabla-recursos-asig tr:nth-child(even) { background-color: #f8faf9; }
        </style>
        """,
        '<table class="tabla-recursos-asig"><thead><tr>'
        '<th style="width: 22%;">USUARIO</th>'
        '<th style="width: 24%;">PRODUCTO</th>'
        '<th style="width: 10%;">CANT.</th>'
        '<th style="width: 12%;">ESTATUS</th>'
        '<th style="width: 16%;">ASIGNACIÓN</th>'
        '<th style="width: 16%;">DEVOLUCIÓN</th>'
        "</tr></thead><tbody>",
    ]

    for a in datos:
        activa = a.get("estado") == "ACTIVA"
        estado_html = (
            '<span style="color: #b45309; font-weight: bold;">ACTIVA</span>'
            if activa
            else '<span style="color: #047857; font-weight: bold;">DEVUELTA</span>'
        )
        f_asig = str(a["fecha_asignacion"])[:16] if a.get("fecha_asignacion") else "—"
        f_dev = str(a["fecha_devolucion_real"])[:16] if a.get("fecha_devolucion_real") else "—"

        html_lineas.append("<tr>")
        html_lineas.append(
            f'<td><b>{a["usuario_nombre"]}</b> <br><small><code>{a["usuario_cedula"]}</code></small></td>'
        )
        html_lineas.append(f'<td><code>{a["producto_codigo"]}</code> · {a["producto_nombre"]}</td>')
        html_lineas.append(f'<td style="text-align: center;"><b>{int(a["cantidad_asignada"])}</b></td>')
        html_lineas.append(f'<td style="text-align: center;">{estado_html}</td>')
        html_lineas.append(f'<td style="text-align: center; font-size: 12px;">{f_asig}</td>')
        html_lineas.append(f'<td style="text-align: center; font-size: 12px;">{f_dev}</td>')
        html_lineas.append("</tr>")

    html_lineas.append("</tbody></table>")
    components.html(
        "".join(html_lineas),
        height=max(140, len(datos) * 48 + 65),
        scrolling=True,
    )


def _estilos_modulo_recursos() -> None:
    st.markdown(
        """
        <style>
            .info-producto-gestion {
                color: #334155;
                font-size: 18px;
                font-weight: 500;
                margin-bottom: 14px;
                margin-top: 2px;
            }
            .info-producto-gestion span { color: #064e3b; font-weight: 700; }
            .modulo-recursos div.stButton > button,
            .modulo-recursos div[data-testid="stFormSubmitButton"] > button {
                background: #064e3b !important;
                color: #ffffff !important;
                border: 1px solid #064e3b !important;
                border-radius: 0px !important;
                font-weight: 700 !important;
                text-transform: uppercase !important;
                height: 42px !important;
                letter-spacing: 0.03em;
                transition: 0.25s ease;
            }
            .modulo-recursos div.stButton > button p,
            .modulo-recursos div[data-testid="stFormSubmitButton"] > button p {
                color: #ffffff !important;
                font-weight: 700 !important;
            }
            .modulo-recursos div.stButton > button:hover,
            .modulo-recursos div[data-testid="stFormSubmitButton"] > button:hover {
                background: #022c22 !important;
                border: 1px solid #f59e0b !important;
                color: #fcd34d !important;
            }
            .modulo-recursos div.stButton > button:hover p,
            .modulo-recursos div[data-testid="stFormSubmitButton"] > button:hover p {
                color: #fcd34d !important;
            }
        </style>
        """,
        unsafe_allow_html=True,
    )


# ==========================================================================
# VISTA: GESTIÓN DE PRODUCTOS (solo Productos)
# ==========================================================================
def mostrar_gestion_productos(usuario_actual: dict | None = None) -> None:
    usr_ctx = usuario_actual or st.session_state.get("usuario") or {}
    actor_id = usr_ctx.get("id")
    user_login = usr_ctx.get("usuario", "Sistema")
    cargo_actual = usr_ctx.get("cargo") or "Operador"
    permisos = usr_ctx.get("permisos", [])

    if "PRODUCTOS_GESTIONAR" not in permisos:
        st.error("🚫 Acceso denegado. No tienes permiso para administrar productos.")
        return

    if "filtro_producto_recursos" not in st.session_state:
        st.session_state.filtro_producto_recursos = "-- Seleccione un Producto --"
    if "filtro_prod_aplicado" not in st.session_state:
        st.session_state.filtro_prod_aplicado = False
    if "accion_productos" not in st.session_state:
        st.session_state.accion_productos = None
    if "filtro_producto_pendiente" not in st.session_state:
        st.session_state.filtro_producto_pendiente = None

    if st.query_params.get("_limpiar_prod") == "1":
        _cb_limpiar_prod_p1()
        del st.query_params["_limpiar_prod"]
        st.rerun()

    _estilos_modulo_recursos()

    st.markdown(
        '<h2 style="color:#064e3b; margin-bottom: 0.25rem;">📦 Gestión de Productos</h2>',
        unsafe_allow_html=True,
    )
    st.markdown(
        f'<div class="info-producto-gestion">👤 <span>Operador:</span> {cargo_actual} ({user_login})</div>',
        unsafe_allow_html=True,
    )

    st.markdown('<div class="modulo-recursos">', unsafe_allow_html=True)

    productos = listar_productos()
    mapeo_prod = {f"{p['codigo']} - {p['nombre']}": p["id"] for p in productos}
    opciones_prod = ["-- Seleccione un Producto --", "-- Todos los Productos --"] + list(mapeo_prod.keys())

    pendiente = st.session_state.get("filtro_producto_pendiente")
    if pendiente and pendiente in opciones_prod:
        st.session_state.filtro_producto_recursos = pendiente
        st.session_state.filtro_producto_pendiente = None

    if st.session_state.filtro_producto_recursos not in opciones_prod:
        st.session_state.filtro_producto_recursos = "-- Seleccione un Producto --"

    col_f1, col_f2, col_f3 = st.columns([3, 1, 1])
    with col_f1:
        st.selectbox(
            "Filtrar Productos:",
            options=opciones_prod,
            key="filtro_producto_recursos",
            label_visibility="collapsed",
        )
    with col_f2:
        if st.button("🔍 Filtrar", key="btn_filtrar_prod_p1", use_container_width=True):
            st.session_state.filtro_prod_aplicado = True
            st.session_state.accion_productos = None
            st.rerun()
    with col_f3:
        if st.button("🧹 Limpiar", key="btn_limpiar_prod_p1", use_container_width=True):
            st.query_params["_limpiar_prod"] = "1"
            st.rerun()

    filtro_actual = st.session_state.filtro_producto_recursos
    filtro_aplicado = st.session_state.filtro_prod_aplicado
    mostrar_todos = filtro_actual == "-- Todos los Productos --"
    hay_filtro_especifico = (
        filtro_actual != "-- Seleccione un Producto --"
        and filtro_actual != "-- Todos los Productos --"
    )

    datos_filtrados = []
    if not filtro_aplicado:
        st.info(
            "📦 Seleccione un producto o 'Todos los Productos' y presione 'Filtrar' "
            "para consultar y administrar el catálogo."
        )
    elif filtro_actual == "-- Seleccione un Producto --":
        st.warning("⚠️ Por favor, seleccione una opción válida y presione 'Filtrar'.")
    elif mostrar_todos:
        datos_filtrados = productos
        if datos_filtrados:
            st.success(f"✅ Mostrando {len(datos_filtrados)} productos")
    elif hay_filtro_especifico and filtro_actual in mapeo_prod:
        id_sel = mapeo_prod[filtro_actual]
        datos_filtrados = [p for p in productos if p["id"] == id_sel]
        if datos_filtrados:
            st.success("✅ Mostrando producto seleccionado")

    if datos_filtrados:
        _tabla_productos_html(datos_filtrados)
        st.markdown("---")

    if not filtro_aplicado:
        if st.button("➕ Registrar Producto", key="btn_registrar_prod", use_container_width=True):
            st.session_state.accion_productos = "registrar"
            st.rerun()
    else:
        if hay_filtro_especifico and datos_filtrados:
            col_b1, col_b2 = st.columns(2)
            if col_b1.button("📝 Editar Producto", key="btn_editar_prod", use_container_width=True):
                st.session_state.accion_productos = "editar"
                st.rerun()
            if col_b2.button("🗑️ Eliminar Producto", key="btn_eliminar_prod", use_container_width=True):
                st.session_state.accion_productos = "eliminar"
                st.rerun()
        elif mostrar_todos:
            col_t1, col_t2 = st.columns([2, 1])
            with col_t1:
                st.info(
                    "ℹ️ Con 'Todos los Productos' solo puede visualizar el catálogo. "
                    "Para editar o eliminar, filtre por un producto específico."
                )
            with col_t2:
                if st.button("➕ Registrar Producto", key="btn_registrar_prod_todos", use_container_width=True):
                    st.session_state.accion_productos = "registrar"
                    st.rerun()

    # FORMULARIO: REGISTRAR PRODUCTO
    if st.session_state.get("accion_productos") == "registrar":
        st.markdown("### 📥 Nuevo Producto")
        with st.form("form_alta_producto_recursos"):
            c1, c2 = st.columns(2)
            f_codigo = c1.text_input("Código del producto:", placeholder="PROD-001")
            f_nombre = c2.text_input("Nombre del producto:", placeholder="Laptop corporativa")
            f_categoria = c1.text_input("Categoría:", placeholder="Equipos / Periféricos / Licencias")
            f_estado = c2.selectbox("Estado en catálogo:", ["ACTIVO", "INACTIVO"])
            f_total = c1.number_input("Cantidad total:", min_value=0, step=1, value=10)
            f_disp = c2.number_input("Cantidad disponible:", min_value=0, step=1, value=10)

            col_btn1, col_btn2 = st.columns(2)
            guardar_click = col_btn1.form_submit_button("💾 Guardar Producto", use_container_width=True)
            cancelar_click = col_btn2.form_submit_button("❌ Cancelar", use_container_width=True)

            if cancelar_click:
                st.session_state.accion_productos = None
                st.rerun()

            if guardar_click:
                if not f_codigo.strip() or not f_nombre.strip() or not f_categoria.strip():
                    st.error("❌ Código, nombre y categoría son obligatorios.")
                else:
                    ok, msg = _crear_producto(
                        f_codigo, f_nombre, f_categoria, f_total, f_disp, f_estado
                    )
                    if ok:
                        st.success(f"✅ {msg}")
                        st.rerun()
                    else:
                        st.error(f"❌ {msg}")

    # FORMULARIO: EDITAR PRODUCTO
    if st.session_state.get("accion_productos") == "editar" and hay_filtro_especifico and datos_filtrados:
        st.markdown("### 📝 Edición de Producto")
        p_sel = datos_filtrados[0]

        with st.form("form_edicion_producto_recursos"):
            c1, c2 = st.columns(2)
            e_codigo = c1.text_input("Código del producto:", value=p_sel["codigo"])
            e_nombre = c2.text_input("Nombre del producto:", value=p_sel["nombre"])
            e_categoria = c1.text_input("Categoría:", value=p_sel["categoria"])
            estados = ["ACTIVO", "INACTIVO"]
            idx_est = estados.index(p_sel["estado_catalogo"]) if p_sel["estado_catalogo"] in estados else 0
            e_estado = c2.selectbox("Estado en catálogo:", estados, index=idx_est)
            e_total = c1.number_input(
                "Cantidad total:", min_value=0, step=1, value=int(p_sel["cantidad_total"])
            )
            e_disp = c2.number_input(
                "Cantidad disponible:", min_value=0, step=1, value=int(p_sel["cantidad_disponible"])
            )

            col_btn1, col_btn2 = st.columns(2)
            aplicar_click = col_btn1.form_submit_button("💾 Aplicar Cambios", use_container_width=True)
            cancelar_click = col_btn2.form_submit_button("❌ Cancelar", use_container_width=True)

            if cancelar_click:
                st.session_state.accion_productos = None
                st.rerun()

            if aplicar_click:
                if not e_codigo.strip() or not e_nombre.strip() or not e_categoria.strip():
                    st.error("❌ Código, nombre y categoría son obligatorios.")
                else:
                    ok, msg = _actualizar_producto(
                        p_sel["id"], e_codigo, e_nombre, e_categoria, e_total, e_disp, e_estado
                    )
                    if ok:
                        st.success(f"✅ {msg}")
                        st.rerun()
                    else:
                        st.error(f"❌ {msg}")

    # FORMULARIO: ELIMINAR PRODUCTO
    if st.session_state.get("accion_productos") == "eliminar" and hay_filtro_especifico and datos_filtrados:
        st.markdown("### 🗑️ Eliminación de Producto")
        p_sel = datos_filtrados[0]
        st.warning(f"⚠️ Vas a eliminar el producto **{p_sel['nombre']}** (`{p_sel['codigo']}`).")

        with st.form("form_eliminacion_producto_recursos"):
            confirmar = st.checkbox("Confirmo que deseo eliminar este producto")
            col_btn1, col_btn2 = st.columns(2)
            eliminar_click = col_btn1.form_submit_button(
                "🗑️ Eliminar Definitivamente", use_container_width=True
            )
            cancelar_click = col_btn2.form_submit_button("❌ Cancelar", use_container_width=True)

            if cancelar_click:
                st.session_state.accion_productos = None
                st.rerun()

            if eliminar_click:
                if not confirmar:
                    st.error("❌ Debes marcar la casilla de confirmación antes de eliminar.")
                else:
                    ok, msg = _eliminar_producto(p_sel["id"])
                    if ok:
                        st.success(f"✅ {msg}")
                        st.rerun()
                    else:
                        st.error(f"❌ {msg}")

    st.markdown("</div>", unsafe_allow_html=True)


# ==========================================================================
# VISTA: GESTIÓN DE ASIGNACIONES (solo Asignaciones)
# ==========================================================================
def mostrar_gestion_asignaciones(usuario_actual: dict | None = None) -> None:
    usr_ctx = usuario_actual or st.session_state.get("usuario") or {}
    actor_id = usr_ctx.get("id")
    user_login = usr_ctx.get("usuario", "Sistema")
    cargo_actual = usr_ctx.get("cargo") or "Operador"
    permisos = set(usr_ctx.get("permisos", []))

    puede_gestionar = "ASIGNACIONES_GESTIONAR" in permisos
    puede_ver_todas = "ASIGNACIONES_VER_TODAS" in permisos
    puede_ver_propias = "ASIGNACIONES_VER_PROPIAS" in permisos

    if not (puede_gestionar or puede_ver_todas or puede_ver_propias):
        st.error("🚫 Acceso denegado. No tienes permiso para consultar asignaciones.")
        return

    # Determinar alcance de lectura
    if puede_gestionar or puede_ver_todas:
        alcance_todas = True
        subtitulo = "Mostrando todas las asignaciones registradas."
    else:
        alcance_todas = False
        subtitulo = "Mostrando únicamente los productos asignados a tu cuenta."

    if "filtro_asig_recursos" not in st.session_state:
        st.session_state.filtro_asig_recursos = "-- Seleccione una Asignación --"
    if "filtro_asig_aplicado" not in st.session_state:
        st.session_state.filtro_asig_aplicado = False
    if "accion_asignaciones" not in st.session_state:
        st.session_state.accion_asignaciones = None

    if st.query_params.get("_limpiar_asig") == "1":
        _cb_limpiar_asig_p2()
        del st.query_params["_limpiar_asig"]
        st.rerun()

    _estilos_modulo_recursos()

    st.markdown(
        '<h2 style="color:#064e3b; margin-bottom: 0.25rem;">📋 Asignaciones de Recursos</h2>',
        unsafe_allow_html=True,
    )
    st.markdown(
        f'<div class="info-producto-gestion">👤 <span>Operador:</span> {cargo_actual} ({user_login})</div>',
        unsafe_allow_html=True,
    )
    st.caption(subtitulo)

    st.markdown('<div class="modulo-recursos">', unsafe_allow_html=True)

    # Cargar datos según alcance
    filtro_usuario_id = None if alcance_todas else usr_ctx.get("id")
    asignaciones = listar_asignaciones(filtro_usuario_id=filtro_usuario_id)

    usuarios_activos: list[dict] = []
    productos_activos: list[dict] = []
    if puede_gestionar:
        usuarios_activos = _listar_usuarios_activos()
        productos_activos = [p for p in listar_productos() if p.get("estado_catalogo") == "ACTIVO"]

    mapeo_asig = {
        f"#{a['id']} · {a['usuario_nombre']} -> {a['producto_codigo']} ({a['estado']})": a["id"]
        for a in asignaciones
    }
    opciones_asig = ["-- Seleccione una Asignación --", "-- Todas las Asignaciones --"] + list(
        mapeo_asig.keys()
    )

    if st.session_state.filtro_asig_recursos not in opciones_asig:
        st.session_state.filtro_asig_recursos = "-- Seleccione una Asignación --"

    col_a1, col_a2, col_a3 = st.columns([3, 1, 1])
    with col_a1:
        st.selectbox(
            "Filtrar Asignaciones:",
            options=opciones_asig,
            key="filtro_asig_recursos",
            label_visibility="collapsed",
        )
    with col_a2:
        if st.button("🔍 Filtrar", key="btn_filtrar_asig_p2", use_container_width=True):
            st.session_state.filtro_asig_aplicado = True
            st.session_state.accion_asignaciones = None
            st.rerun()
    with col_a3:
        if st.button("🧹 Limpiar", key="btn_limpiar_asig_p2", use_container_width=True):
            st.query_params["_limpiar_asig"] = "1"
            st.rerun()

    filtro_asig = st.session_state.filtro_asig_recursos
    filtro_asig_ap = st.session_state.filtro_asig_aplicado
    mostrar_todas_asig = filtro_asig == "-- Todas las Asignaciones --"
    hay_asig_especifica = (
        filtro_asig != "-- Seleccione una Asignación --"
        and filtro_asig != "-- Todas las Asignaciones --"
    )

    datos_asig = []
    if not filtro_asig_ap:
        st.info(
            "📋 Seleccione una asignación o 'Todas las Asignaciones' y presione 'Filtrar' "
            "para administrar entregas y devoluciones."
        )
    elif filtro_asig == "-- Seleccione una Asignación --":
        st.warning("⚠️ Por favor, seleccione una opción válida y presione 'Filtrar'.")
    elif mostrar_todas_asig:
        datos_asig = asignaciones
        if datos_asig:
            st.success(f"✅ Mostrando {len(datos_asig)} asignaciones")
        else:
            st.info("ℹ️ No hay asignaciones registradas en la base de datos.")
    elif hay_asig_especifica and filtro_asig in mapeo_asig:
        id_asig = mapeo_asig[filtro_asig]
        datos_asig = [a for a in asignaciones if a["id"] == id_asig]
        if datos_asig:
            st.success("✅ Mostrando asignación seleccionada")

    if datos_asig:
        _tabla_asignaciones_html(datos_asig)
        st.markdown("---")

    # BOTONES DE ACCIÓN — solo si puede_gestionar
    if puede_gestionar:
        if not filtro_asig_ap:
            if st.button("➕ Registrar Asignación", key="btn_registrar_asig", use_container_width=True):
                st.session_state.accion_asignaciones = "registrar"
                st.rerun()
        else:
            if hay_asig_especifica and datos_asig:
                asig_sel = datos_asig[0]
                if asig_sel.get("estado") == "ACTIVA":
                    col_ab1, col_ab2, col_ab3 = st.columns(3)
                    if col_ab1.button(
                        "↩️ Registrar Devolución", key="btn_devolver_asig", use_container_width=True
                    ):
                        st.session_state.accion_asignaciones = "devolver"
                        st.rerun()
                    if col_ab2.button(
                        "📝 Editar Asignación", key="btn_editar_asig", use_container_width=True
                    ):
                        st.session_state.accion_asignaciones = "editar"
                        st.rerun()
                    if col_ab3.button(
                        "🗑️ Eliminar Asignación", key="btn_eliminar_asig", use_container_width=True
                    ):
                        st.session_state.accion_asignaciones = "eliminar"
                        st.rerun()
                else:
                    col_ab1, col_ab2 = st.columns(2)
                    if col_ab1.button(
                        "📝 Editar Asignación", key="btn_editar_asig_dev", use_container_width=True
                    ):
                        st.session_state.accion_asignaciones = "editar"
                        st.rerun()
                    if col_ab2.button(
                        "🗑️ Eliminar Asignación", key="btn_eliminar_asig_dev", use_container_width=True
                    ):
                        st.session_state.accion_asignaciones = "eliminar"
                        st.rerun()
            elif mostrar_todas_asig:
                col_at1, col_at2 = st.columns([2, 1])
                with col_at1:
                    st.info(
                        "ℹ️ Con 'Todas las Asignaciones' solo puede visualizar el listado. "
                        "Para devolver, editar o eliminar, filtre por una asignación específica."
                    )
                with col_at2:
                    if st.button(
                        "➕ Registrar Asignación", key="btn_registrar_asig_todas", use_container_width=True
                    ):
                        st.session_state.accion_asignaciones = "registrar"
                        st.rerun()

    # FORMULARIO: REGISTRAR ASIGNACIÓN (solo gestores)
    if puede_gestionar and st.session_state.get("accion_asignaciones") == "registrar":
        st.markdown("### 📥 Nueva Asignación de Producto")
        if not usuarios_activos or not productos_activos:
            st.warning(
                "⚠️ Debe existir al menos un usuario activo y un producto ACTIVO "
                "para registrar una asignación."
            )
        else:
            mapa_usr = {
                f"{u['nombre']} (@{u['usuario']} · CI {u['cedula']})": u["id"]
                for u in usuarios_activos
            }
            mapa_p_act = {
                f"{p['codigo']} - {p['nombre']} (Disp: {p['cantidad_disponible']})": p["id"]
                for p in productos_activos
            }
            with st.form("form_alta_asignacion_recursos"):
                c1, c2, c3 = st.columns([2, 2, 1])
                f_usr = c1.selectbox("Usuario:", list(mapa_usr.keys()))
                f_prod = c2.selectbox("Producto:", list(mapa_p_act.keys()))
                f_cant = c3.number_input("Cantidad:", min_value=1, step=1, value=1)
                f_obs = st.text_input("Observaciones:", placeholder="Ej. Entrega de equipo")

                col_btn1, col_btn2 = st.columns(2)
                guardar_a = col_btn1.form_submit_button(
                    "💾 Guardar Asignación", use_container_width=True
                )
                cancelar_a = col_btn2.form_submit_button("❌ Cancelar", use_container_width=True)

                if cancelar_a:
                    st.session_state.accion_asignaciones = None
                    st.rerun()

                if guardar_a:
                    if not actor_id:
                        st.error("❌ No se pudo identificar el usuario que ejecuta la asignación.")
                    else:
                        ok, msg = _registrar_asignacion(
                            usuario_id=mapa_usr[f_usr],
                            producto_id=mapa_p_act[f_prod],
                            cantidad=int(f_cant),
                            asignado_por=int(actor_id),
                            observaciones=f_obs,
                        )
                        if ok:
                            st.success(f"✅ {msg}")
                            st.rerun()
                        else:
                            st.error(f"❌ {msg}")

    # FORMULARIO: DEVOLVER (solo gestores)
    if (
        puede_gestionar
        and st.session_state.get("accion_asignaciones") == "devolver"
        and hay_asig_especifica
        and datos_asig
    ):
        st.markdown("### ↩️ Devolución de Asignación")
        asig_sel = datos_asig[0]
        st.info(
            f"ℹ️ Devolviendo **{int(asig_sel['cantidad_asignada'])} ud.** de "
            f"**{asig_sel['producto_nombre']}** asignadas a **{asig_sel['usuario_nombre']}**."
        )
        with st.form("form_devolver_asignacion_recursos"):
            obs_dev = st.text_input("Observación de devolución (opcional):")
            col_btn1, col_btn2 = st.columns(2)
            dev_click = col_btn1.form_submit_button(
                "💾 Confirmar Devolución", use_container_width=True
            )
            cancelar_dev = col_btn2.form_submit_button("❌ Cancelar", use_container_width=True)

            if cancelar_dev:
                st.session_state.accion_asignaciones = None
                st.rerun()

            if dev_click:
                ok, msg = _devolver_asignacion(asig_sel["id"], obs_dev)
                if ok:
                    st.success(f"✅ {msg}")
                    st.rerun()
                else:
                    st.error(f"❌ {msg}")

    # FORMULARIO: EDITAR (solo gestores)
    if (
        puede_gestionar
        and st.session_state.get("accion_asignaciones") == "editar"
        and hay_asig_especifica
        and datos_asig
    ):
        st.markdown("### 📝 Edición de Asignación")
        asig_sel = datos_asig[0]

        with st.form("form_editar_asignacion_recursos"):
            c1, c2 = st.columns(2)
            e_cant = c1.number_input(
                "Cantidad asignada:",
                min_value=1,
                step=1,
                value=int(asig_sel["cantidad_asignada"]),
            )
            estados_a = ["ACTIVA", "DEVUELTA"]
            idx_ea = estados_a.index(asig_sel["estado"]) if asig_sel["estado"] in estados_a else 0
            e_est = c2.selectbox("Estatus:", estados_a, index=idx_ea)
            e_obs = st.text_input("Observaciones:", value=asig_sel.get("observaciones") or "")

            col_btn1, col_btn2 = st.columns(2)
            guardar_ed = col_btn1.form_submit_button(
                "💾 Aplicar Cambios", use_container_width=True
            )
            cancelar_ed = col_btn2.form_submit_button("❌ Cancelar", use_container_width=True)

            if cancelar_ed:
                st.session_state.accion_asignaciones = None
                st.rerun()

            if guardar_ed:
                ok, msg = _actualizar_asignacion(asig_sel["id"], int(e_cant), e_est, e_obs)
                if ok:
                    st.success(f"✅ {msg}")
                    st.rerun()
                else:
                    st.error(f"❌ {msg}")

    # FORMULARIO: ELIMINAR (solo gestores)
    if (
        puede_gestionar
        and st.session_state.get("accion_asignaciones") == "eliminar"
        and hay_asig_especifica
        and datos_asig
    ):
        st.markdown("### 🗑️ Eliminación de Asignación")
        asig_sel = datos_asig[0]
        st.warning(
            f"⚠️ Vas a eliminar la asignación **#{asig_sel['id']}** de "
            f"**{asig_sel['producto_nombre']}** para **{asig_sel['usuario_nombre']}**."
        )

        with st.form("form_eliminar_asignacion_recursos"):
            confirmar_del = st.checkbox("Confirmo que deseo eliminar esta asignación")
            col_btn1, col_btn2 = st.columns(2)
            del_click = col_btn1.form_submit_button(
                "🗑️ Eliminar Definitivamente", use_container_width=True
            )
            cancelar_del = col_btn2.form_submit_button("❌ Cancelar", use_container_width=True)

            if cancelar_del:
                st.session_state.accion_asignaciones = None
                st.rerun()

            if del_click:
                if not confirmar_del:
                    st.error("❌ Debes marcar la casilla de confirmación antes de eliminar.")
                else:
                    ok, msg = _eliminar_asignacion(asig_sel["id"])
                    if ok:
                        st.success(f"✅ {msg}")
                        st.rerun()
                    else:
                        st.error(f"❌ {msg}")

    st.markdown("</div>", unsafe_allow_html=True)