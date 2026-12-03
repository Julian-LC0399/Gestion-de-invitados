import streamlit as st


def mostrar_inicio(usuario: dict | None = None) -> None:
    usr = usuario or st.session_state.get("usuario") or {}
    nombre = usr.get("nombre") or usr.get("usuario") or "Usuario"
    rol = str(usr.get("rol", "EMPLEADO")).upper()
    cargo = usr.get("cargo") or "Operador del Sistema"

    # ======================================================================
    # TEXTOS DINÁMICOS SEGÚN EL ROL
    # ======================================================================
    if rol == "ADMIN":
        msj_bienvenida = f"Como Administrador, tienes control total sobre la plataforma, {nombre}."
        msj_explicacion = (
            "Desde tu panel puedes gestionar las cuentas de usuario y sus permisos, "
            "administrar el catálogo de combos y productos, supervisar todas las asignaciones "
            "de la fiesta y auditar la bitácora de accesos del sistema."
        )
        modulos = [
            ("👥 Gestión de Usuarios", "Crea, edita y suspende cuentas. Asigna roles y restablece contraseñas."),
            ("📦 Productos", "Administra el catálogo de combos navideños, cantidades totales y stock disponible."),
            ("📋 Asignaciones", "Registra entregas, procesa devoluciones y audita el historial de todas las asignaciones."),
            ("🕵️ Bitácora", "Revisa los inicios de sesión, intentos fallidos y cambios realizados en el sistema.")
        ]
    elif rol == "SEGURIDAD":
        msj_bienvenida = f"Como Oficial de Seguridad, tu prioridad es la vigilancia y auditoría, {nombre}."
        msj_explicacion = (
            "Tienes acceso de solo lectura a las asignaciones para verificar que todo se entregue correctamente. "
            "Además, puedes revisar exhaustivamente la bitácora de accesos y el histórico de cambios de usuarios "
            "para garantizar la integridad del evento."
        )
        modulos = [
            ("📋 Asignaciones (Solo lectura)", "Supervisa todas las entregas y devoluciones registradas por los administradores."),
            ("🕵️ Bitácora", "Audita inicios de sesión, intentos fallidos y trazabilidad de cambios en tiempo real.")
        ]
    else: # EMPLEADO
        msj_bienvenida = f"¡Hola, {nombre}! Bienvenido a la plataforma de la fiesta."
        msj_explicacion = (
            "Desde tu cuenta puedes consultar los combos que se te han asignado. "
            "Si tienes alguna duda sobre tu pedido o no ves tu asignación, por favor contacta "
            "al área de administración o coordinación del evento."
        )
        modulos = [
            ("📋 Mis Asignaciones", "Consulta el combo que te fue asignado y verifica si tu entrega ya fue procesada.")
        ]

    # ======================================================================
    # RENDERIZADO DE LA INTERFAZ
    # ======================================================================
    st.markdown(
        """
        <div class="section-header">
            <div>
                <h2 class="section-title">Panel de Inicio</h2>
                <div class="section-subtitle">Sistema de Gestión de Fiestas</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Tarjeta de Bienvenida
    st.markdown(
        f"""
        <div class="card-panel">
            <h3 style="margin-top: 0; color: #0D47A1;">{msj_bienvenida}</h3>
            <p style="color: #4A5A72; margin-bottom: 0.75rem; font-size: 15px; line-height: 1.5;">
                {msj_explicacion}
            </p>
            <div style="margin-top: 1rem;">
                <span class="login-badge" style="margin-bottom: 0;">Perfil: {rol}</span>
                <span style="color: #64748B; font-size: 13px; margin-left: 10px;">({cargo})</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Tarjeta de Módulos Disponibles
    html_modulos = """
    <div class="card-panel">
        <h4 style="margin-top: 0; color: #0D47A1;">Tus Accesos Disponibles</h4>
        <ul style="margin-bottom: 0; color: #4A5A72; line-height: 1.8; font-size: 14px;">
    """
    for titulo, desc in modulos:
        html_modulos += f"<li><strong style='color: #1A2332;'>{titulo}:</strong> {desc}</li>"
    html_modulos += "</ul></div>"

    st.markdown(html_modulos, unsafe_allow_html=True)