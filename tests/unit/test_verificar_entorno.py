"""`scripts/dev/verificar-entorno.sh` con herramientas falsas (stubs) en el PATH."""

import re
import socket
import stat
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
SCRIPT = RAIZ / "scripts" / "dev" / "verificar-entorno.sh"
PUERTOS = [8080, 5432, 9000, 9001, 8181, 8090]

STUBS = {
    "docker": """#!/bin/bash
case "$1" in
  info) [ "$2" = "--format" ] && echo "${STUB_MEM:-8325308416}"; exit 0 ;;
  compose) echo "Docker Compose version v5.8.1" ;;
  ps) printf '%b' "${STUB_PS:-}" ;;
esac
""",
    "uv": """#!/bin/bash
case "$*" in
  --version) echo "uv 0.13.12" ;;
  *gethostbyname*) echo "${STUB_IP-127.0.0.1}" ;;
esac
""",
    "astro": """#!/bin/bash
echo "Astro CLI Version: ${STUB_ASTRO:-1.48.0}"
""",
    "node": """#!/bin/bash
echo "v22.23.5"
""",
}


def _claves_env_example() -> list[str]:
    texto = (RAIZ / ".env.example").read_text(encoding="utf-8")
    return re.findall(r"^([A-Za-z_][A-Za-z0-9_]*)=", texto, flags=re.M)


def _env_completo(tmp_path: Path, **pisar: str) -> Path:
    valores = {clave: "x" for clave in _claves_env_example()}
    valores.update(pisar)
    archivo = tmp_path / ".env"
    archivo.write_text("".join(f"{k}={v}\n" for k, v in valores.items()), encoding="utf-8")
    return archivo


def _correr(tmp_path: Path, sin=(), env_file: Path | None = None, **extra: str):
    stubs = tmp_path / "stubs"
    stubs.mkdir(exist_ok=True)
    for nombre, cuerpo in STUBS.items():
        if nombre in sin:
            continue
        archivo = stubs / nombre
        archivo.write_text(cuerpo, encoding="utf-8")
        archivo.chmod(archivo.stat().st_mode | stat.S_IXUSR)
    entorno = {
        "PATH": f"{stubs}:/usr/bin:/bin",
        "HOME": str(tmp_path),
        "CAUDAL_ENV_FILE": str(env_file if env_file else _env_completo(tmp_path)),
        **extra,
    }
    proc = subprocess.run(["bash", str(SCRIPT)], env=entorno, capture_output=True, text=True)
    return proc, proc.stdout.splitlines()


def _linea(lineas: list[str], estado: str, chequeo: str) -> str | None:
    return next((x for x in lineas if x.startswith(f"{estado} {chequeo}")), None)


def test_verificar_todo_ok(tmp_path):
    proc, lineas = _correr(tmp_path)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    for chequeo in (
        "docker",
        "docker compose",
        "memoria de Docker",
        "uv",
        "astro",
        "node",
        "caudal-minio",
        ".env",
    ):
        assert _linea(lineas, "OK", chequeo), (chequeo, lineas)
    assert not [x for x in lineas if x.startswith("FALTA")]


@pytest.mark.skipif(
    Path("/usr/bin/uv").exists() or Path("/bin/uv").exists(), reason="hay un uv real en /usr/bin"
)
def test_verificar_sin_uv_falta(tmp_path):
    proc, lineas = _correr(tmp_path, sin=("uv",))
    assert proc.returncode == 1
    assert _linea(lineas, "FALTA", "uv")


def test_verificar_poca_memoria_es_aviso(tmp_path):
    proc, lineas = _correr(tmp_path, STUB_MEM=str(4 * 1024**3))
    assert proc.returncode == 0
    assert _linea(lineas, "AVISO", "memoria de Docker")


def test_verificar_sin_env_falta(tmp_path):
    proc, lineas = _correr(tmp_path, env_file=tmp_path / "no-existe.env")
    assert proc.returncode == 1
    assert _linea(lineas, "FALTA", ".env")


def test_verificar_eia_vacia_es_aviso(tmp_path):
    proc, lineas = _correr(tmp_path, env_file=_env_completo(tmp_path, EIA_API_KEY=""))
    assert proc.returncode == 0
    assert "EIA_API_KEY" in (_linea(lineas, "AVISO", ".env") or "")


def test_verificar_exclude_vacio_no_avisa(tmp_path):
    proc, lineas = _correr(tmp_path, env_file=_env_completo(tmp_path, CAUDAL_DBT_EXCLUDE=""))
    assert proc.returncode == 0
    assert _linea(lineas, "OK", ".env")


def test_verificar_clave_obligatoria_vacia_falta(tmp_path):
    proc, lineas = _correr(tmp_path, env_file=_env_completo(tmp_path, ICEBERG_WAREHOUSE=""))
    assert proc.returncode == 1
    assert "ICEBERG_WAREHOUSE" in (_linea(lineas, "FALTA", ".env") or "")


def test_verificar_caudal_minio_sin_resolver_falta(tmp_path):
    proc, lineas = _correr(tmp_path, STUB_IP="")
    assert proc.returncode == 1
    assert "configure-hosts.sh" in (_linea(lineas, "FALTA", "caudal-minio") or "")


def test_verificar_astro_otra_version_es_aviso(tmp_path):
    proc, lineas = _correr(tmp_path, STUB_ASTRO="1.40.2")
    assert proc.returncode == 0
    assert _linea(lineas, "AVISO", "astro")


def _puerto_libre() -> int:
    for puerto in PUERTOS:
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", puerto)) != 0:
                return puerto
    pytest.skip("todos los puertos del proyecto están ocupados")


def test_verificar_puerto_del_proyecto_no_avisa(tmp_path):
    puerto = _puerto_libre()
    with socket.socket() as servidor:
        servidor.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        servidor.bind(("127.0.0.1", puerto))
        servidor.listen()
        proc, lineas = _correr(tmp_path, STUB_PS=f"caudal-x 0.0.0.0:{puerto}->{puerto}/tcp\\n")
    assert not _linea(lineas, "AVISO", f"puerto {puerto}"), lineas


def test_verificar_puerto_ajeno_es_aviso(tmp_path):
    puerto = _puerto_libre()
    with socket.socket() as servidor:
        servidor.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        servidor.bind(("127.0.0.1", puerto))
        servidor.listen()
        proc, lineas = _correr(tmp_path)
    assert proc.returncode == 0
    assert _linea(lineas, "AVISO", f"puerto {puerto}"), lineas


def test_verificar_puerto_en_un_rango_publicado_no_avisa(tmp_path):
    # Docker agrupa puertos seguidos: "0.0.0.0:9000-9001->9000-9001/tcp".
    puerto = _puerto_libre()
    rango = f"{puerto - 1}-{puerto + 1}"
    with socket.socket() as servidor:
        servidor.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        servidor.bind(("127.0.0.1", puerto))
        servidor.listen()
        proc, lineas = _correr(tmp_path, STUB_PS=f"caudal-x 0.0.0.0:{rango}->{rango}/tcp\\n")
    assert not _linea(lineas, "AVISO", f"puerto {puerto}"), lineas


def test_verificar_puerto_de_otro_contenedor_avisa(tmp_path):
    # El Postgres de otro proyecto en Docker también impide levantar Astro.
    puerto = _puerto_libre()
    with socket.socket() as servidor:
        servidor.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        servidor.bind(("127.0.0.1", puerto))
        servidor.listen()
        proc, lineas = _correr(tmp_path, STUB_PS=f"otro-pg 0.0.0.0:{puerto}->5432/tcp\\n")
    assert proc.returncode == 0
    assert _linea(lineas, "AVISO", f"puerto {puerto}"), lineas
