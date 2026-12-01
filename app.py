import base64
import logging
import os
from pathlib import Path
import sys
import pandas as pd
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
    """Localiza recursos dentro del paquete o en desarrollo."""
    if hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, relative_path)
    return os.path.join(os.path.abspath("."), relative_path)


def get_favicon_base64() -> str:
    """Genera un favicon en base64 desde archivo o crea uno SVG por defecto."""
    try:
        favicon_path = get_resource_path("favicon.ico")
        if os.path.exists(favicon_path):
            with open(favicon_path, "rb") as f:
                return base64.b64encode(f.read()).decode()
    except Exception as exc:
        logging.error("Error cargando favicon: %s", exc)

    svg_icon = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
        <rect width="100" height="100" rx="16" fill="#003366"/>
        <text x="50" y="64" font-size="44" font-weight="bold" text-anchor="middle" fill="#ffffff">R</text>
        <text x="50" y="88" font-size="13" text-anchor="middle" fill="#bae6fd">RECURSOS</text>
    </svg>"""
    return base64.b64encode(svg_icon.encode("utf-8")).decode()


# === 4. CONFIGURACIÓN DE PÁGINA Y ESTILOS ===
favicon_path = get_resource_path("favicon.ico")
st.set_page_config(
    page_title="RECURSOS - Control y Asignación",
    page_icon=favicon_path if os.path.exists(favicon_path) else "📦",
    layout="wide",
    initial_sidebar_state="expanded",
)

favicon_b64 = get_favicon_base64()
st.markdown(
    f"""
    <link rel="icon" type="image/x-icon" href="data:image/x-icon;base64,{favicon_b64}"/>
    <link rel="shortcut icon" type="image/x-icon" href="data:image/x-icon;base64,{favicon_b64}"/>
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
from db import get_connection
from gestion import mostrar_gestion_usuarios
from inicio import mostrar_inicio
from menu import renderizar_menu
from productos import mostrar_gestion_productos
from seguridad import mostrar_seguridad


# === 6. LIMPIEZA DE ESTADO ENTRE SECCIONES ===
def gestionar_limpieza_filtros(vista_destino: str) -> None:
    """Limpia filtros y estados temporales al cambiar de sección."""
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
    """Reconstruye el perfil activo desde la BD cuando se recarga con query_params."""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    id, cedula, nombre, usuario, correo,
                    debe_cambiar_clave, rol, cargo, activo, bloqueado_permanente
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


# === 7. VISTA DE ASIGNACIONES ===
def _consultar_asignaciones(usuario: dict) -> list[dict]:
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            if "ASIGNACIONES_VER_TODAS" in usuario.get("permisos", []):
                cur.execute(
                    """
                    SELECT
                        a.id,
                        u.cedula AS empleado_cedula,
                        u.nombre AS empleado_nombre,
                        u.usuario AS empleado_usuario,
                        p.codigo AS producto_codigo,
                        p.nombre AS producto_nombre,
                        a.cantidad_asignada,
                        a.estado,
                        a.fecha_asignacion,
                        a.fecha_devolucion_real,
                        a.observaciones
                    FROM asignaciones a
                    INNER JOIN usuarios u ON u.id = a.usuario_id
                    INNER JOIN productos p ON p.id = a.producto_id
                    ORDER BY a.fecha_asignacion DESC
                    """
                )
            else:
                cur.execute(
                    """
                    SELECT
                        a.id,
                        u.cedula AS empleado_cedula,
                        u.nombre AS empleado_nombre,
                        u.usuario AS empleado_usuario,
                        p.codigo AS producto_codigo,
                        p.nombre AS producto_nombre,
                        a.cantidad_asignada,
                        a.estado,
                        a.fecha_asignacion,
                        a.fecha_devolucion_real,
                        a.observaciones
                    FROM asignaciones a
                    INNER JOIN usuarios u ON u.id = a.usuario_id
                    INNER JOIN productos p ON p.id = a.producto_id
                    WHERE a.usuario_id = %s
                    ORDER BY a.fecha_asignacion DESC
                    """,
                    (usuario["id"],),
                )
            return cur.fetchall()
    finally:
        conn.close()


def vista_asignaciones(usuario: dict) -> None:
    st.markdown(
        """
        <div class="section-header">
            <div>
                <h2 class="section-title">Asignaciones de Recursos</h2>
                <div class="section-subtitle">Control y seguimiento de entregas y devoluciones</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    puede_ver_todas = "ASIGNACIONES_VER_TODAS" in usuario.get("permisos", [])
    st.caption(
        "Mostrando todas las asignaciones registradas."
        if puede_ver_todas
        else "Mostrando únicamente los productos asignados a tu cuenta."
    )

    filas = _consultar_asignaciones(usuario)
    if filas:
        st.dataframe(pd.DataFrame(filas), use_container_width=True, hide_index=True)
    else:
        st.info("No hay asignaciones registradas para mostrar.")


# === 8. FLUJO PRINCIPAL PROTEGIDO ===
def main() -> None:
    params = st.query_params

    if "usuario" not in st.session_state:
        st.session_state.usuario = None

    # Reconstruir sesión si viene autenticada en query_params (recarga de navegador)
    if st.session_state.usuario is None and params.get("s") == "1" and params.get("uid"):
        try:
            usuario_rec = _cargar_usuario_por_id(int(params.get("uid")))
            if usuario_rec:
                st.session_state.usuario = usuario_rec
                st.session_state.vista_activa = params.get("p", "inicio")
        except Exception:
            st.query_params.clear()

    usuario = st.session_state.usuario

    # Pantalla de Login (delegada directamente a auth.py estilo SIMPOL)
    if usuario is None:
        if any(k in params for k in ["s", "rol", "uid", "u", "p"]):
            st.query_params.clear()
        auth.mostrar_login()
        return

    # Forzar cambio de clave si la política de seguridad lo exige
    if usuario.get("debe_cambiar_clave"):
        st.warning("Por política de seguridad debes actualizar tu contraseña antes de continuar.")
        st.session_state["modo_recuperacion"] = True
        auth.mostrar_login()
        return

    # Renderizar menú lateral y obtener sección activa
    vista_actual = renderizar_menu(usuario)
    if not vista_actual:
        vista_actual = st.session_state.get("vista_activa", "inicio")

    vista_anterior = st.session_state.get("_vista_anterior", "")
    if vista_anterior != vista_actual:
        gestionar_limpieza_filtros(vista_actual)
        st.session_state["_vista_anterior"] = vista_actual

    st.session_state["vista_activa"] = vista_actual

    # Sincronizar estado de navegación en URL (query_params)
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

    # Enrutador de módulos protegidos por permisos
    try:
        if vista_actual == "inicio":
            mostrar_inicio(usuario)
        elif vista_actual == "usuarios":
            if "USUARIOS_GESTIONAR" in usuario.get("permisos", []):
                mostrar_gestion_usuarios(usuario)
            else:
                st.error("No tienes permiso para administrar usuarios.")
        elif vista_actual == "productos":
            if "PRODUCTOS_GESTIONAR" in usuario.get("permisos", []):
                mostrar_gestion_productos()
            else:
                st.error("No tienes permiso para administrar productos.")
        elif vista_actual == "asignaciones":
            vista_asignaciones(usuario)
        elif vista_actual == "bitacora":
            if "BITACORA_VER" in usuario.get("permisos", []):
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