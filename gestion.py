import re
import bcrypt
import streamlit as st
import pymysql
from db import get_connection, registrar_auditoria_usuario
from auth import validar_politica_clave


# ==========================================================================
# UTILIDADES Y VALIDACIONES
# ==========================================================================
def _hash_password(password_plano: str) -> str:
    return bcrypt.hashpw(password_plano.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def _cedula_valida(cedula: str) -> bool:
    return bool(re.fullmatch(r"[0-9]{6,9}", cedula.strip()))


def _cb_limpiar_p1() -> None:
    st.session_state.pop("filtro_usuario_recursos", None)
    st.session_state.filtro_usuario_recursos = "-- Seleccione un Usuario --"
    st.session_state.filtro_aplicado_p1 = False
    st.session_state.accion_usuarios = None
    st.session_state.filtro_usuario_pendiente = None


def _cb_limpiar_p2() -> None:
    st.session_state.pop("filtro_auditoria_usr", None)
    st.session_state.filtro_auditoria_usr = "-- Seleccione un Usuario --"
    st.session_state.filtro_aplicado_p2 = False


def _mensaje_error_integridad(exc: Exception) -> str:
    """Convierte errores de UNIQUE/FK en mensajes amigables."""
    texto = str(exc)
    if "Duplicate entry" in texto:
        if "cedula" in texto:
            return "❌ Ya existe un usuario con esa cédula."
        if "usuario" in texto:
            return "❌ Ya existe un usuario con ese login."
        if "correo" in texto:
            return "❌ Ya existe un usuario con ese correo."
        return "❌ Ya existe un registro con esos datos (cédula, usuario o correo duplicado)."
    if "foreign key constraint" in texto.lower():
        return (
            "❌ No se puede completar la operación porque el usuario tiene registros "
            "relacionados (asignaciones, históricos, etc.). Puedes suspenderlo en lugar de eliminarlo."
        )
    return f"❌ {texto}"


# ==========================================================================
# OPERACIONES DE BASE DE DATOS (ESQUEMA RECURSOS)
# ==========================================================================
def _crear_nuevo_usuario(
    cedula: str,
    nombre: str,
    usuario_login: str,
    correo: str,
    password_plano: str,
    rol: str,
    cargo: str,
    ejecutor_id: int | None,
) -> None:
    conn = get_connection()
    try:
        nuevo_hash = _hash_password(password_plano)
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO usuarios
                    (cedula, nombre, usuario, correo, password_hash,
                     debe_cambiar_clave, rol, cargo, activo,
                     fecha_ultimo_cambio_clave, fecha_expiracion_clave)
                VALUES (%s, %s, %s, %s, %s, 1, %s, %s, 1,
                        NOW(), DATE_ADD(NOW(), INTERVAL 90 DAY))
                """,
                (
                    cedula.strip(),
                    nombre.strip(),
                    usuario_login.strip().lower(),
                    correo.strip().lower(),
                    nuevo_hash,
                    rol,
                    cargo.strip() or None,
                ),
            )
            nuevo_id = cur.lastrowid
            # Registrar en histórico de claves (política de no reutilización)
            cur.execute(
                """
                INSERT INTO historico_claves (usuario_id, clave_hash, cambiado_por)
                VALUES (%s, %s, %s)
                """,
                (nuevo_id, nuevo_hash, ejecutor_id),
            )
        conn.commit()
        registrar_auditoria_usuario(
            usuario_id=ejecutor_id,
            usuario_afectado=usuario_login.strip().lower(),
            accion="REGISTRO",
            valor_anterior="N/A",
            valor_nuevo=f"ROL:{rol}",
            comentario="Alta de usuario en módulo Gestión de Usuarios",
        )
        st.success("✅ Usuario registrado exitosamente.")
        cargo_lbl = cargo.strip() or "Sin cargo"
        st.session_state.filtro_usuario_pendiente = (
            f"{nombre.strip()} [{usuario_login.strip().lower()}] - {cargo_lbl}"
        )
        st.session_state.filtro_aplicado_p1 = True
        st.session_state.accion_usuarios = None
        st.rerun()
    except pymysql.err.IntegrityError as exc:
        conn.rollback()
        st.error(_mensaje_error_integridad(exc))
    except Exception as exc:
        conn.rollback()
        st.error(f"❌ No se pudo registrar el usuario: {exc}")
    finally:
        conn.close()


def _ejecutar_edicion_usuario(
    usr_sel: dict,
    nueva_cedula: str,
    nuevo_nombre: str,
    nuevo_correo: str,
    nuevo_rol: str,
    nuevo_cargo: str,
    nueva_clave: str,
    ejecutor_id: int | None,
    justificacion: str,
) -> None:
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            if nueva_clave.strip():
                # Validar política antes de hashear
                ok_pol, msg_pol = validar_politica_clave(nueva_clave)
                if not ok_pol:
                    conn.rollback()
                    st.error(f"❌ {msg_pol}")
                    return

                nuevo_hash = _hash_password(nueva_clave)
                cur.execute(
                    """
                    UPDATE usuarios
                    SET cedula = %s,
                        nombre = %s,
                        correo = %s,
                        rol = %s,
                        cargo = %s,
                        password_hash = %s,
                        debe_cambiar_clave = 1,
                        fecha_ultimo_cambio_clave = NOW(),
                        fecha_expiracion_clave = DATE_ADD(NOW(), INTERVAL 90 DAY),
                        intentos_fallidos = 0,
                        bloqueado_hasta = NULL
                    WHERE id = %s
                    """,
                    (
                        nueva_cedula.strip(),
                        nuevo_nombre.strip(),
                        nuevo_correo.strip().lower(),
                        nuevo_rol,
                        nuevo_cargo.strip() or None,
                        nuevo_hash,
                        usr_sel["id"],
                    ),
                )
                # Registrar en histórico de claves
                cur.execute(
                    """
                    INSERT INTO historico_claves (usuario_id, clave_hash, cambiado_por)
                    VALUES (%s, %s, %s)
                    """,
                    (usr_sel["id"], nuevo_hash, ejecutor_id),
                )
            else:
                cur.execute(
                    """
                    UPDATE usuarios
                    SET cedula = %s,
                        nombre = %s,
                        correo = %s,
                        rol = %s,
                        cargo = %s
                    WHERE id = %s
                    """,
                    (
                        nueva_cedula.strip(),
                        nuevo_nombre.strip(),
                        nuevo_correo.strip().lower(),
                        nuevo_rol,
                        nuevo_cargo.strip() or None,
                        usr_sel["id"],
                    ),
                )
        conn.commit()
        registrar_auditoria_usuario(
            usuario_id=ejecutor_id,
            usuario_afectado=usr_sel["usuario"],
            accion="MOD_DATOS",
            valor_anterior=f"{usr_sel['nombre']} | {usr_sel['rol']} | {usr_sel.get('cargo') or 'Sin cargo'}",
            valor_nuevo=f"{nuevo_nombre.strip()} | {nuevo_rol} | {nuevo_cargo.strip() or 'Sin cargo'}",
            comentario=justificacion.strip(),
        )
        st.success("✅ Datos del usuario actualizados correctamente.")
        cargo_lbl = nuevo_cargo.strip() or "Sin cargo"
        st.session_state.filtro_usuario_pendiente = (
            f"{nuevo_nombre.strip()} [{usr_sel['usuario']}] - {cargo_lbl}"
        )
        st.session_state.filtro_aplicado_p1 = True
        st.session_state.accion_usuarios = None
        st.rerun()
    except pymysql.err.IntegrityError as exc:
        conn.rollback()
        st.error(_mensaje_error_integridad(exc))
    except Exception as exc:
        conn.rollback()
        st.error(f"❌ Error al actualizar el usuario: {exc}")
    finally:
        conn.close()


def _ejecutar_cambio_estatus(
    usr_sel: dict,
    accion_estatus: str,
    ejecutor_id: int | None,
    ejecutor_login: str,
    justificacion: str,
) -> None:
    if str(usr_sel["usuario"]).lower() == str(ejecutor_login).lower():
        st.error("🚫 No puedes suspender o modificar el estatus de tu propio usuario.")
        return

    # accion_estatus puede ser: Activar, Suspender, Desbloquear
    if accion_estatus == "Activar":
        nuevo_activo = 1
        reset_bloqueo = False
    elif accion_estatus == "Suspender":
        nuevo_activo = 0
        reset_bloqueo = False
    elif accion_estatus == "Desbloquear":
        nuevo_activo = 1
        reset_bloqueo = True
    else:
        st.error("❌ Acción de estatus no válida.")
        return

    val_ant = "ACTIVO" if int(usr_sel["activo"]) == 1 else "SUSPENDIDO"
    if usr_sel.get("bloqueado_permanente"):
        val_ant = "BLOQUEADO PERMANENTE"
    val_nue = "ACTIVO" if nuevo_activo == 1 else "SUSPENDIDO"

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            if reset_bloqueo:
                cur.execute(
                    """
                    UPDATE usuarios
                    SET activo = 1,
                        bloqueado_permanente = 0,
                        bloqueado_hasta = NULL,
                        intentos_fallidos = 0
                    WHERE id = %s
                    """,
                    (usr_sel["id"],),
                )
            else:
                cur.execute(
                    "UPDATE usuarios SET activo = %s WHERE id = %s",
                    (nuevo_activo, usr_sel["id"]),
                )
        conn.commit()
        registrar_auditoria_usuario(
            usuario_id=ejecutor_id,
            usuario_afectado=usr_sel["usuario"],
            accion="MOD_ESTADO",
            valor_anterior=val_ant,
            valor_nuevo=val_nue,
            comentario=justificacion.strip(),
        )
        st.success(f"✅ Estatus de {usr_sel['usuario']} actualizado a {val_nue}.")
        cargo_lbl = usr_sel.get("cargo") or "Sin cargo"
        st.session_state.filtro_usuario_pendiente = (
            f"{usr_sel['nombre']} [{usr_sel['usuario']}] - {cargo_lbl}"
        )
        st.session_state.filtro_aplicado_p1 = True
        st.session_state.accion_usuarios = None
        st.rerun()
    except Exception as exc:
        conn.rollback()
        st.error(f"❌ Error al cambiar el estatus: {exc}")
    finally:
        conn.close()


def _ejecutar_eliminacion_usuario(
    usr_sel: dict,
    ejecutor_id: int | None,
    ejecutor_login: str,
    justificacion: str,
) -> None:
    if str(usr_sel["usuario"]).lower() == str(ejecutor_login).lower():
        st.error("🚫 No puedes eliminar tu propio usuario mientras tienes sesión activa.")
        return

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM usuarios WHERE id = %s", (usr_sel["id"],))
        conn.commit()
        registrar_auditoria_usuario(
            usuario_id=ejecutor_id,
            usuario_afectado=usr_sel["usuario"],
            accion="ELIMINACION",
            valor_anterior=f"{usr_sel['cedula']} - {usr_sel['nombre']}",
            valor_nuevo="ELIMINADO",
            comentario=justificacion.strip(),
        )
        st.success(f"✅ Usuario {usr_sel['usuario']} eliminado correctamente.")
        _cb_limpiar_p1()
        st.rerun()
    except pymysql.err.IntegrityError as exc:
        conn.rollback()
        st.error(_mensaje_error_integridad(exc))
    except Exception as exc:
        conn.rollback()
        st.error(f"❌ No se pudo eliminar el usuario: {exc}")
    finally:
        conn.close()


# ==========================================================================
# VISTA PRINCIPAL DE GESTIÓN DE USUARIOS
# ==========================================================================
def mostrar_gestion_usuarios(usuario_actual: dict | None = None) -> None:
    usr_ctx = usuario_actual or st.session_state.get("usuario") or {}
    user_id = usr_ctx.get("id")
    user_login = usr_ctx.get("usuario", "Sistema")
    cargo_actual = usr_ctx.get("cargo") or "Administrador"
    permisos = usr_ctx.get("permisos", [])

    # Validación por permisos (más robusto que por rol)
    if "USUARIOS_GESTIONAR" not in permisos:
        st.error("🚫 Acceso denegado. No tienes permiso para administrar usuarios.")
        return

    # Inicialización de estado
    if "filtro_usuario_recursos" not in st.session_state:
        st.session_state.filtro_usuario_recursos = "-- Seleccione un Usuario --"
    if "filtro_aplicado_p1" not in st.session_state:
        st.session_state.filtro_aplicado_p1 = False
    if "accion_usuarios" not in st.session_state:
        st.session_state.accion_usuarios = None
    if "filtro_usuario_pendiente" not in st.session_state:
        st.session_state.filtro_usuario_pendiente = None

    if "filtro_auditoria_usr" not in st.session_state:
        st.session_state.filtro_auditoria_usr = "-- Seleccione un Usuario --"
    if "filtro_aplicado_p2" not in st.session_state:
        st.session_state.filtro_aplicado_p2 = False

    if st.query_params.get("_limpiar_p1") == "1":
        _cb_limpiar_p1()
        del st.query_params["_limpiar_p1"]
        st.rerun()

    if st.query_params.get("_limpiar_p2") == "1":
        _cb_limpiar_p2()
        del st.query_params["_limpiar_p2"]
        st.rerun()

    st.markdown(
        """
        <style>
            .info-usuario-gestion {
                color: #334155;
                font-size: 18px;
                font-weight: 500;
                margin-bottom: 14px;
                margin-top: 2px;
            }
            .info-usuario-gestion span {
                color: #064e3b;
                font-weight: 700;
            }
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

    st.markdown(
        '<h2 style="color:#064e3b; margin-bottom: 0.25rem;">👥 Gestión de Usuarios</h2>',
        unsafe_allow_html=True,
    )
    st.markdown(
        f'<div class="info-usuario-gestion">👤 <span>Operador:</span> {cargo_actual} ({user_login})</div>',
        unsafe_allow_html=True,
    )

    st.markdown('<div class="modulo-recursos">', unsafe_allow_html=True)

    tab1, tab2 = st.tabs(["👤 Gestión de Usuarios", "📋 Histórico de Usuarios"])

    # ======================================================================
    # PESTAÑA 1: GESTIÓN DE USUARIOS
    # ======================================================================
    with tab1:
        conn = None
        cursor = None
        try:
            conn = get_connection()
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, cedula, nombre, usuario, correo, rol, cargo, activo,
                       bloqueado_permanente, intentos_fallidos, bloqueado_hasta
                FROM usuarios
                ORDER BY nombre ASC
                """
            )
            lista_raw = cursor.fetchall()

            mapeo_opciones = {
                f"{u['nombre']} [{u['usuario']}] - {u.get('cargo') or 'Sin cargo'}": u["id"]
                for u in lista_raw
            }
            opciones_selectbox = ["-- Seleccione un Usuario --", "-- Todos los Usuarios --"] + list(
                mapeo_opciones.keys()
            )

            pendiente = st.session_state.get("filtro_usuario_pendiente")
            if pendiente and pendiente in opciones_selectbox:
                st.session_state.filtro_usuario_recursos = pendiente
                st.session_state.filtro_usuario_pendiente = None

            if st.session_state.filtro_usuario_recursos not in opciones_selectbox:
                st.session_state.filtro_usuario_recursos = "-- Seleccione un Usuario --"

            col_f1, col_f2, col_f3 = st.columns([3, 1, 1])
            with col_f1:
                st.selectbox(
                    "Filtrar Usuarios:",
                    options=opciones_selectbox,
                    key="filtro_usuario_recursos",
                    label_visibility="collapsed",
                )
            with col_f2:
                if st.button("🔍 Filtrar", key="btn_filtrar_usr_p1", use_container_width=True):
                    st.session_state.filtro_aplicado_p1 = True
                    st.session_state.accion_usuarios = None
                    st.rerun()
            with col_f3:
                if st.button("🧹 Limpiar", key="btn_limpiar_usr_p1", use_container_width=True):
                    st.query_params["_limpiar_p1"] = "1"
                    st.rerun()

            filtro_actual = st.session_state.filtro_usuario_recursos
            filtro_aplicado = st.session_state.filtro_aplicado_p1
            mostrar_todos = filtro_actual == "-- Todos los Usuarios --"
            hay_filtro_especifico = (
                filtro_actual != "-- Seleccione un Usuario --"
                and filtro_actual != "-- Todos los Usuarios --"
            )

            datos_filtrados = []

            if not filtro_aplicado:
                st.info(
                    "👤 Seleccione un usuario o 'Todos los Usuarios' y presione 'Filtrar' "
                    "para visualizar y gestionar los registros."
                )
            elif filtro_actual == "-- Seleccione un Usuario --":
                st.warning("⚠️ Por favor, seleccione una opción válida y presione 'Filtrar'.")
            elif mostrar_todos:
                cursor.execute(
                    """
                    SELECT id, cedula, nombre, usuario, correo, rol, cargo, activo,
                           bloqueado_permanente, intentos_fallidos, bloqueado_hasta
                    FROM usuarios
                    ORDER BY id ASC
                    """
                )
                datos_filtrados = cursor.fetchall()
                if datos_filtrados:
                    st.success(f"✅ Mostrando {len(datos_filtrados)} usuarios registrados")
            elif hay_filtro_especifico and filtro_actual in mapeo_opciones:
                id_sel = mapeo_opciones[filtro_actual]
                cursor.execute(
                    """
                    SELECT id, cedula, nombre, usuario, correo, rol, cargo, activo,
                           bloqueado_permanente, intentos_fallidos, bloqueado_hasta
                    FROM usuarios
                    WHERE id = %s
                    """,
                    (id_sel,),
                )
                datos_filtrados = cursor.fetchall()
                if datos_filtrados:
                    st.success("✅ Mostrando usuario seleccionado")

            # TABLA HTML ESTILO SIMPOL (VERDE BOSQUE)
            if datos_filtrados:
                html_lineas = [
                    """
                    <style>
                        .tabla-recursos-usr { width: 100%; border-collapse: collapse; font-family: Arial, sans-serif; }
                        .tabla-recursos-usr th {
                            background-color: #064e3b !important;
                            color: #FFFFFF !important;
                            font-weight: bold !important;
                            text-align: center !important;
                            padding: 12px 10px;
                            border: 1px solid #dee2e6 !important;
                            font-size: 13px;
                            text-transform: uppercase;
                        }
                        .tabla-recursos-usr td {
                            color: #0f172a !important;
                            border: 1px solid #dee2e6 !important;
                            padding: 10px;
                            text-align: left;
                            font-size: 13px;
                        }
                        .tabla-recursos-usr tr:nth-child(even) { background-color: #f8faf9; }
                    </style>
                    """,
                    '<table class="tabla-recursos-usr"><thead><tr>'
                    '<th style="width: 11%;">CÉDULA</th>'
                    '<th style="width: 22%;">NOMBRE</th>'
                    '<th style="width: 14%;">USUARIO</th>'
                    '<th style="width: 20%;">CARGO</th>'
                    '<th style="width: 11%;">ROL</th>'
                    '<th style="width: 11%;">ESTATUS</th>'
                    '<th style="width: 11%;">BLOQUEO</th>'
                    "</tr></thead><tbody>",
                ]

                for u in datos_filtrados:
                    estado_html = (
                        '<span style="color: #047857; font-weight: bold;">ACTIVO</span>'
                        if int(u["activo"]) == 1
                        else '<span style="color: #b91c1c; font-weight: bold;">SUSPENDIDO</span>'
                    )
                    if int(u.get("bloqueado_permanente") or 0) == 1:
                        bloqueo_html = '<span style="color: #b91c1c; font-weight: bold;">PERMANENTE</span>'
                    elif u.get("bloqueado_hasta"):
                        bloqueo_html = (
                            f'<span style="color: #b45309; font-weight: bold;">'
                            f'TEMPORAL ({str(u["bloqueado_hasta"])[:16]})</span>'
                        )
                    else:
                        bloqueo_html = '<span style="color: #047857;">—</span>'

                    html_lineas.append("<tr>")
                    html_lineas.append(f'<td style="text-align: center;">{u["cedula"]}</td>')
                    html_lineas.append(f'<td><b>{u["nombre"]}</b></td>')
                    html_lineas.append(f'<td><code>{u["usuario"]}</code></td>')
                    html_lineas.append(f'<td>{u.get("cargo") or "Sin cargo"}</td>')
                    html_lineas.append(f'<td style="text-align: center;">{str(u["rol"]).upper()}</td>')
                    html_lineas.append(f'<td style="text-align: center;">{estado_html}</td>')
                    html_lineas.append(f'<td style="text-align: center;">{bloqueo_html}</td>')
                    html_lineas.append("</tr>")

                html_lineas.append("</tbody></table>")
                st.components.v1.html(
                    "".join(html_lineas),
                    height=max(140, len(datos_filtrados) * 44 + 62),
                    scrolling=True,
                )
                st.markdown("---")

            # BOTONES DE ACCIÓN
            if not filtro_aplicado:
                if st.button("➕ Registrar Usuario", key="btn_registrar_usr", use_container_width=True):
                    st.session_state.accion_usuarios = "registrar"
                    st.rerun()
            else:
                if hay_filtro_especifico and datos_filtrados:
                    col_b1, col_b2, col_b3 = st.columns(3)
                    if col_b1.button("📝 Editar Usuario", key="btn_editar_usr", use_container_width=True):
                        st.session_state.accion_usuarios = "editar"
                        st.rerun()
                    if col_b2.button("⚙️ Alterar Estatus", key="btn_estatus_usr", use_container_width=True):
                        st.session_state.accion_usuarios = "estatus"
                        st.rerun()
                    if col_b3.button("🗑️ Eliminar Usuario", key="btn_eliminar_usr", use_container_width=True):
                        st.session_state.accion_usuarios = "eliminar"
                        st.rerun()
                elif mostrar_todos:
                    col_t1, col_t2 = st.columns([2, 1])
                    with col_t1:
                        st.info(
                            "ℹ️ Con 'Todos los Usuarios' solo puede visualizar los datos. "
                            "Para editar, suspender o eliminar, filtre por un usuario específico."
                        )
                    with col_t2:
                        if st.button("➕ Registrar Usuario", key="btn_registrar_todos", use_container_width=True):
                            st.session_state.accion_usuarios = "registrar"
                            st.rerun()

            # FORMULARIO: REGISTRAR
            if st.session_state.get("accion_usuarios") == "registrar":
                st.markdown("### 📥 Nuevo Usuario")
                with st.form("form_alta_usuario_recursos"):
                    c1, c2 = st.columns(2)
                    f_cedula = c1.text_input("Cédula (6 a 9 dígitos):", max_chars=9)
                    f_nombre = c2.text_input("Nombre completo:")
                    f_user = c1.text_input("Usuario (login):")
                    f_correo = c2.text_input("Correo electrónico:")
                    f_pass = c1.text_input("Contraseña inicial:", type="password", value="1234")
                    f_cargo = c2.text_input("Cargo:")
                    f_rol = c1.selectbox("Rol:", ["EMPLEADO", "SEGURIDAD", "ADMIN"])

                    col_btn1, col_btn2 = st.columns(2)
                    guardar_click = col_btn1.form_submit_button("💾 Guardar Usuario", use_container_width=True)
                    cancelar_click = col_btn2.form_submit_button("❌ Cancelar", use_container_width=True)

                    if cancelar_click:
                        st.session_state.accion_usuarios = None
                        st.rerun()

                    if guardar_click:
                        if not _cedula_valida(f_cedula):
                            st.error("❌ La cédula debe tener entre 6 y 9 dígitos numéricos.")
                        elif not f_nombre.strip() or not f_user.strip() or not f_correo.strip() or not f_pass.strip():
                            st.error("❌ Cédula, nombre, usuario, correo y contraseña son obligatorios.")
                        else:
                            ok_pol, msg_pol = validar_politica_clave(f_pass)
                            if not ok_pol:
                                st.error(f"❌ {msg_pol}")
                            else:
                                _crear_nuevo_usuario(
                                    f_cedula, f_nombre, f_user, f_correo, f_pass, f_rol, f_cargo, user_id
                                )

            # FORMULARIO: EDITAR
            if st.session_state.get("accion_usuarios") == "editar" and hay_filtro_especifico and datos_filtrados:
                st.markdown("### 📝 Edición de Usuario")
                usr_sel = datos_filtrados[0]

                with st.form("form_edicion_usuario_recursos"):
                    c1, c2 = st.columns(2)
                    c1.text_input("Usuario (no modificable):", value=usr_sel["usuario"], disabled=True)
                    e_cedula = c2.text_input("Cédula:", value=usr_sel["cedula"], max_chars=9)
                    e_nombre = c1.text_input("Nombre completo:", value=usr_sel["nombre"])
                    e_correo = c2.text_input("Correo electrónico:", value=usr_sel["correo"])
                    roles = ["EMPLEADO", "SEGURIDAD", "ADMIN"]
                    idx_rol = roles.index(usr_sel["rol"]) if usr_sel["rol"] in roles else 0
                    e_rol = c1.selectbox("Rol:", roles, index=idx_rol)
                    e_cargo = c2.text_input("Cargo:", value=usr_sel.get("cargo") or "")
                    e_clave = c1.text_input(
                        "Nueva contraseña (opcional, forzará cambio en próximo login):",
                        type="password",
                    )
                    justificacion = c2.text_input("Justificación del cambio:")

                    col_btn1, col_btn2 = st.columns(2)
                    aplicar_click = col_btn1.form_submit_button("💾 Aplicar Cambios", use_container_width=True)
                    cancelar_click = col_btn2.form_submit_button("❌ Cancelar", use_container_width=True)

                    if cancelar_click:
                        st.session_state.accion_usuarios = None
                        st.rerun()

                    if aplicar_click:
                        if not _cedula_valida(e_cedula):
                            st.error("❌ La cédula debe tener entre 6 y 9 dígitos numéricos.")
                        elif not e_nombre.strip() or not e_correo.strip() or not justificacion.strip():
                            st.error("❌ Nombre, correo y justificación son obligatorios.")
                        elif e_clave.strip():
                            ok_pol, msg_pol = validar_politica_clave(e_clave)
                            if not ok_pol:
                                st.error(f"❌ {msg_pol}")
                            else:
                                _ejecutar_edicion_usuario(
                                    usr_sel, e_cedula, e_nombre, e_correo, e_rol,
                                    e_cargo, e_clave, user_id, justificacion,
                                )
                        else:
                            _ejecutar_edicion_usuario(
                                usr_sel, e_cedula, e_nombre, e_correo, e_rol,
                                e_cargo, "", user_id, justificacion,
                            )

            # FORMULARIO: ALTERAR ESTATUS
            if st.session_state.get("accion_usuarios") == "estatus" and hay_filtro_especifico and datos_filtrados:
                st.markdown("### ⚙️ Alteración de Estatus")
                usr_sel = datos_filtrados[0]
                estado_actual = "ACTIVO" if int(usr_sel["activo"]) == 1 else "SUSPENDIDO"
                if int(usr_sel.get("bloqueado_permanente") or 0) == 1:
                    estado_actual = "BLOQUEADO PERMANENTE"
                st.info(f"ℹ️ Estatus actual: **{estado_actual}**")

                opciones_estado = ["Activar", "Suspender"]
                # Si está bloqueado permanentemente, ofrecer desbloqueo
                if int(usr_sel.get("bloqueado_permanente") or 0) == 1:
                    opciones_estado.append("Desbloquear")

                with st.form("form_estatus_usuario_recursos"):
                    nuevo_estado = st.selectbox("Nuevo Estatus:", opciones_estado)
                    justificacion = st.text_input("Justificación:")

                    col_btn1, col_btn2 = st.columns(2)
                    confirmar_click = col_btn1.form_submit_button("💾 Confirmar Cambio", use_container_width=True)
                    cancelar_click = col_btn2.form_submit_button("❌ Cancelar", use_container_width=True)

                    if cancelar_click:
                        st.session_state.accion_usuarios = None
                        st.rerun()

                    if confirmar_click:
                        if not justificacion.strip():
                            st.error("❌ La justificación es obligatoria.")
                        else:
                            _ejecutar_cambio_estatus(
                                usr_sel, nuevo_estado, user_id, user_login, justificacion
                            )

            # FORMULARIO: ELIMINAR
            if st.session_state.get("accion_usuarios") == "eliminar" and hay_filtro_especifico and datos_filtrados:
                st.markdown("### 🗑️ Eliminación de Usuario")
                usr_sel = datos_filtrados[0]
                st.warning(
                    f"⚠️ Vas a eliminar permanentemente al usuario "
                    f"**{usr_sel['nombre']}** (`{usr_sel['usuario']}`)."
                )

                with st.form("form_eliminar_usuario_recursos"):
                    justificacion = st.text_input("Motivo de eliminación:")
                    confirmar_del = st.checkbox("Confirmo que deseo eliminar este usuario")

                    col_btn1, col_btn2 = st.columns(2)
                    eliminar_click = col_btn1.form_submit_button("🗑️ Eliminar Definitivamente", use_container_width=True)
                    cancelar_click = col_btn2.form_submit_button("❌ Cancelar", use_container_width=True)

                    if cancelar_click:
                        st.session_state.accion_usuarios = None
                        st.rerun()

                    if eliminar_click:
                        if not confirmar_del:
                            st.error("❌ Debes confirmar la casilla antes de eliminar.")
                        elif not justificacion.strip():
                            st.error("❌ El motivo de eliminación es obligatorio.")
                        else:
                            _ejecutar_eliminacion_usuario(usr_sel, user_id, user_login, justificacion)

        except Exception as exc:
            st.error(f"❌ Error: {exc}")
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    # ======================================================================
    # PESTAÑA 2: HISTÓRICO DE USUARIOS
    # ======================================================================
    with tab2:
        conn_p2 = None
        cursor_p2 = None
        try:
            conn_p2 = get_connection()
            cursor_p2 = conn_p2.cursor()
            cursor_p2.execute("SELECT id, usuario FROM usuarios ORDER BY usuario ASC")
            raw_usuarios_p2 = cursor_p2.fetchall()

            opciones_auditoria = ["-- Seleccione un Usuario --", "-- Todos los Usuarios --"] + [
                row["usuario"] for row in raw_usuarios_p2
            ]

            if st.session_state.filtro_auditoria_usr not in opciones_auditoria:
                st.session_state.filtro_auditoria_usr = "-- Seleccione un Usuario --"

            col_aud1, col_aud2, col_aud3 = st.columns([3, 1, 1])
            with col_aud1:
                st.selectbox(
                    "Filtrar por Usuario:",
                    options=opciones_auditoria,
                    key="filtro_auditoria_usr",
                    label_visibility="collapsed",
                )
            with col_aud2:
                if st.button("🔍 Filtrar", key="btn_filtrar_usr_p2", use_container_width=True):
                    st.session_state.filtro_aplicado_p2 = True
                    st.rerun()
            with col_aud3:
                if st.button("🧹 Limpiar", key="btn_limpiar_usr_p2", use_container_width=True):
                    st.query_params["_limpiar_p2"] = "1"
                    st.rerun()

            filtro_aud = st.session_state.filtro_auditoria_usr
            filtro_aplicado_p2 = st.session_state.filtro_aplicado_p2

            if not filtro_aplicado_p2:
                st.info(
                    "👤 Seleccione un usuario o 'Todos los Usuarios' y presione 'Filtrar' "
                    "para evaluar sus operaciones históricas."
                )
            elif filtro_aud == "-- Seleccione un Usuario --":
                st.warning("⚠️ Por favor, seleccione una opción válida.")
            else:
                if filtro_aud == "-- Todos los Usuarios --":
                    cursor_p2.execute(
                        """
                        SELECT id, fecha_evento, usuario_afectado, accion_realizada,
                               valor_anterior, valor_nuevo, comentario
                        FROM historico_usuarios
                        ORDER BY fecha_evento DESC
                        LIMIT 200
                        """
                    )
                else:
                    cursor_p2.execute(
                        """
                        SELECT id, fecha_evento, usuario_afectado, accion_realizada,
                               valor_anterior, valor_nuevo, comentario
                        FROM historico_usuarios
                        WHERE usuario_afectado = %s
                        ORDER BY fecha_evento DESC
                        """,
                        (filtro_aud,),
                    )

                datos_aud = cursor_p2.fetchall()

                if datos_aud:
                    html = [
                        """
                        <style>
                            .tabla-recursos-usr { width: 100%; border-collapse: collapse; font-family: Arial, sans-serif; }
                            .tabla-recursos-usr th {
                                background-color: #064e3b !important;
                                color: #FFFFFF !important;
                                font-weight: bold !important;
                                text-align: center !important;
                                padding: 12px 10px;
                                border: 1px solid #dee2e6 !important;
                                font-size: 13px;
                                text-transform: uppercase;
                            }
                            .tabla-recursos-usr td {
                                color: #0f172a !important;
                                border: 1px solid #dee2e6 !important;
                                padding: 10px;
                                text-align: left;
                                font-size: 13px;
                            }
                            .tabla-recursos-usr tr:nth-child(even) { background-color: #f8faf9; }
                        </style>
                        """,
                        '<table class="tabla-recursos-usr"><thead><tr>'
                        "<th>FECHA</th><th>USUARIO</th><th>ACCIÓN</th>"
                        "<th>ANTERIOR</th><th>NUEVO</th><th>JUSTIFICACIÓN</th>"
                        "</tr></thead><tbody>",
                    ]

                    for row in datos_aud:
                        val_ant = str(row["valor_anterior"]) if row["valor_anterior"] else "N/A"
                        val_nue = str(row["valor_nuevo"]) if row["valor_nuevo"] else "N/A"
                        comm = str(row["comentario"]) if row["comentario"] else "Sin observaciones"

                        accion = str(row["accion_realizada"]).strip().upper()
                        if accion == "REGISTRO":
                            texto = "registro de usuario"
                        elif accion == "MOD_DATOS":
                            texto = "edición de usuario"
                        elif accion == "MOD_ESTADO":
                            texto = (
                                "suspensión de usuario"
                                if "SUSPENDIDO" in val_nue.upper()
                                else "activación de usuario"
                            )
                        elif accion == "ELIMINACION":
                            texto = "eliminación de usuario"
                        elif accion == "CAMBIO_CLAVE":
                            texto = "cambio de contraseña"
                        else:
                            texto = accion.lower()

                        html.append("<tr>")
                        html.append(f'<td style="font-size:12px;">{row["fecha_evento"]}</td>')
                        html.append(f'<td><code>{row["usuario_afectado"]}</code></td>')
                        html.append(f'<td style="font-weight:bold;color:#064e3b;">{texto}</td>')
                        html.append(f"<td>{val_ant}</td>")
                        html.append(f"<td><b>{val_nue}</b></td>")
                        html.append(f'<td style="font-size:12px;font-style:italic;">{comm}</td>')
                        html.append("</tr>")

                    html.append("</tbody></table>")
                    st.components.v1.html(
                        "".join(html),
                        height=max(180, len(datos_aud) * 45 + 65),
                        scrolling=True,
                    )
                else:
                    st.warning("📭 No se encontraron transacciones en el histórico de usuarios.")

        except Exception as exc:
            st.error(f"❌ Error: {exc}")
        finally:
            if cursor_p2:
                cursor_p2.close()
            if conn_p2:
                conn_p2.close()

    st.markdown("</div>", unsafe_allow_html=True)