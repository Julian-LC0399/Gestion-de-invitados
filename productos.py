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
                FROM productos ORDER BY id ASC
                """
            )
            return cur.fetchall()
    finally:
        conn.close()


def _comprometido_producto(cursor, producto_id: int) -> int:
    cursor.execute(
        """
        SELECT COALESCE(SUM(cantidad_asignada), 0) AS comprometido
        FROM asignaciones WHERE producto_id = %s AND estado = 'ACTIVA'
        """, (producto_id,)
    )
    return int(cursor.fetchone()["comprometido"] or 0)


def _crear_producto(
    codigo: str, nombre: str, categoria: str,
    cantidad_total: int, cantidad_disponible: int, estado_catalogo: str,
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
                (cod_limpio, nom_limpio, cat_limpia, int(cantidad_total), int(cantidad_disponible), estado_catalogo),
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
    producto_id: int, codigo: str, nombre: str, categoria: str,
    cantidad_total: int, cantidad_disponible: int, estado_catalogo: str,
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
                return False, f"No puedes reducir la cantidad total por debajo de {comprometido} ud. comprometidas en asignaciones ACTIVAS."

            cur.execute(
                """
                UPDATE productos
                SET codigo = %s, nombre = %s, categoria = %s,
                    cantidad_total = %s, cantidad_disponible = %s, estado_catalogo = %s
                WHERE id = %s
                """,
                (cod_limpio, nom_limpio, cat_limpia, int(cantidad_total), int(cantidad_disponible), estado_catalogo, producto_id),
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
        return False, "No se pudo eliminar el producto (puede tener asignaciones registradas). Puedes marcarlo como INACTIVO. Detalle: " + str(exc)
    finally:
        conn.close()


# ==========================================================================
# RENDERIZADO DE TABLAS HTML (CON ESTILOS INYECTADOS PARA EL IFRAME)
# ==========================================================================
def _tabla_productos_html(datos: list[dict]) -> None:
    html_lineas = [
        """
        <style>
            body { margin: 0; padding: 0; background-color: transparent; }
            .tabla-recursos { width: 100%; border-collapse: collapse; font-family: 'Segoe UI', Arial, sans-serif; }
            .tabla-recursos th { background-color: #0D47A1 !important; color: #FFFFFF !important; font-weight: bold; text-align: center; padding: 10px; border: 1px solid #dee2e6; font-size: 13px; text-transform: uppercase; }
            .tabla-recursos td { color: #1A2332; border: 1px solid #dee2e6; padding: 10px; text-align: left; font-size: 13px; }
            .tabla-recursos tr:nth-child(even) { background-color: #F5F9FF; }
            .text-success { color: #047857; font-weight: bold; }
            .text-danger { color: #b91c1c; font-weight: bold; }
            code { background-color: rgba(0,0,0,0.05); padding: 2px 4px; border-radius: 4px; font-family: monospace; }
        </style>
        """,
        '<table class="tabla-recursos"><thead><tr>'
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
        estado_html = '<span class="text-success">ACTIVO</span>' if activo else '<span class="text-danger">INACTIVO</span>'

        html_lineas.append("<tr>")
        html_lineas.append(f'<td style="text-align: center;"><code>{p["codigo"]}</code></td>')
        html_lineas.append(f'<td><b>{p["nombre"]}</b></td>')
        html_lineas.append(f'<td>{p["categoria"]}</td>')
        html_lineas.append(f'<td style="text-align: center;">{int(p["cantidad_total"])}</td>')
        html_lineas.append(f'<td style="text-align: center;"><b>{int(p["cantidad_disponible"])}</b></td>')
        html_lineas.append(f'<td style="text-align: center;">{estado_html}</td>')
        html_lineas.append("</tr>")

    html_lineas.append("</tbody></table>")
    components.html("".join(html_lineas), height=max(140, len(datos) * 44 + 62), scrolling=True)


# ==========================================================================
# VISTA: GESTIÓN DE PRODUCTOS
# ==========================================================================
def mostrar_gestion_productos(usuario_actual: dict | None = None) -> None:
    usr_ctx = usuario_actual or st.session_state.get("usuario") or {}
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

    st.markdown(
        '<h2 class="modulo-titulo-principal">📦 Gestión de Productos</h2>',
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
        st.selectbox("Filtrar Productos:", options=opciones_prod, key="filtro_producto_recursos", label_visibility="collapsed")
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
    hay_filtro_especifico = filtro_actual != "-- Seleccione un Producto --" and filtro_actual != "-- Todos los Productos --"

    datos_filtrados = []
    if not filtro_aplicado:
        st.info("📦 Seleccione un producto o 'Todos los Productos' y presione 'Filtrar' para consultar y administrar el catálogo.")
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
                st.info("ℹ️ Con 'Todos los Productos' solo puede visualizar el catálogo. Para editar o eliminar, filtre por un producto específico.")
            with col_t2:
                if st.button("➕ Registrar Producto", key="btn_registrar_prod_todos", use_container_width=True):
                    st.session_state.accion_productos = "registrar"
                    st.rerun()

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
                    ok, msg = _crear_producto(f_codigo, f_nombre, f_categoria, f_total, f_disp, f_estado)
                    if ok:
                        st.success(f"✅ {msg}")
                        st.rerun()
                    else:
                        st.error(f"❌ {msg}")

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
            e_total = c1.number_input("Cantidad total:", min_value=0, step=1, value=int(p_sel["cantidad_total"]))
            e_disp = c2.number_input("Cantidad disponible:", min_value=0, step=1, value=int(p_sel["cantidad_disponible"]))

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
                    ok, msg = _actualizar_producto(p_sel["id"], e_codigo, e_nombre, e_categoria, e_total, e_disp, e_estado)
                    if ok:
                        st.success(f"✅ {msg}")
                        st.rerun()
                    else:
                        st.error(f"❌ {msg}")

    if st.session_state.get("accion_productos") == "eliminar" and hay_filtro_especifico and datos_filtrados:
        st.markdown("### 🗑️ Eliminación de Producto")
        p_sel = datos_filtrados[0]
        st.warning(f"⚠️ Vas a eliminar el producto **{p_sel['nombre']}** (`{p_sel['codigo']}`).")

        with st.form("form_eliminacion_producto_recursos"):
            confirmar = st.checkbox("Confirmo que deseo eliminar este producto")
            col_btn1, col_btn2 = st.columns(2)
            eliminar_click = col_btn1.form_submit_button("🗑️ Eliminar Definitivamente", use_container_width=True)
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