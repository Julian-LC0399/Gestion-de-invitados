import pandas as pd
import streamlit as st
from db import get_connection


def listar_accesos(
    evento: str = "TODOS",
    rol: str = "TODOS",
    busqueda: str = "",
    fecha_desde=None,
    fecha_hasta=None,
) -> list[dict]:
    sql = """
        SELECT
            b.id,
            b.evento,
            COALESCE(u.cedula, 'N/A') AS cedula,
            COALESCE(u.nombre, 'Desconocido') AS usuario,
            COALESCE(u.rol, 'N/A') AS rol,
            COALESCE(u.correo, b.correo_intento, 'N/A') AS correo,
            b.ip_origen,
            b.detalle,
            b.registrado_en
        FROM bitacora_acceso b
        LEFT JOIN usuarios u ON u.id = b.usuario_id
        WHERE 1=1
    """
    params = []

    if evento != "TODOS":
        sql += " AND b.evento = %s"
        params.append(evento)

    if rol != "TODOS":
        sql += " AND u.rol = %s"
        params.append(rol)

    if busqueda.strip():
        termino = f"%{busqueda.strip()}%"
        sql += """
            AND (
                COALESCE(u.nombre, '') LIKE %s
                OR COALESCE(u.cedula, '') LIKE %s
                OR COALESCE(u.correo, b.correo_intento, '') LIKE %s
                OR COALESCE(b.detalle, '') LIKE %s
            )
        """
        params.extend([termino, termino, termino, termino])

    if fecha_desde is not None:
        sql += " AND DATE(b.registrado_en) >= %s"
        params.append(fecha_desde)

    if fecha_hasta is not None:
        sql += " AND DATE(b.registrado_en) <= %s"
        params.append(fecha_hasta)

    sql += " ORDER BY b.registrado_en DESC LIMIT 300"

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, tuple(params))
            return cur.fetchall()
    finally:
        conn.close()


def mostrar_seguridad() -> None:
    st.markdown(
        """
        <div class="section-header">
            <div>
                <h2 class="section-title">Control y Auditoría de Acceso</h2>
                <div class="section-subtitle">Consulta quién ha entrado, salido o intentado acceder al sistema</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    col1, col2, col3 = st.columns([1.2, 1.2, 2])
    with col1:
        filtro_evento = st.selectbox("Evento", ["TODOS", "LOGIN", "LOGOUT", "LOGIN_FALLIDO"], key="seg_evento")
    with col2:
        filtro_rol = st.selectbox("Rol", ["TODOS", "ADMIN", "SEGURIDAD", "EMPLEADO"], key="seg_rol")
    with col3:
        filtro_busqueda = st.text_input(
            "Buscar por nombre, cédula, correo o detalle",
            placeholder="Ej. Alejandra, 24618935, admin@empresa.com",
            key="seg_busqueda",
        )

    col_f1, col_f2, col_btn = st.columns([1.3, 1.3, 1])
    with col_f1:
        fecha_desde = st.date_input("Desde", value=None, key="seg_desde")
    with col_f2:
        fecha_hasta = st.date_input("Hasta", value=None, key="seg_hasta")
    with col_btn:
        st.write("")
        st.write("")
        if st.button("Limpiar filtros", key="seg_limpiar", use_container_width=True):
            for k in ["seg_evento", "seg_rol", "seg_busqueda", "seg_desde", "seg_hasta"]:
                if k in st.session_state:
                    del st.session_state[k]
            st.rerun()

    registros = listar_accesos(
        evento=filtro_evento,
        rol=filtro_rol,
        busqueda=filtro_busqueda,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
    )

    if registros:
        df = pd.DataFrame(registros)
        st.caption(f"Mostrando {len(df)} registro(s) de acceso.")
        st.dataframe(df, use_container_width=True, hide_index=True)
    else:
        st.info("No se encontraron registros de acceso con los filtros seleccionados.")