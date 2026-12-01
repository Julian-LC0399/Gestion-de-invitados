import streamlit as st
from auth import cerrar_sesion_usuario


OPCIONES_MENU = [
    ("inicio", "🏠 Inicio"),
    ("usuarios", "👥 Gestión de usuarios"),
    ("productos", "📦 Productos"),
    ("asignaciones", "📋 Asignaciones"),
    ("bitacora", "🕵️ Bitácora"),
]

PERMISOS_MENU = {
    "usuarios": {"USUARIOS_GESTIONAR"},
    "productos": {"PRODUCTOS_GESTIONAR"},
    "asignaciones": {
        "ASIGNACIONES_GESTIONAR",
        "ASIGNACIONES_VER_TODAS",
        "ASIGNACIONES_VER_PROPIAS",
    },
    "bitacora": {"BITACORA_VER"},
}


def _cerrar_sesion_limpio(usuario: dict | None) -> None:
    cerrar_sesion_usuario(usuario)
    for clave in list(st.session_state.keys()):
        del st.session_state[clave]
    st.query_params.clear()
    st.rerun()


def _puede_ver(vista_id: str, permisos: set[str]) -> bool:
    """Un permiso = una entrada de menú. Inicio es visible para todos."""
    if vista_id == "inicio":
        return True
    requeridos = PERMISOS_MENU.get(vista_id, set())
    return bool(requeridos & permisos)


def renderizar_menu(usuario: dict | None) -> str:
    permisos = set((usuario or {}).get("permisos", []))
    vista_actual = st.session_state.get("vista_activa", "inicio")

    with st.sidebar:
        nombre = (usuario or {}).get("nombre") or (usuario or {}).get("usuario") or "Usuario"
        rol = (usuario or {}).get("rol", "")
        cargo = (usuario or {}).get("cargo") or "Sin cargo asignado"

        st.markdown(
            f"""
            <div class="card-panel" style="margin-bottom: 1rem;">
                <div style="font-weight: 700; font-size: 1.05rem; color: #064e3b;">{nombre}</div>
                <div style="font-size: 0.85rem; color: #475569; margin-top: 0.15rem;">{cargo}</div>
                <div style="margin-top: 0.45rem;">
                    <span class="login-badge" style="margin-bottom: 0;">{rol}</span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown("**Navegación**")
        opciones_visibles = [
            (vid, etiqueta)
            for vid, etiqueta in OPCIONES_MENU
            if _puede_ver(vid, permisos)
        ]

        if not opciones_visibles:
            st.caption("Sin módulos habilitados para tu rol.")

        for vista_id, etiqueta in opciones_visibles:
            es_activa = vista_actual == vista_id
            if st.button(
                etiqueta,
                key=f"nav_{vista_id}",
                use_container_width=True,
                type="primary" if es_activa else "secondary",
            ):
                st.session_state["vista_activa"] = vista_id
                st.query_params["p"] = vista_id
                st.rerun()

        st.divider()

        if st.button("🚪 Cerrar sesión", key="btn_cerrar_sesion", use_container_width=True):
            _cerrar_sesion_limpio(usuario)

    return st.session_state.get("vista_activa", "inicio")