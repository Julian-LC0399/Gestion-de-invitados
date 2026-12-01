import logging
import os
import bcrypt
import pymysql
from pymysql.cursors import DictCursor

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)

DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
DB_PORT = int(os.getenv("DB_PORT", "3306"))
DB_USER = os.getenv("DB_USER", "root")
DB_PASSWORD = os.getenv("DB_PASSWORD", "1234")
DB_NAME = os.getenv("DB_NAME", "recursos")

# ---------------------------------------------------------------------------
# Detección de soporte de connect_timeout en PyMySQL
# ---------------------------------------------------------------------------
def _pymysql_soporta_connect_timeout() -> bool:
    """PyMySQL >= 0.10 acepta connect_timeout como kwarg directo."""
    try:
        partes = pymysql.__version__.split(".")
        mayor, menor = int(partes[0]), int(partes[1])
        return (mayor, menor) >= (0, 10)
    except Exception:
        return False


_SOPORTA_CONNECT_TIMEOUT = _pymysql_soporta_connect_timeout()


def _build_config(host: str) -> dict:
    cfg = {
        "host": host,
        "port": DB_PORT,
        "user": DB_USER,
        "password": DB_PASSWORD,
        "database": DB_NAME,
        "charset": "utf8mb4",
        "cursorclass": DictCursor,
        "autocommit": False,
    }
    if _SOPORTA_CONNECT_TIMEOUT:
        cfg["connect_timeout"] = 5
    return cfg


def conectar_bd():
    """Establece conexión a la base de datos recursos con fallback de host."""
    try:
        return pymysql.connect(**_build_config(DB_HOST))
    except pymysql.MySQLError as exc:
        logging.warning(
            "Fallo conectando a %s: %s. Reintentando con localhost...",
            DB_HOST, exc,
        )
        if DB_HOST != "localhost":
            try:
                return pymysql.connect(**_build_config("localhost"))
            except Exception as exc_local:
                logging.error("Error de conexión con localhost: %s", exc_local)
                return None
        logging.error("Error de conexión con la base de datos: %s", exc)
        return None
    except Exception as exc:
        logging.error("Error inesperado al conectar a la BD: %s", exc)
        return None


def get_connection():
    """Retorna una conexión activa a la base de datos recursos."""
    conn = conectar_bd()
    if conn is None:
        raise ConnectionError(
            "No se pudo establecer conexión con la base de datos recursos."
        )
    return conn


# ---------------------------------------------------------------------------
# Helpers de hash
# ---------------------------------------------------------------------------
def _hashear_clave_inicial(clave_plana: str = "1234") -> str:
    return bcrypt.hashpw(
        clave_plana.encode("utf-8"), bcrypt.gensalt()
    ).decode("utf-8")


def _es_hash_bcrypt_valido(hash_actual: str | None) -> bool:
    if not hash_actual:
        return False
    if not hash_actual.startswith(("$2a$", "$2b$", "$2y$")):
        return False
    try:
        bcrypt.checkpw(b"1234", hash_actual.encode("utf-8"))
        return True
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Diagnóstico del entorno (útil para confirmar CHECK REGEXP, versión, etc.)
# ---------------------------------------------------------------------------
def verificar_entorno() -> dict:
    """
    Devuelve información de versión de MySQL/MariaDB y PyMySQL.
    Útil para saber si CHECK constraints y REGEXP se aplican.
    """
    info = {
        "pymysql_version": getattr(pymysql, "__version__", "desconocida"),
        "connect_timeout_soportado": _SOPORTA_CONNECT_TIMEOUT,
        "db_version": None,
        "db_nombre": None,
    }
    conn = conectar_bd()
    if not conn:
        logging.warning("verificar_entorno: sin conexión a la BD.")
        return info
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT VERSION() AS v, DATABASE() AS d")
            row = cur.fetchone() or {}
            info["db_version"] = row.get("v")
            info["db_nombre"] = row.get("d")
    except Exception as exc:
        logging.error("Error en verificar_entorno: %s", exc)
    finally:
        conn.close()
    return info


# ---------------------------------------------------------------------------
# Reparación de claves iniciales (NO se ejecuta al importar)
# ---------------------------------------------------------------------------
def reparar_claves_iniciales(clave_defecto: str = "1234") -> None:
    """
    Verifica que los usuarios iniciales tengan un hash bcrypt válido.
    Si detecta 'PENDIENTE' o un hash inválido, genera un hash real
    para clave_defecto y actualiza usuarios + historico_claves.

    Debe llamarse explícitamente (por ejemplo desde main / init),
    NO al importar el módulo.
    """
    conn = conectar_bd()
    if not conn:
        logging.warning("reparar_claves_iniciales: sin conexión a la BD, se omite.")
        return

    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, usuario, password_hash
                FROM usuarios
                WHERE usuario IN ('admin_recursos', 'seg_recursos', 'aturen')
                """
            )
            usuarios = cur.fetchall()
            if not usuarios:
                return

            hash_valido = None
            reparados = 0

            for usr in usuarios:
                if not _es_hash_bcrypt_valido(usr.get("password_hash")):
                    if hash_valido is None:
                        hash_valido = _hashear_clave_inicial(clave_defecto)

                    cur.execute(
                        """
                        UPDATE usuarios
                        SET password_hash = %s,
                            intentos_fallidos = 0,
                            bloqueado_hasta = NULL,
                            bloqueado_permanente = 0,
                            activo = 1,
                            debe_cambiar_clave = 1,
                            fecha_ultimo_cambio_clave =
                                COALESCE(fecha_ultimo_cambio_clave, NOW()),
                            fecha_expiracion_clave =
                                COALESCE(fecha_expiracion_clave,
                                         DATE_ADD(NOW(), INTERVAL 90 DAY))
                        WHERE id = %s
                        """,
                        (hash_valido, usr["id"]),
                    )
                    cur.execute(
                        """
                        INSERT INTO historico_claves
                            (usuario_id, clave_hash, cambiado_por)
                        SELECT %s, %s, %s
                        WHERE NOT EXISTS (
                            SELECT 1 FROM historico_claves
                            WHERE usuario_id = %s AND clave_hash = %s
                        )
                        """,
                        (usr["id"], hash_valido, usr["id"],
                         usr["id"], hash_valido),
                    )
                    reparados += 1
                    logging.info(
                        "Clave inicializada para usuario: %s", usr["usuario"]
                    )

        if reparados > 0:
            conn.commit()
            logging.info(
                "%d usuario(s) inicializados con hash bcrypt válido.", reparados
            )
        else:
            logging.info(
                "Todas las claves iniciales ya cuentan con hash bcrypt válido."
            )
    except Exception as exc:
        conn.rollback()
        logging.error("Error en reparar_claves_iniciales: %s", exc)
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Consultas de usuarios
# ---------------------------------------------------------------------------
def obtener_usuarios() -> list[dict]:
    """Lista de usuarios SIN exponer password_hash."""
    conn = conectar_bd()
    if not conn:
        return []
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    id, cedula, nombre, usuario, correo, rol, cargo, activo,
                    debe_cambiar_clave, intentos_fallidos, bloqueado_hasta,
                    bloqueado_permanente, fecha_ultimo_cambio_clave,
                    fecha_expiracion_clave, creado_en
                FROM usuarios
                ORDER BY id ASC
                """
            )
            return cur.fetchall()
    except Exception as exc:
        logging.error("Error al consultar usuarios: %s", exc)
        return []
    finally:
        conn.close()


def obtener_usuario_por_login(usuario_o_correo: str) -> dict | None:
    """
    Busca un usuario por 'usuario' o 'correo'.
    Uso interno para autenticación (sí incluye password_hash).
    """
    conn = conectar_bd()
    if not conn:
        return None
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, cedula, nombre, usuario, correo, password_hash,
                       debe_cambiar_clave, intentos_fallidos, bloqueado_hasta,
                       bloqueado_permanente, activo, rol, cargo,
                       fecha_expiracion_clave
                FROM usuarios
                WHERE usuario = %s OR correo = %s
                LIMIT 1
                """,
                (usuario_o_correo, usuario_o_correo),
            )
            return cur.fetchone()
    except Exception as exc:
        logging.error("Error al buscar usuario por login: %s", exc)
        return None
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Histórico de claves
# ---------------------------------------------------------------------------
def obtener_historico_claves(usuario_id: int) -> list[dict]:
    conn = conectar_bd()
    if not conn:
        return []
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, usuario_id, fecha_cambio, cambiado_por
                FROM historico_claves
                WHERE usuario_id = %s
                ORDER BY fecha_cambio DESC, id DESC
                """,
                (usuario_id,),
            )
            return cur.fetchall()
    except Exception as exc:
        logging.error("Error al consultar historico_claves: %s", exc)
        return []
    finally:
        conn.close()


def registrar_historico_clave(
    usuario_id: int,
    clave_hash: str,
    cambiado_por: int | None = None,
) -> bool:
    conn = conectar_bd()
    if not conn:
        return False
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO historico_claves
                    (usuario_id, clave_hash, cambiado_por)
                VALUES (%s, %s, %s)
                """,
                (usuario_id, clave_hash, cambiado_por),
            )
        conn.commit()
        return True
    except Exception as exc:
        conn.rollback()
        logging.error("Error al registrar historico_claves: %s", exc)
        return False
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Auditoría de usuarios
# ---------------------------------------------------------------------------
def registrar_auditoria_usuario(
    usuario_id: int | None,
    usuario_afectado: str,
    accion: str,
    valor_anterior: str | None = None,
    valor_nuevo: str | None = None,
    comentario: str | None = None,
) -> bool:
    conn = conectar_bd()
    if not conn:
        return False
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO historico_usuarios
                    (usuario_id, usuario_afectado, accion_realizada,
                     valor_anterior, valor_nuevo, comentario)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (usuario_id, usuario_afectado, accion,
                 valor_anterior, valor_nuevo, comentario),
            )
        conn.commit()
        return True
    except Exception as exc:
        conn.rollback()
        logging.error("Error al registrar auditoria de usuario: %s", exc)
        return False
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Bitácora de acceso
# ---------------------------------------------------------------------------
def obtener_bitacora_acceso(limit: int = 100) -> list[dict]:
    conn = conectar_bd()
    if not conn:
        return []
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    id, usuario_id, correo_intento, evento, resultado,
                    ip_origen, detalle, registrado_en
                FROM bitacora_acceso
                ORDER BY registrado_en DESC, id DESC
                LIMIT %s
                """,
                (limit,),
            )
            return cur.fetchall()
    except Exception as exc:
        logging.error("Error al obtener bitacora_acceso: %s", exc)
        return []
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Punto de entrada: inicialización explícita (NO se ejecuta al importar)
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    logging.info("== Diagnóstico de entorno ==")
    logging.info("Info: %s", verificar_entorno())
    logging.info("== Reparando claves iniciales ==")
    reparar_claves_iniciales("1234")
    logging.info("== Usuarios actuales ==")
    for u in obtener_usuarios():
        logging.info(u)