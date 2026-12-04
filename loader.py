import streamlit.web.cli as stcli
import os
import sys
import time
import webbrowser
import atexit
import multiprocessing
import subprocess
import logging
import signal
import socket

# =============================================================================
# CONFIGURACION GLOBAL
# =============================================================================
STREAMLIT_PROCESS = None
SISTEMA_ACTIVO = True
LOCK_FILE = None
LOG_DIR = None
PUERTO_FIJO = 8501
URL_LOCAL = f"http://127.0.0.1:{PUERTO_FIJO}"

# =============================================================================
# CONFIGURACION DE LOGS
# =============================================================================
def setup_logging():
    global LOG_DIR
    if getattr(sys, 'frozen', False):
        LOG_DIR = os.path.dirname(sys.executable)
    else:
        LOG_DIR = os.path.dirname(os.path.abspath(__file__))
    
    log_file = os.path.join(LOG_DIR, "fiestas_loader.log")
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler(log_file, encoding='utf-8'),
            logging.StreamHandler()
        ]
    )
    return logging.getLogger(__name__)

logger = None

# =============================================================================
# VERIFICAR SI EL PUERTO ESTÁ LIBRE
# =============================================================================
def puerto_libre(puerto):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(('127.0.0.1', puerto))
            return True
        except socket.error:
            return False

# =============================================================================
# FUNCION PARA FILTRAR SALIDA DE STREAMLIT
# =============================================================================
class FilterStreamlitOutput:
    def __init__(self, original):
        self.original = original
    
    def write(self, text):
        if "Local URL" not in text and "Network URL" not in text:
            self.original.write(text)
    
    def flush(self):
        self.original.flush()

# =============================================================================
# MANEJO DE INSTANCIA UNICA (LOCK FILE)
# =============================================================================
def obtener_lock_file():
    if getattr(sys, 'frozen', False):
        lock_dir = os.path.dirname(sys.executable)
    else:
        lock_dir = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(lock_dir, "fiestas.lock")

def verificar_instancia_unica():
    global LOCK_FILE
    lock_path = obtener_lock_file()
    
    try:
        if os.path.exists(lock_path):
            try:
                with open(lock_path, 'r') as f:
                    pid = int(f.read().strip())
                result = subprocess.run(
                    ['tasklist', '/FI', f'PID eq {pid}'],
                    capture_output=True, text=True
                )
                if str(pid) in result.stdout:
                    logger.error(f"El sistema ya esta ejecutandose (PID: {pid})")
                    return False
                else:
                    os.remove(lock_path)
            except:
                try: os.remove(lock_path)
                except: pass
        
        with open(lock_path, 'w') as f:
            f.write(str(os.getpid()))
        LOCK_FILE = lock_path
        atexit.register(eliminar_lock_file)
        return True
    except Exception as e:
        logger.error(f"Error verificando instancia unica: {e}")
        return True

def eliminar_lock_file():
    global LOCK_FILE
    if LOCK_FILE and os.path.exists(LOCK_FILE):
        try: os.remove(LOCK_FILE)
        except: pass

# =============================================================================
# UTILIDADES DE RUTAS
# =============================================================================
def resolve_path(path):
    if getattr(sys, 'frozen', False):
        bundle_dir = sys._MEIPASS
    else:
        bundle_dir = os.path.dirname(os.path.abspath(__file__))
    return os.path.normpath(os.path.join(bundle_dir, path))

# =============================================================================
# MANEJADOR DE SEÑALES
# =============================================================================
def signal_handler(signum, frame):
    global SISTEMA_ACTIVO
    logger.info(f"[SISTEMA] Señal {signum} recibida, cerrando...")
    SISTEMA_ACTIVO = False
    detener_todo()
    sys.exit(0)

# =============================================================================
# EJECUTAR STREAMLIT
# =============================================================================
def ejecutar_streamlit():
    global logger
    if logger is None:
        logger = setup_logging()
    
    try:
        script_path = resolve_path("app.py")
        logger.info(f"[STREAMLIT] Iniciando app.py en: {script_path}")
        
        if not os.path.exists(script_path):
            logger.error(f"[STREAMLIT] No se encontro app.py en: {script_path}")
            return False
        
        original_stdout = sys.stdout
        original_stderr = sys.stderr
        sys.stdout = FilterStreamlitOutput(original_stdout)
        sys.stderr = FilterStreamlitOutput(original_stderr)
        
        try:
            # --server.headless=true es CLAVE para evitar múltiples pestañas
            sys.argv = [
                "streamlit",
                "run",
                script_path,
                f"--server.port={PUERTO_FIJO}",
                "--server.address=127.0.0.1",
                "--server.headless=true",       # <--- Evita que Streamlit abra el navegador
                "--browser.gatherUsageStats=false",
                "--client.toolbarMode=viewer",
                "--global.developmentMode=false",
                "--server.enableCORS=false",
                "--server.enableXsrfProtection=false"
            ]
            logger.info(f"[STREAMLIT] Ejecutando servidor en puerto {PUERTO_FIJO}...")
            stcli.main()
        finally:
            sys.stdout = original_stdout
            sys.stderr = original_stderr
        
    except Exception as e:
        logger.error(f"[STREAMLIT] Error: {e}")

# =============================================================================
# MANEJO DE PROCESOS
# =============================================================================
def iniciar_streamlit():
    global STREAMLIT_PROCESS, logger
    if logger is None:
        logger = setup_logging()
    
    try:
        script_path = resolve_path("app.py")
        if not os.path.exists(script_path):
            logger.error(f"[STREAMLIT] No se encontro app.py")
            return False
        
        intentos = 0
        while not puerto_libre(PUERTO_FIJO) and intentos < 10:
            logger.info(f"[SISTEMA] Puerto {PUERTO_FIJO} ocupado, esperando...")
            time.sleep(1)
            intentos += 1
        
        if not puerto_libre(PUERTO_FIJO):
            logger.error(f"[SISTEMA] El puerto {PUERTO_FIJO} está bloqueado por otro programa.")
            return False

        STREAMLIT_PROCESS = multiprocessing.Process(
            target=ejecutar_streamlit,
            name="StreamlitServer"
        )
        STREAMLIT_PROCESS.start()
        
        time.sleep(3)
        
        if STREAMLIT_PROCESS.is_alive():
            logger.info(f"[STREAMLIT] Servidor iniciado - PID: {STREAMLIT_PROCESS.pid}")
            return True
        return False
        
    except Exception as e:
        logger.error(f"[STREAMLIT] Error: {e}")
        return False

def detener_todo():
    global STREAMLIT_PROCESS, SISTEMA_ACTIVO
    SISTEMA_ACTIVO = False
    logger.info("[SISTEMA] Deteniendo procesos...")
    
    if STREAMLIT_PROCESS and STREAMLIT_PROCESS.is_alive():
        try:
            STREAMLIT_PROCESS.terminate()
            STREAMLIT_PROCESS.join(timeout=5)
            if STREAMLIT_PROCESS.is_alive():
                STREAMLIT_PROCESS.kill()
            logger.info("[STREAMLIT] Detenido")
        except Exception as e:
            logger.error(f"[STREAMLIT] Error al detener: {e}")

# =============================================================================
# ABRIR NAVEGADOR (ESPERANDO A QUE EL PUERTO ESTÉ ACTIVO)
# =============================================================================
def abrir_navegador():
    # Esperamos a que el puerto 8501 esté escuchando de verdad
    for _ in range(20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(('127.0.0.1', PUERTO_FIJO)) == 0:
                # El puerto ya está abierto
                break
        time.sleep(1)

    try:
        webbrowser.open_new_tab(URL_LOCAL)
        logger.info(f"[WEB] Navegador abierto en {URL_LOCAL}")
    except Exception as e:
        logger.warning(f"[WEB] No se pudo abrir navegador: {e}")

def mostrar_consola():
    os.system('cls' if sys.platform == 'win32' else 'clear')
    print("=" * 70)
    print("  AGROFALINI CORP - Sistema de Gestion de Fiestas")
    print("=" * 70)
    print()
    print("  [WEB] ACCESO:")
    print("  ------------------------------------------------------")
    print(f"  {URL_LOCAL}")
    print("  ------------------------------------------------------")
    print()
    print("  ✅ El servidor esta corriendo en segundo plano.")
    print("  ✅ Para detener el sistema: Presiona Ctrl+C en esta ventana.")
    print()
    print("  Logs disponibles en: fiestas_loader.log")
    print("=" * 70)
    print()

# =============================================================================
# FUNCION PRINCIPAL
# =============================================================================
def main():
    global SISTEMA_ACTIVO, logger
    logger = setup_logging()
    
    if not verificar_instancia_unica():
        input("\nPresiona Enter para salir...")
        sys.exit(1)
    
    logger.info("=" * 70)
    logger.info("INICIANDO SISTEMA DE FIESTAS")
    logger.info(f"Directorio: {os.getcwd()}")
    if getattr(sys, 'frozen', False):
        logger.info(f"Modo: CONGELADO (EXE)")
    else:
        logger.info(f"Modo: DESARROLLO")
    logger.info("=" * 70)

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    if getattr(sys, 'frozen', False):
        sys.path.insert(0, sys._MEIPASS)
        os.chdir(os.path.dirname(sys.executable))

    mostrar_consola()

    logger.info("[SISTEMA] Iniciando Streamlit...")
    
    if not iniciar_streamlit():
        logger.error("[SISTEMA] Streamlit no se inicio correctamente")
        print("\n[ERROR] No se pudo iniciar el servidor web.")
        detener_todo()
        input("\nPresione ENTER para salir...")
        sys.exit(1)

    import threading
    threading.Thread(target=abrir_navegador, daemon=True).start()

    logger.info("[SISTEMA] Sistema iniciado correctamente")
    
    try:
        while SISTEMA_ACTIVO:
            if STREAMLIT_PROCESS and not STREAMLIT_PROCESS.is_alive():
                logger.warning("[SISTEMA] Streamlit se detuvo inesperadamente.")
                print("\n[INFO] El servidor web se ha detenido. Cerrando el sistema...")
                break
            time.sleep(2)
            
    except KeyboardInterrupt:
        logger.info("[SISTEMA] Interrupcion recibida (Ctrl+C)")
    finally:
        detener_todo()
        eliminar_lock_file()
        logger.info("[SISTEMA] Sistema finalizado")
        time.sleep(1)

if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()