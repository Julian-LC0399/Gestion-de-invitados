import base64
import logging
import os
from pathlib import Path
import sys
import streamlit as st

# === 1. CONFIGURACIÓN DE LOGS ===
logging.basicConfig(
    filename="recursos_debug.log",
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    encoding="utf-8",
)

# === 2. PARCHE DE COMPATIBILIDAD ===
try:
    from streamlit.proto.Common_pb2 import ToolbarMode
    if "HIDDEN" not in ToolbarMode.keys():
        ToolbarMode.values()["HIDDEN"] = 0
except Exception:
    pass


# === 3. UTILIDADES DE RUTAS Y FAVICON ===
def get_resource_path(relative_path: str) -> str:
    if hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, relative_path)
    return os.path.join(os.path.abspath("."), relative_path)


def _get_page_icon_path() -> str | None:
    for name in ("logo.png", "logo.jpg", "logo.jpeg", "logo.ico", "favicon.ico"):
        p = get_resource_path(name)
        if os.path.exists(p):
            return p
    return None


def get_favicon_base64() -> tuple[str, str]:
    candidates = [
        ("logo.png", "image/png"),
        ("logo.jpg", "image/jpeg"),
        ("logo.jpeg", "image/jpeg"),
        ("logo.ico", "image/x-icon"),
        ("favicon.ico", "image/x-icon"),
    ]
    for name, mime in candidates:
        path = get_resource_path(name)
        if os.path.exists(path):
            try:
                with open(path, "rb") as f:
                    return base64.b64encode(f.read()).decode(), mime
            except Exception as exc:
                logging.error("Error cargando %s: %s", name, exc)

    svg_icon = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
        <rect width="100" height="100" rx="16" fill="#0D47A1"/>
        <text x="50" y="64" font-size="44" font-weight="bold" text-anchor="middle" fill="#ffffff">F</text>
        <text x="50" y="88" font-size="13" text-anchor="middle" fill="#bae6fd">FIESTAS</text>
    </svg>"""
    return base64.b64encode(svg_icon.encode("utf-8")).decode(), "image/svg+xml"


# === 4. CONFIGURACIÓN DE PÁGINA Y ESTILOS ===
_page_icon = _get_page_icon_path()

st.set_page_config(
    page_title="Sistema de Gestión de Fiestas",
    page_icon=_page_icon if _page_icon else "🎉",
    layout="wide",
    initial_sidebar_state="expanded",
)

favicon_b64, favicon_mime = get_favicon_base64()
st.markdown(
    f"""
    <link rel="icon" type="{favicon_mime}" href="data:{favicon_mime};base64,{favicon_b64}"/>
    <link rel="shortcut icon" type="{favicon_mime}" href="data:{favicon_mime};base64,{favicon_b64}"/>
    """,
    unsafe_allow_html=True,
)


def cargar_estilos(ruta_css: str = "stilles.css") -> None:
    css_path = Path(get_resource_path(ruta_css))
    if not css_path.exists():
        css_path = Path(ruta_css)
    if css_path.exists():
        try:
            st.markdown(
                f"<style>{css_path.read_text(encoding='utf-8')}</style>",
                unsafe_allow_html=True,
            )
        except Exception as exc:
            logging.error("Error cargando %s: %s", ruta_css, exc)


cargar_estilos("stilles.css")

st.markdown(
    """
    <style>
        [data-testid="stTextInputInstructions"],
        [data-testid="stNumberInputInstructions"],
        [data-testid="stTextAreaInstructions"],
        .stTextInput small,
        .stTextInput div[data-testid="InputInstructions"] {
            display: none !important;
            visibility: hidden !important;
            height: 0px !important;
            padding: 0px !important;
        }
    </style>
    """,
    unsafe_allow_html=True,
)

# === 5. IMPORTACIÓN DE MÓDULOS ===
import auth
from db import get_connection, reparar_claves_iniciales
from gestion import mostrar_gestion_usuarios
from inicio import mostrar_inicio
from menu import renderizar_menu
from productos import mostrar_gestion_productos
from asignaciones import mostrar_gestion_asignaciones
from seguridad import mostrar_seguridad


# === 5.1 INICIALIZACIÓN IDEMPOTENTE DE CLAVES ===
if not st.session_state.get("_claves_reparadas"):
    try:
        reparar_claves_iniciales("1234")
    except Exception as exc:
        logging.error("No se pudo reparar claves iniciales al arrancar: %s", exc)
    st.session_state["_claves_reparadas"] = True


# === 6. LIMPIEZA DE ESTADO ENTRE SECCIONES ===
def gestionar_limpieza_filtros(vista_destino: str) -> None:
    if vista_destino != "usuarios":
        for k in ["filtro_usuario", "accion_usuario", "usuario_editando"]:
            st.session_state.pop(k, None)

    if vista_destino != "productos":
        for k in ["filtro_producto", "filtro_categoria", "producto_editando"]:
            st.session_state.pop(k, None)

    if vista_destino != "asignaciones":
        for k in ["filtro_asig_usuario", "filtro_asig_estado", "asig_seleccionada"]:
            st.session_state.pop(k, None)

    if vista_destino != "bitacora":
        for k in ["filtro_bitacora_evento", "filtro_bitacora_usuario"]:
            st.session_state.pop(k, None)


def _cargar_usuario_por_id(usuario_id: int) -> dict | None:
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, cedula, nombre, usuario, correo,
                       debe_cambiar_clave, fecha_expiracion_clave,
                       rol, cargo, activo, bloqueado_permanente
                FROM usuarios
                WHERE id = %s AND activo = 1 AND bloqueado_permanente = 0
                LIMIT 1
                """,
                (usuario_id,),
            )
            usr = cur.fetchone()
            if not usr:
                return None
            usr["permisos"] = auth.obtener_permisos_por_rol(usr["rol"])
            return usr
    except Exception as exc:
        logging.error("Error reconstruyendo sesión desde query_params: %s", exc)
        return None
    finally:
        conn.close()


# === 7. FLUJO PRINCIPAL PROTEGIDO ===
def main() -> None:
    params = st.query_params

    if "usuario" not in st.session_state:
        st.session_state.usuario = None

    if st.session_state.usuario is None and params.get("s") == "1" and params.get("uid"):
        try:
            usuario_rec = _cargar_usuario_por_id(int(params.get("uid")))
            if usuario_rec:
                st.session_state.usuario = usuario_rec
                st.session_state.vista_activa = params.get("p", "inicio")
        except Exception:
            st.query_params.clear()

    usuario = st.session_state.usuario

    if usuario is None:
        if any(k in params for k in ["s", "rol", "uid", "u", "p"]):
            st.query_params.clear()
        auth.mostrar_login()
        return

    # NOTA: Se ha eliminado el bloqueo por "debe_cambiar_clave"

    vista_actual = renderizar_menu(usuario)
    if not vista_actual:
        vista_actual = st.session_state.get("vista_activa", "inicio")

    vista_anterior = st.session_state.get("_vista_anterior", "")
    if vista_anterior != vista_actual:
        gestionar_limpieza_filtros(vista_actual)
        st.session_state["_vista_anterior"] = vista_actual

    st.session_state["vista_activa"] = vista_actual

    if params.get("s") != "1":
        st.query_params["s"] = "1"
    if params.get("uid") != str(usuario["id"]):
        st.query_params["uid"] = str(usuario["id"])
    if params.get("u") != usuario.get("usuario", ""):
        st.query_params["u"] = usuario.get("usuario", "")
    if params.get("rol") != usuario.get("rol", ""):
        st.query_params["rol"] = usuario.get("rol", "")
    if params.get("p") != vista_actual:
        st.query_params["p"] = vista_actual

    permisos = set(usuario.get("permisos", []))

    try:
        if vista_actual == "inicio":
            mostrar_inicio(usuario)

        elif vista_actual == "usuarios":
            if "USUARIOS_GESTIONAR" in permisos:
                mostrar_gestion_usuarios(usuario)
            else:
                st.error("No tienes permiso para administrar usuarios.")

        elif vista_actual == "productos":
            if "PRODUCTOS_GESTIONAR" in permisos:
                mostrar_gestion_productos(usuario)
            else:
                st.error("No tienes permiso para administrar productos.")

        elif vista_actual == "asignaciones":
            if {"ASIGNACIONES_GESTIONAR", "ASIGNACIONES_VER_TODAS", "ASIGNACIONES_VER_PROPIAS"} & permisos:
                mostrar_gestion_asignaciones(usuario)
            else:
                st.error("No tienes permiso para consultar asignaciones.")

        elif vista_actual == "bitacora":
            if "BITACORA_VER" in permisos:
                mostrar_seguridad()
            else:
                st.error("No tienes permiso para consultar la bitácora de acceso.")

        else:
            mostrar_inicio(usuario)

    except Exception as exc:
        logging.error("Error crítico cargando vista %s: %s", vista_actual, exc)
        st.error(f"Error al cargar la sección '{vista_actual}'. Verifique los logs.")
        st.exception(exc)


if __name__ == "__main__":
    main()