import streamlit as st


def mostrar_inicio(usuario: dict | None = None) -> None:
    usr = usuario or st.session_state.get("usuario") or {}
    nombre = usr.get("nombre") or usr.get("usuario") or "Usuario"
    rol = usr.get("rol", "EMPLEADO")
    cargo = usr.get("cargo") or "Operador del Sistema"
    permisos = usr.get("permisos", [])

    st.markdown(
        """
        <div class="section-header">
            <div>
                <h2 class="section-title">Panel de Inicio</h2>
                <div class="section-subtitle">Sistema de Control y Asignación de Recursos</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        f"""
        <div class="card-panel">
            <h3 style="margin-top: 0; color: #064e3b;">Bienvenido, {nombre}</h3>
            <p style="color: #475569; margin-bottom: 0.75rem;">
                Has ingresado al sistema con perfil <strong>{rol}</strong> ({cargo}).
                Utiliza el menú lateral para desplazarte entre las secciones habilitadas para tu cuenta.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        """
        <div class="card-panel">
            <h4 style="margin-top: 0; color: #064e3b;">Accesos y Módulos Disponibles</h4>
            <ul style="margin-bottom: 0; color: #334155; line-height: 1.7;">
                <li><strong>Productos:</strong> consulta y administración del catálogo de recursos y existencias.</li>
                <li><strong>Asignaciones:</strong> registro y seguimiento de entregas y devoluciones de recursos.</li>
                <li><strong>Gestión de usuarios:</strong> administración de cuentas, roles, bloqueos y políticas de clave.</li>
                <li><strong>Bitácora:</strong> revisión de eventos de inicio de sesión, cierres y trazabilidad.</li>
            </ul>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if permisos:
        with st.expander("Ver permisos asignados a tu rol"):
            for cod in permisos:
                st.write(f"• `{cod}`")