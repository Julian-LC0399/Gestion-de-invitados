from datetime import datetime, timedelta
import base64
import os
import re
import socket
import sys
import bcrypt
import streamlit as st
import streamlit.components.v1 as components
from db import get_connection

MAX_INTENTOS_FALLIDOS = 5
MINUTOS_BLOQUEO = 15
HISTORICO_CLAVES_LIMITE = 5


# ==========================================================================
# UTILIDADES DE RECURSOS
# ==========================================================================
def get_resource_path(relative_path: str) -> str:
    """Localiza recursos dentro del paquete o en desarrollo."""
    if hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, relative_path)
    return os.path.join(os.path.abspath("."), relative_path)


def get_logo_base64() -> tuple[str | None, str | None]:
    """
    Carga el logo principal. Prioridad:
      1. logo.png
      2. logo.jpg / logo.jpeg
      3. logo.ico
      4. favicon.ico
    Devuelve (base64, mime) o (None, None).
    """
    logo_paths = [
        get_resource_path("logo.png"),
        get_resource_path("logo.jpg"),
        get_resource_path("logo.jpeg"),
        get_resource_path("logo.ico"),
        get_resource_path("favicon.ico"),
        "logo.png",
        "logo.jpg",
        "logo.jpeg",
        "logo.ico",
        "favicon.ico",
    ]

    mime_map = {
        ".ico": "image/x-icon",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
    }

    for path in logo_paths:
        if os.path.exists(path):
            try:
                with open(path, "rb") as f:
                    img_data = f.read()
                ext = os.path.splitext(path)[1].lower()
                mime = mime_map.get(ext, "image/png")
                return base64.b64encode(img_data).decode(), mime
            except Exception:
                continue

    return None, None


# ==========================================================================
# BLOQUEO DE AUTOCOMPLETADO
# ==========================================================================
def bloquear_autocompletado() -> None:
    """Fuerza autocomplete=off en los inputs y neutraliza el autofill del navegador."""
    st.markdown(
        """
        <style>
        input:-webkit-autofill,
        input:-webkit-autofill:hover,
        input:-webkit-autofill:focus,
        input:-webkit-autofill:active {
            -webkit-box-shadow: 0 0 0 30px #ffffff inset !important;
            box-shadow: 0 0 0 30px #ffffff inset !important;
            -webkit-text-fill-color: #000000 !important;
            transition: background-color 5000s ease-in-out 0s;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    components.html(
        """
        <script>
        (function() {
            try {
                const doc = window.parent.document;

                const aplicar = () => {
                    doc.querySelectorAll('input').forEach(el => {
                        el.setAttribute('autocomplete', 'off');
                        el.setAttribute('autocorrect', 'off');
                        el.setAttribute('autocapitalize', 'off');
                        el.setAttribute('spellcheck', 'false');
                    });
                };

                aplicar();

                const obs = new MutationObserver(aplicar);
                obs.observe(doc.body, { childList: true, subtree: true });
            } catch (e) {
                console.warn('No se pudo aplicar bloqueo de autocompletado:', e);
            }
        })();
        </script>
        """,
        height=0,
        width=0,
    )


# ==========================================================================
# BITÁCORA / SEGURIDAD
# ==========================================================================
def obtener_ip_local() -> str:
    try:
        return socket.gethostbyname(socket.gethostname())
    except Exception:
        return "127.0.0.1"


def registrar_evento_acceso(
    usuario_id: int | None,
    usuario_intento: str,
    evento: str,
    resultado: str,
    detalle: str,
    conn=None,
) -> None:
    """Registra eventos de autenticación y sesión en bitacora_acceso."""
    ip_origen = obtener_ip_local()
    cerrar_conn = False
    if conn is None:
        conn = get_connection()
        cerrar_conn = True

    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO bitacora_acceso
                    (usuario_id, correo_intento, evento, resultado, ip_origen, detalle)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (usuario_id, usuario_intento, evento, resultado, ip_origen, detalle),
            )
        if cerrar_conn:
            conn.commit()
    finally:
        if cerrar_conn:
            conn.close()


# ==========================================================================
# HASH Y POLÍTICA DE CLAVES
# ==========================================================================
def hashear_password(password_plano: str) -> str:
    return bcrypt.hashpw(password_plano.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verificar_password(password_plano: str, password_hash: str) -> bool:
    """Solo acepta hashes bcrypt válidos; no hay fallback a texto plano."""
    if not password_hash:
        return False
    if not password_hash.startswith(("$2a$", "$2b$", "$2y$")):
        return False
    try:
        return bcrypt.checkpw(
            password_plano.encode("utf-8"),
            password_hash.encode("utf-8"),
        )
    except Exception:
        return False


def validar_politica_clave(clave_nueva: str) -> tuple[bool, str]:
    if len(clave_nueva) < 4:
        return False, "La contraseña debe tener al menos 4 caracteres."
    if not re.search(r"[A-Za-z0-9]", clave_nueva):
        return False, "La contraseña debe contener caracteres alfanuméricos."
    return True, "Contraseña válida."


def obtener_permisos_por_rol(rol: str) -> list[str]:
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT p.codigo
                FROM rol_permisos rp
                INNER JOIN permisos p ON p.id = rp.permiso_id
                WHERE rp.rol = %s
                """,
                (rol,),
            )
            filas = cur.fetchall()
            return [fila["codigo"] for fila in filas]
    finally:
        conn.close()


# ==========================================================================
# INTENTOS FALLIDOS / LOGIN
# ==========================================================================
def _registrar_intento_fallido(usuario: dict, usuario_login: str) -> str:
    nuevos_intentos = int(usuario.get("intentos_fallidos") or 0) + 1
    bloqueo_hasta = None
    evento = "LOGIN_FALLIDO"
    resultado = "CLAVE_ERRONEA"
    mensaje = f"Contraseña incorrecta (intento {nuevos_intentos} de {MAX_INTENTOS_FALLIDOS})."
    detalle = f"Contraseña incorrecta (intento {nuevos_intentos}/{MAX_INTENTOS_FALLIDOS})"

    if nuevos_intentos >= MAX_INTENTOS_FALLIDOS:
        bloqueo_hasta = datetime.now() + timedelta(minutes=MINUTOS_BLOQUEO)
        evento = "BLOQUEADO"
        resultado = "BLOQUEADO"
        mensaje = (
            f"Cuenta bloqueada temporalmente por {MINUTOS_BLOQUEO} minutos "
            f"tras {nuevos_intentos} intentos fallidos."
        )
        detalle = (
            f"Bloqueo temporal de {MINUTOS_BLOQUEO} min tras {nuevos_intentos} intentos fallidos"
        )

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE usuarios
                SET intentos_fallidos = %s,
                    bloqueado_hasta = %s
                WHERE id = %s
                """,
                (nuevos_intentos, bloqueo_hasta, usuario["id"]),
            )
        conn.commit()
    finally:
        conn.close()

    registrar_evento_acceso(
        usuario_id=usuario["id"],
        usuario_intento=usuario_login,
        evento=evento,
        resultado=resultado,
        detalle=detalle,
    )
    return mensaje


def procesar_login(usuario_login: str, password: str) -> dict:
    """Valida credenciales por nombre de usuario, bloqueos y estado de cuenta."""
    usuario_limpio = usuario_login.strip().lower()
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    id, cedula, nombre, usuario, correo, password_hash,
                    debe_cambiar_clave, fecha_expiracion_clave,
                    intentos_fallidos, bloqueado_hasta, bloqueado_permanente,
                    rol, cargo, activo
                FROM usuarios
                WHERE LOWER(usuario) = %s
                LIMIT 1
                """,
                (usuario_limpio,),
            )
            usuario = cur.fetchone()
    finally:
        conn.close()

    if not usuario:
        registrar_evento_acceso(
            usuario_id=None,
            usuario_intento=usuario_limpio,
            evento="LOGIN_FALLIDO",
            resultado="USUARIO_INEXISTENTE",
            detalle="Usuario no registrado",
        )
        return {"exito": False, "mensaje": "Usuario o contraseña incorrectos."}

    if usuario.get("bloqueado_permanente"):
        registrar_evento_acceso(
            usuario_id=usuario["id"],
            usuario_intento=usuario_limpio,
            evento="BLOQUEADO",
            resultado="BLOQUEADO",
            detalle="Cuenta con bloqueo permanente",
        )
        return {
            "exito": False,
            "mensaje": "Cuenta bloqueada permanentemente. Contacte al área de seguridad.",
        }

    bloqueado_hasta = usuario.get("bloqueado_hasta")
    if bloqueado_hasta and bloqueado_hasta > datetime.now():
        registrar_evento_acceso(
            usuario_id=usuario["id"],
            usuario_intento=usuario_limpio,
            evento="BLOQUEADO",
            resultado="BLOQUEADO",
            detalle=f"Cuenta bloqueada temporalmente hasta {bloqueado_hasta}",
        )
        return {
            "exito": False,
            "mensaje": (
                f"Cuenta bloqueada temporalmente hasta "
                f"{bloqueado_hasta.strftime('%Y-%m-%d %H:%M:%S')}."
            ),
        }

    if not usuario.get("activo"):
        registrar_evento_acceso(
            usuario_id=usuario["id"],
            usuario_intento=usuario_limpio,
            evento="LOGIN_FALLIDO",
            resultado="INACTIVO",
            detalle="Cuenta inactiva",
        )
        return {"exito": False, "mensaje": "El usuario se encuentra inactivo."}

    if not verificar_password(password, usuario["password_hash"]):
        msg_fallo = _registrar_intento_fallido(usuario, usuario_limpio)
        return {"exito": False, "mensaje": msg_fallo}

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE usuarios
                SET intentos_fallidos = 0,
                    bloqueado_hasta = NULL
                WHERE id = %s
                """,
                (usuario["id"],),
            )
        conn.commit()
    finally:
        conn.close()

    debe_cambiar = bool(usuario.get("debe_cambiar_clave"))
    fecha_exp = usuario.get("fecha_expiracion_clave")
    if fecha_exp and fecha_exp < datetime.now():
        debe_cambiar = True

    permisos = obtener_permisos_por_rol(usuario["rol"])
    registrar_evento_acceso(
        usuario_id=usuario["id"],
        usuario_intento=usuario_limpio,
        evento="LOGIN",
        resultado="EXITOSO",
        detalle=f"Inicio de sesión exitoso ({usuario['rol']})",
    )

    usuario.pop("password_hash", None)
    usuario["permisos"] = permisos
    usuario["debe_cambiar_clave"] = debe_cambiar
    return {
        "exito": True,
        "usuario": usuario,
        "debe_cambiar_clave": debe_cambiar,
    }


def autenticar_usuario(usuario_login: str, password: str) -> dict | None:
    res = procesar_login(usuario_login, password)
    if res.get("exito"):
        return res["usuario"]
    return None


def cambiar_clave_usuario(
    usuario_id: int,
    clave_actual: str,
    clave_nueva: str,
    cambiado_por: int | None = None,
) -> dict:
    """Verifica clave actual, valida política, evita reutilizar claves recientes."""
    es_valida, msg_politica = validar_politica_clave(clave_nueva)
    if not es_valida:
        return {"exito": False, "mensaje": msg_politica}

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, usuario, password_hash
                FROM usuarios
                WHERE id = %s
                LIMIT 1
                """,
                (usuario_id,),
            )
            user = cur.fetchone()
            if not user:
                return {"exito": False, "mensaje": "El usuario no existe."}

            if not verificar_password(clave_actual, user["password_hash"]):
                return {"exito": False, "mensaje": "La contraseña actual es incorrecta."}

            cur.execute(
                """
                SELECT clave_hash
                FROM historico_claves
                WHERE usuario_id = %s
                ORDER BY fecha_cambio DESC, id DESC
                LIMIT %s
                """,
                (usuario_id, HISTORICO_CLAVES_LIMITE),
            )
            anteriores = cur.fetchall()
            for item in anteriores:
                if verificar_password(clave_nueva, item["clave_hash"]):
                    return {
                        "exito": False,
                        "mensaje": "No puedes reutilizar una contraseña reciente.",
                    }

            nuevo_hash = hashear_password(clave_nueva)
            actor_id = cambiado_por if cambiado_por is not None else usuario_id

            cur.execute(
                """
                UPDATE usuarios
                SET password_hash = %s,
                    debe_cambiar_clave = 0,
                    fecha_ultimo_cambio_clave = NOW(),
                    fecha_expiracion_clave = DATE_ADD(NOW(), INTERVAL 90 DAY),
                    intentos_fallidos = 0,
                    bloqueado_hasta = NULL
                WHERE id = %s
                """,
                (nuevo_hash, usuario_id),
            )

            cur.execute(
                """
                INSERT INTO historico_claves (usuario_id, clave_hash, cambiado_por)
                VALUES (%s, %s, %s)
                """,
                (usuario_id, nuevo_hash, actor_id),
            )

            cur.execute(
                """
                INSERT INTO historico_usuarios
                    (usuario_id, usuario_afectado, accion_realizada,
                     valor_anterior, valor_nuevo, comentario)
                VALUES (%s, %s, 'CAMBIO_CLAVE',
                        'HASH_ANTERIOR', 'HASH_ACTUALIZADO', 'Cambio de contraseña')
                """,
                (actor_id, user["usuario"]),
            )

        conn.commit()
        return {"exito": True, "mensaje": "Contraseña actualizada correctamente."}
    except Exception as exc:
        conn.rollback()
        return {"exito": False, "mensaje": f"Error al actualizar contraseña: {exc}"}
    finally:
        conn.close()


def cerrar_sesion_usuario(usuario: dict | None) -> None:
    if usuario:
        registrar_evento_acceso(
            usuario_id=usuario["id"],
            usuario_intento=usuario.get("usuario") or usuario.get("correo", ""),
            evento="LOGOUT",
            resultado="EXITOSO",
            detalle=f"Cierre de sesión ({usuario['rol']})",
        )


# ==========================================================================
# UI DEL LOGIN
# ==========================================================================
def _encabezado_login(logo_b64: str | None, logo_mime: str | None) -> None:
    """
    Dibuja: imagen del logo (si existe) + título 'Sistema de Gestión de Fiestas'.
    No dibuja el formulario.
    """
    # Imagen del logo (si existe)
    if logo_b64:
        st.markdown(
            f"""
            <div style='display: flex; justify-content: center; align-items: center;
                        padding: 6px 0 10px 0;'>
                <img src="data:{logo_mime};base64,{logo_b64}"
                     style='width: 110px; height: 110px; object-fit: contain;'
                     alt="Logo">
            </div>
            """,
            unsafe_allow_html=True,
        )

    # Título debajo de la imagen
    st.markdown(
        """
        <div style='text-align: center; padding: 0 0 10px 0;'>
            <h1 style='color: #003366; font-size: 30px; font-weight: 900;
                       margin: 0; letter-spacing: 1px; line-height: 1.2;'>
                Sistema de Gestión de Fiestas
            </h1>
            <div style='width: 60%; height: 3px;
                        background: linear-gradient(90deg, #003366, #3498db);
                        margin: 10px auto 0 auto; border-radius: 2px;'>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _formulario_recuperacion(canvas_login, logo_b64: str | None, logo_mime: str | None) -> None:
    bloquear_autocompletado()

    with canvas_login.container():
        _, col2, _ = st.columns([1, 2, 1])

        with col2:
            st.markdown('<div class="login-container">', unsafe_allow_html=True)
            _encabezado_login(logo_b64, logo_mime)

            st.markdown(
                "<p style='color: #003366; font-weight: bold; font-size: 16px;'>"
                "Restablecer Contraseña</p>",
                unsafe_allow_html=True,
            )

            with st.form("recuperacion_form", clear_on_submit=False):
                usuario = st.text_input("Usuario", key="rec_usuario")
                clave_actual = st.text_input(
                    "Contraseña actual", type="password", key="rec_clave_actual"
                )
                ver_nueva = st.checkbox(
                    "Mostrar nueva contraseña", key="rec_ver_nueva", value=False
                )
                clave_nueva = st.text_input(
                    "Nueva contraseña",
                    type="text" if ver_nueva else "password",
                    key="rec_clave_nueva",
                )

                col_btn1, col_btn2 = st.columns(2)
                with col_btn1:
                    submit_cambio = st.form_submit_button("ACTUALIZAR", use_container_width=True)
                with col_btn2:
                    submit_volver = st.form_submit_button("VOLVER", use_container_width=True)

                if submit_volver:
                    st.session_state["modo_recuperacion"] = False
                    canvas_login.empty()
                    st.rerun()

                if submit_cambio:
                    if not usuario or not clave_actual or not clave_nueva:
                        st.warning("Debe completar todos los campos.")
                    else:
                        es_valida, msg_politica = validar_politica_clave(clave_nueva)
                        if not es_valida:
                            st.error(msg_politica)
                        else:
                            conn = get_connection()
                            try:
                                with conn.cursor() as cur:
                                    cur.execute(
                                        "SELECT id FROM usuarios WHERE LOWER(usuario) = %s LIMIT 1",
                                        (usuario.strip().lower(),),
                                    )
                                    user = cur.fetchone()
                            finally:
                                conn.close()

                            if not user:
                                st.error("El usuario no existe.")
                            else:
                                resultado = cambiar_clave_usuario(
                                    usuario_id=user["id"],
                                    clave_actual=clave_actual,
                                    clave_nueva=clave_nueva,
                                )
                                if not resultado.get("exito"):
                                    st.error(
                                        resultado.get("mensaje", "No se pudo actualizar la contraseña.")
                                    )
                                else:
                                    st.success("Contraseña actualizada correctamente. Inicie sesión.")
                                    st.session_state["modo_recuperacion"] = False
                                    for _k in ["usuario", "vista_activa", "_vista_anterior"]:
                                        st.session_state.pop(_k, None)
                                    canvas_login.empty()
                                    st.rerun()

            st.markdown("</div>", unsafe_allow_html=True)


def mostrar_login() -> None:
    logo_b64, logo_mime = get_logo_base64()
    bloquear_autocompletado()

    canvas_login = st.empty()

    if st.session_state.get("modo_recuperacion", False):
        _formulario_recuperacion(canvas_login, logo_b64, logo_mime)
        return

    with canvas_login.container():
        _, col2, _ = st.columns([1, 2, 1])

        with col2:
            st.markdown('<div class="login-container">', unsafe_allow_html=True)

            # 1) Logo + título "Sistema de Gestión de Fiestas"
            _encabezado_login(logo_b64, logo_mime)

            # 2) Formulario de login DEBAJO del título
            with st.form("login_form", clear_on_submit=False):
                st.markdown(
                    "<p style='color: #003366; font-weight: bold; font-size: 16px;'>"
                    "Acceso al Sistema</p>",
                    unsafe_allow_html=True,
                )
                usuario = st.text_input("Usuario", key="input_user_login")

                # Control único de "ver contraseña" (checkbox) -> evita duplicados/superposición
                ver_clave = st.checkbox(
                    "Mostrar contraseña", key="input_ver_clave_login", value=False
                )
                clave = st.text_input(
                    "Contraseña",
                    type="text" if ver_clave else "password",
                    key="input_pass_login",
                )

                if st.form_submit_button("INGRESAR", use_container_width=True):
                    if not usuario or not clave:
                        st.warning("Debe ingresar usuario y contraseña.")
                    else:
                        resultado = procesar_login(usuario, clave)
                        if resultado.get("exito"):
                            st.session_state.usuario = resultado["usuario"]
                            st.session_state.vista_activa = "inicio"
                            canvas_login.empty()
                            st.rerun()
                        else:
                            st.error(
                                resultado.get("mensaje", "Credenciales incorrectas.")
                            )

            col_link1, col_link2, col_link3 = st.columns([1, 2, 1])
            with col_link2:
                if st.button(
                    "¿Olvidaste tu contraseña?",
                    use_container_width=True,
                    key="btn_ir_recuperacion",
                ):
                    st.session_state["modo_recuperacion"] = True
                    canvas_login.empty()
                    st.rerun()

            st.markdown("</div>", unsafe_allow_html=True)