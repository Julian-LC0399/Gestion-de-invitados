import streamlit as st
from auth import cerrar_sesion_usuario


OPCIONES_MENU = [
    ("usuarios", "👥 Gestión de usuarios"),
    ("productos", "📦 Productos"),
    ("bitacora", "🕵️ Bitácora"),
]


def _cerrar_sesion_limpio(usuario: dict | None) -> None:
    cerrar_sesion_usuario(usuario)
    for clave in list(st.session_state.keys()):
        del st.session_state[clave]
    st.query_params.clear()
    st.rerun()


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
        for vista_id, etiqueta in OPCIONES_MENU:
            if vista_id == "usuarios" and "USUARIOS_GESTIONAR" not in permisos:
                continue
            if vista_id == "productos" and "PRODUCTOS_GESTIONAR" not in permisos:
                continue
            if vista_id == "bitacora" and "BITACORA_VER" not in permisos:
                continue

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