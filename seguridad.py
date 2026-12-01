from datetime import datetime, timedelta
import streamlit as st
from db import get_connection


def _formatear_fecha(valor) -> str:
    if not valor:
        return "-"
    if isinstance(valor, datetime):
        return valor.strftime("%d/%m/%Y %H:%M:%S")
    return str(valor)


def mostrar_seguridad(usuario_actual: dict | None = None) -> None:
    usr_ctx = usuario_actual or st.session_state.get("usuario") or {}
    rol_actual = str(usr_ctx.get("rol") or st.session_state.get("rol") or "").strip().upper()
    permisos = set(usr_ctx.get("permisos") or [])

    if "BITACORA_VER" not in permisos and "SEGURIDAD" not in rol_actual and "ADMIN" not in rol_actual:
        st.error("🚫 Acceso denegado. Se requieren permisos de Seguridad o Administrador.")
        return

    st.markdown(
        """
        <style>
            .info-analista-auditoria {
                color: #334155;
                font-size: 19px;
                font-weight: 500;
                margin-bottom: 14px;
                margin-top: 4px;
                padding: 4px 0;
            }
            .info-analista-auditoria span {
                color: #064e3b;
                font-weight: 700;
            }
            .modulo-seguridad div.stButton > button {
                background: #064e3b !important;
                color: #ffffff !important;
                border: 1px solid #064e3b !important;
                border-radius: 0px !important;
                font-weight: 700 !important;
                text-transform: uppercase !important;
                height: 40px !important;
                letter-spacing: 0.03em;
                transition: 0.25s ease;
            }
            .modulo-seguridad div.stButton > button p {
                color: #ffffff !important;
                font-weight: 700 !important;
            }
            .modulo-seguridad div.stButton > button:hover {
                background: #022c22 !important;
                border: 1px solid #f59e0b !important;
                color: #fcd34d !important;
            }
            .modulo-seguridad div.stButton > button:hover p {
                color: #fcd34d !important;
            }
        </style>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        "<h2 style='color: #064e3b; font-family: sans-serif; margin-bottom: 0.25rem;'>🕵️ Control de Accesos y Auditoría</h2>",
        unsafe_allow_html=True,
    )

    cargo_actual = usr_ctx.get("cargo") or st.session_state.get("cargo") or "Oficial de Seguridad"
    usuario_sesion = usr_ctx.get("usuario") or st.session_state.get("user_actual") or "Sistema"

    st.markdown(
        f"""
        <div class="info-analista-auditoria">
            👤 <span>Analista:</span> {cargo_actual} ({usuario_sesion})
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown("---")
    st.markdown('<div class="modulo-seguridad">', unsafe_allow_html=True)

    tab_accesos, tab_cambios = st.tabs(
        ["📊 Bitácora de Accesos", "📋 Histórico de Usuarios"]
    )

    estilo_tabla_unificado = """
    <style>
        .tabla-recursos-aud { width: 100%; border-collapse: collapse; font-family: Arial, sans-serif; }
        .tabla-recursos-aud th {
            background-color: #064e3b !important;
            color: #FFFFFF !important;
            font-weight: bold !important;
            text-align: center !important;
            padding: 12px 10px;
            border: 1px solid #dee2e6 !important;
            font-size: 13px;
            text-transform: uppercase;
        }
        .tabla-recursos-aud td {
            color: #0f172a !important;
            border: 1px solid #dee2e6 !important;
            padding: 10px;
            text-align: left;
            font-size: 13px;
        }
        .tabla-recursos-aud tr:nth-child(even) { background-color: #f8faf9; }
        .badge-evento {
            background-color: #fef3c7;
            color: #92400e;
            border: 1px solid #fde68a;
            padding: 2px 10px;
            border-radius: 12px;
            font-weight: bold;
            font-size: 11px;
            display: inline-block;
        }
        .usuario-nombre { font-weight: 700; color: #064e3b; }
    </style>
    """

    # ======================================================================
    # PESTAÑA 1: BITÁCORA DE ACCESOS (bitacora_acceso)
    # ======================================================================
    with tab_accesos:
        if st.query_params.get("_limpiar_bitacora") == "1":
            st.session_state["filtro_usuario_bitacora"] = "-- Seleccione un Usuario --"
            st.session_state["fecha_desde_bitacora"] = (datetime.now() - timedelta(days=7)).date()
            st.session_state["fecha_hasta_bitacora"] = datetime.now().date()
            st.session_state["mostrar_resultados_bit"] = False
            del st.query_params["_limpiar_bitacora"]
            st.rerun()

        if "filtro_usuario_bitacora" not in st.session_state:
            st.session_state["filtro_usuario_bitacora"] = "-- Seleccione un Usuario --"
        if "fecha_desde_bitacora" not in st.session_state:
            st.session_state["fecha_desde_bitacora"] = (datetime.now() - timedelta(days=7)).date()
        if "fecha_hasta_bitacora" not in st.session_state:
            st.session_state["fecha_hasta_bitacora"] = datetime.now().date()
        if "mostrar_resultados_bit" not in st.session_state:
            st.session_state["mostrar_resultados_bit"] = False

        try:
            conn = get_connection()
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT DISTINCT COALESCE(u.usuario, b.correo_intento, 'Desconocido') AS etiqueta_usuario
                    FROM bitacora_acceso b
                    LEFT JOIN usuarios u ON u.id = b.usuario_id
                    ORDER BY etiqueta_usuario ASC
                    """
                )
                filas_usr = cur.fetchall()
            conn.close()

            lista_usuarios_bit = ["-- Seleccione un Usuario --", "-- Todos los Usuarios --"] + [
                r["etiqueta_usuario"] for r in filas_usr if r.get("etiqueta_usuario")
            ]

            col_f1, col_f2, col_f3 = st.columns([3, 1, 1])
            with col_f1:
                st.selectbox(
                    "Filtrar por Usuario (Accesos)",
                    options=lista_usuarios_bit,
                    key="filtro_usuario_bitacora",
                    label_visibility="collapsed",
                )
            with col_f2:
                if st.button("🔍 Filtrar", use_container_width=True, key="btn_filtrar_bitacora"):
                    st.session_state["mostrar_resultados_bit"] = True
                    st.rerun()
            with col_f3:
                if st.button("🧹 Limpiar", use_container_width=True, key="btn_limpiar_bitacora"):
                    st.query_params["_limpiar_bitacora"] = "1"
                    st.rerun()

            st.markdown("---")

            usr_sel = st.session_state["filtro_usuario_bitacora"]
            hay_usr = usr_sel != "-- Seleccione un Usuario --"
            mostrar_todos = usr_sel == "-- Todos los Usuarios --"

            if hay_usr or mostrar_todos:
                col_d1, col_d2 = st.columns([2, 2])
                with col_d1:
                    st.date_input("📅 Desde", key="fecha_desde_bitacora")
                with col_d2:
                    st.date_input("📅 Hasta", key="fecha_hasta_bitacora")
                st.markdown("---")

            if not st.session_state["mostrar_resultados_bit"]:
                if hay_usr or mostrar_todos:
                    st.info("🔍 Seleccione el rango de fechas y presione **Filtrar** para visualizar la bitácora de accesos.")
                else:
                    st.info("👤 Por favor, seleccione un usuario o 'Todos los Usuarios' para habilitar los filtros de fecha.")
            else:
                f_desde = st.session_state["fecha_desde_bitacora"]
                f_hasta = st.session_state["fecha_hasta_bitacora"]

                condiciones = [
                    "DATE(b.registrado_en) >= %s",
                    "DATE(b.registrado_en) <= %s",
                ]
                params = [f_desde.strftime("%Y-%m-%d"), f_hasta.strftime("%Y-%m-%d")]

                if not mostrar_todos:
                    condiciones.append("(u.usuario = %s OR b.correo_intento = %s)")
                    params.extend([usr_sel, usr_sel])

                where_sql = " WHERE " + " AND ".join(condiciones)

                conn = get_connection()
                with conn.cursor() as cur:
                    cur.execute(
                        f"""
                        SELECT
                            b.id,
                            COALESCE(u.usuario, b.correo_intento, '-') AS usuario_ref,
                            COALESCE(u.rol, '-') AS rol,
                            b.evento,
                            b.resultado,
                            b.ip_origen,
                            b.detalle,
                            b.registrado_en
                        FROM bitacora_acceso b
                        LEFT JOIN usuarios u ON u.id = b.usuario_id
                        {where_sql}
                        ORDER BY b.registrado_en DESC, b.id DESC
                        LIMIT 100
                        """,
                        params,
                    )
                    logs = cur.fetchall()

                    cur.execute(
                        f"""
                        SELECT COUNT(*) AS total
                        FROM bitacora_acceso b
                        LEFT JOIN usuarios u ON u.id = b.usuario_id
                        {where_sql}
                        """,
                        params,
                    )
                    total_reg = cur.fetchone()["total"]
                conn.close()

                titulo_usr = "Todos los Usuarios" if mostrar_todos else usr_sel
                st.markdown(
                    f"""
                    <div style="background-color: #f1f5f9; padding: 12px 18px; border-radius: 6px; margin-bottom: 18px; border: 1px solid #e2e8f0;">
                        <span style="color: #475569; font-size: 13px; font-weight: 600;">📊 REGISTROS ENCONTRADOS:</span>
                        <span style="color: #064e3b; font-size: 18px; font-weight: 700; margin-left: 8px;">{total_reg}</span>
                        <span style="color: #64748b; font-size: 12px; margin-left: 15px;">👤 {titulo_usr}</span>
                        <span style="color: #64748b; font-size: 12px; margin-left: 15px;">📅 {f_desde.strftime('%d/%m/%Y')} - {f_hasta.strftime('%d/%m/%Y')}</span>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

                if not logs:
                    st.info("📭 No se encontraron registros de acceso para este criterio.")
                else:
                    html_lineas = [
                        estilo_tabla_unificado,
                        """
                        <table class="tabla-recursos-aud">
                            <thead>
                                <tr>
                                    <th style="width: 20%;">USUARIO / CORREO</th>
                                    <th style="width: 14%;">EVENTO</th>
                                    <th style="width: 15%;">RESULTADO</th>
                                    <th style="width: 14%;">IP ORIGEN</th>
                                    <th style="width: 19%;">FECHA / HORA</th>
                                    <th style="width: 18%;">DETALLE</th>
                                </tr>
                            </thead>
                            <tbody>
                        """,
                    ]

                    for log in logs:
                        u_name = log.get("usuario_ref") or "-"
                        ev_name = log.get("evento") or "-"
                        res_name = str(log.get("resultado") or "-").upper()
                        ip_val = log.get("ip_origen") or "-"
                        f_time = _formatear_fecha(log.get("registrado_en"))
                        det_val = log.get("detalle") or "-"

                        res_color = "#047857" if res_name == "EXITOSO" else "#b91c1c"

                        html_lineas.append(
                            f"""
                            <tr>
                                <td><span class="usuario-nombre">{u_name}</span></td>
                                <td style="text-align: center;"><span class="badge-evento">{ev_name}</span></td>
                                <td style="text-align: center; font-weight: bold; color: {res_color};">{res_name}</td>
                                <td style="text-align: center;"><code>{ip_val}</code></td>
                                <td style="text-align: center; font-size: 12px;">{f_time}</td>
                                <td style="font-size: 12px; color: #334155;">{det_val}</td>
                            </tr>
                            """
                        )

                    html_lineas.append("</tbody></table>")
                    st.components.v1.html(
                        "".join(html_lineas),
                        height=max(180, len(logs) * 44 + 65),
                        scrolling=True,
                    )

        except Exception as exc:
            st.error(f"❌ Error al cargar la bitácora de accesos: {exc}")

    # ======================================================================
    # PESTAÑA 2: HISTÓRICO DE USUARIOS (historico_usuarios)
    # ======================================================================
    with tab_cambios:
        st.markdown(
            "<p style='color: #475569; font-size: 14px;'>Trazabilidad de altas, ediciones, cambios de estatus y eliminaciones sobre cuentas de usuario.</p>",
            unsafe_allow_html=True,
        )

        if st.query_params.get("_limpiar_hist_usr") == "1":
            st.session_state["filtro_usuario_hist_seg"] = "-- Seleccione un Usuario --"
            st.session_state["fecha_desde_hist_seg"] = (datetime.now() - timedelta(days=30)).date()
            st.session_state["fecha_hasta_hist_seg"] = datetime.now().date()
            st.session_state["mostrar_resultados_hist"] = False
            del st.query_params["_limpiar_hist_usr"]
            st.rerun()

        if "filtro_usuario_hist_seg" not in st.session_state:
            st.session_state["filtro_usuario_hist_seg"] = "-- Seleccione un Usuario --"
        if "fecha_desde_hist_seg" not in st.session_state:
            st.session_state["fecha_desde_hist_seg"] = (datetime.now() - timedelta(days=30)).date()
        if "fecha_hasta_hist_seg" not in st.session_state:
            st.session_state["fecha_hasta_hist_seg"] = datetime.now().date()
        if "mostrar_resultados_hist" not in st.session_state:
            st.session_state["mostrar_resultados_hist"] = False

        try:
            conn = get_connection()
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT DISTINCT usuario_afectado FROM historico_usuarios ORDER BY usuario_afectado ASC"
                )
                filas_afectados = cur.fetchall()
            conn.close()

            lista_afectados = ["-- Seleccione un Usuario --", "-- Todos los Usuarios --"] + [
                r["usuario_afectado"] for r in filas_afectados if r.get("usuario_afectado")
            ]

            col_h1, col_h2, col_h3 = st.columns([3, 1, 1])
            with col_h1:
                st.selectbox(
                    "Filtrar por Usuario Afectado",
                    options=lista_afectados,
                    key="filtro_usuario_hist_seg",
                    label_visibility="collapsed",
                )
            with col_h2:
                if st.button("🔍 Filtrar", use_container_width=True, key="btn_filtrar_hist_seg"):
                    st.session_state["mostrar_resultados_hist"] = True
                    st.rerun()
            with col_h3:
                if st.button("🧹 Limpiar", use_container_width=True, key="btn_limpiar_hist_seg"):
                    st.query_params["_limpiar_hist_usr"] = "1"
                    st.rerun()

            st.markdown("---")

            usr_hist = st.session_state["filtro_usuario_hist_seg"]
            hay_hist = usr_hist != "-- Seleccione un Usuario --"
            mostrar_todos_hist = usr_hist == "-- Todos los Usuarios --"

            if hay_hist or mostrar_todos_hist:
                col_hd1, col_hd2 = st.columns([2, 2])
                with col_hd1:
                    st.date_input("📅 Desde", key="fecha_desde_hist_seg")
                with col_hd2:
                    st.date_input("📅 Hasta", key="fecha_hasta_hist_seg")
                st.markdown("---")

            if not st.session_state["mostrar_resultados_hist"]:
                if hay_hist or mostrar_todos_hist:
                    st.info("🔍 Seleccione el rango de fechas y presione **Filtrar** para visualizar el histórico.")
                else:
                    st.info("👤 Seleccione un usuario o 'Todos los Usuarios' para habilitar los filtros de fecha.")
            else:
                fh_desde = st.session_state["fecha_desde_hist_seg"]
                fh_hasta = st.session_state["fecha_hasta_hist_seg"]

                condiciones_h = [
                    "DATE(h.fecha_evento) >= %s",
                    "DATE(h.fecha_evento) <= %s",
                ]
                params_h = [fh_desde.strftime("%Y-%m-%d"), fh_hasta.strftime("%Y-%m-%d")]

                if not mostrar_todos_hist:
                    condiciones_h.append("h.usuario_afectado = %s")
                    params_h.append(usr_hist)

                where_h = " WHERE " + " AND ".join(condiciones_h)

                conn = get_connection()
                with conn.cursor() as cur:
                    cur.execute(
                        f"""
                        SELECT
                            h.id,
                            h.fecha_evento,
                            COALESCE(actor.usuario, 'Sistema') AS ejecutor,
                            h.usuario_afectado,
                            h.accion_realizada,
                            h.valor_anterior,
                            h.valor_nuevo,
                            h.comentario
                        FROM historico_usuarios h
                        LEFT JOIN usuarios actor ON actor.id = h.usuario_id
                        {where_h}
                        ORDER BY h.fecha_evento DESC, h.id DESC
                        LIMIT 150
                        """,
                        params_h,
                    )
                    eventos_hist = cur.fetchall()

                    cur.execute(
                        f"SELECT COUNT(*) AS total FROM historico_usuarios h {where_h}",
                        params_h,
                    )
                    total_h = cur.fetchone()["total"]
                conn.close()

                titulo_h = "Todos los Usuarios" if mostrar_todos_hist else usr_hist
                st.markdown(
                    f"""
                    <div style="background-color: #f1f5f9; padding: 12px 18px; border-radius: 6px; margin-bottom: 18px; border: 1px solid #e2e8f0;">
                        <span style="color: #475569; font-size: 13px; font-weight: 600;">📊 EVENTOS ENCONTRADOS:</span>
                        <span style="color: #064e3b; font-size: 18px; font-weight: 700; margin-left: 8px;">{total_h}</span>
                        <span style="color: #64748b; font-size: 12px; margin-left: 15px;">👤 {titulo_h}</span>
                        <span style="color: #64748b; font-size: 12px; margin-left: 15px;">📅 {fh_desde.strftime('%d/%m/%Y')} - {fh_hasta.strftime('%d/%m/%Y')}</span>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

                if not eventos_hist:
                    st.info("📭 No hay registros históricos para este criterio.")
                else:
                    html_hist = [
                        estilo_tabla_unificado,
                        """
                        <table class="tabla-recursos-aud">
                            <thead>
                                <tr>
                                    <th style="width: 17%;">FECHA / HORA</th>
                                    <th style="width: 15%;">AFECTADO</th>
                                    <th style="width: 15%;">ACCIÓN</th>
                                    <th style="width: 15%;">ANTERIOR</th>
                                    <th style="width: 16%;">NUEVO</th>
                                    <th style="width: 22%;">COMENTARIO</th>
                                </tr>
                            </thead>
                            <tbody>
                        """,
                    ]

                    for ev in eventos_hist:
                        f_ev = _formatear_fecha(ev.get("fecha_evento"))
                        afectado = ev.get("usuario_afectado") or "-"
                        accion = ev.get("accion_realizada") or "-"
                        v_ant = ev.get("valor_anterior") or "N/A"
                        v_nue = ev.get("valor_nuevo") or "N/A"
                        comm = ev.get("comentario") or "Sin observaciones"

                        html_hist.append(
                            f"""
                            <tr>
                                <td style="text-align: center; font-size: 12px;">{f_ev}</td>
                                <td><span class="usuario-nombre">{afectado}</span></td>
                                <td style="text-align: center;"><span class="badge-evento">{accion}</span></td>
                                <td>{v_ant}</td>
                                <td><b>{v_nue}</b></td>
                                <td style="font-size: 12px; font-style: italic; color: #334155;">{comm}</td>
                            </tr>
                            """
                        )

                    html_hist.append("</tbody></table>")
                    st.components.v1.html(
                        "".join(html_hist),
                        height=max(180, len(eventos_hist) * 44 + 65),
                        scrolling=True,
                    )

        except Exception as exc:
            st.error(f"❌ Error al consultar el histórico de usuarios: {exc}")

    st.markdown("</div>", unsafe_allow_html=True)