"""Los scripts de shell corren en Linux, macOS (bash 3.2, herramientas BSD) y WSL."""

import re
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
CONFIGURE_HOSTS = RAIZ / "scripts" / "setup" / "configure-hosts.sh"
LINEA = "127.0.0.1\tcaudal-minio\t# caudal-lakehouse: endpoint S3 local"

# Comandos u opciones que solo existen en GNU o en bash >= 4.
PROHIBIDOS = [
    r"sed -i",
    r"mktemp --",
    r"readlink -f",
    r"date -d",
    r"grep -P",
    r"declare -A",
    r"\bmapfile\b",
    r"\breadarray\b",
    r"\$\{\w+,,\}",
]


def _scripts() -> list[Path]:
    salida = subprocess.run(
        ["git", "ls-files", "*.sh"], cwd=RAIZ, capture_output=True, text=True, check=True
    ).stdout
    return [RAIZ / linea for linea in salida.splitlines() if linea]


def _sin_comentarios(script: Path) -> list[tuple[int, str]]:
    return [
        (n, linea)
        for n, linea in enumerate(script.read_text(encoding="utf-8").splitlines(), 1)
        if not linea.lstrip().startswith("#")
    ]


def test_scripts_sin_comandos_exclusivos_de_gnu():
    hallazgos = [
        f"{script.relative_to(RAIZ)}:{n}: {patron}"
        for script in _scripts()
        for n, linea in _sin_comentarios(script)
        for patron in PROHIBIDOS
        if re.search(patron, linea)
    ]
    assert not hallazgos, hallazgos


def test_getent_solo_en_configure_hosts():
    con_getent = {
        script.relative_to(RAIZ).as_posix()
        for script in _scripts()
        for _, linea in _sin_comentarios(script)
        if re.search(r"\bgetent\b", linea)
    }
    assert con_getent <= {"scripts/setup/configure-hosts.sh"}, con_getent


def test_scripts_sintaxis_bash():
    for script in _scripts():
        proc = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
        assert proc.returncode == 0, f"{script.relative_to(RAIZ)}: {proc.stderr}"


def _configure(tmp_path: Path, sistema: str, hosts: str = "", wsl_conf: str | None = None):
    archivo_hosts = tmp_path / "hosts"
    archivo_hosts.write_text(hosts, encoding="utf-8")
    archivo_wsl = tmp_path / "wsl.conf"
    if wsl_conf is not None:
        archivo_wsl.write_text(wsl_conf, encoding="utf-8")
    proc = subprocess.run(
        ["bash", str(CONFIGURE_HOSTS)],
        env={
            "PATH": "/usr/bin:/bin",
            "CAUDAL_OS": sistema,
            "CAUDAL_HOSTS_FILE": str(archivo_hosts),
            "CAUDAL_WSL_CONF": str(archivo_wsl),
        },
        capture_output=True,
        text=True,
    )
    return proc, archivo_hosts, archivo_wsl


def test_configure_hosts_agrega_la_linea(tmp_path):
    proc, hosts, _ = _configure(tmp_path, "linux", "127.0.0.1\tlocalhost\n")
    assert proc.returncode == 0, proc.stderr
    assert hosts.read_text(encoding="utf-8").splitlines() == ["127.0.0.1\tlocalhost", LINEA]


def test_configure_hosts_es_idempotente(tmp_path):
    _configure(tmp_path, "wsl", "127.0.0.1\tlocalhost\n", "[boot]\nsystemd=true\n")
    proc, hosts, wsl = _configure(tmp_path, "wsl", hosts=(tmp_path / "hosts").read_text())
    assert proc.returncode == 0, proc.stderr
    assert hosts.read_text(encoding="utf-8").count("caudal-minio") == 1
    texto_wsl = wsl.read_text(encoding="utf-8")
    assert texto_wsl.count("generateHosts") == 1
    assert texto_wsl.count("[network]") == 1


def test_configure_hosts_quita_dmf_minio(tmp_path):
    proc, hosts, _ = _configure(tmp_path, "linux", "127.0.0.1\tdmf-minio\n127.0.0.1\tlocalhost\n")
    assert proc.returncode == 0, proc.stderr
    texto = hosts.read_text(encoding="utf-8")
    assert "dmf-minio" not in texto
    assert "127.0.0.1\tlocalhost" in texto
    assert LINEA in texto


def test_configure_hosts_otra_ip_avisa_y_falla(tmp_path):
    original = "10.0.0.5 caudal-minio\n"
    proc, hosts, _ = _configure(tmp_path, "linux", original)
    assert proc.returncode == 1
    assert "10.0.0.5" in proc.stderr
    assert hosts.read_text(encoding="utf-8") == original


def test_configure_hosts_wsl_toca_wsl_conf(tmp_path):
    proc, _, wsl = _configure(tmp_path, "wsl", "", "[boot]\nsystemd=true\n")
    assert proc.returncode == 0, proc.stderr
    texto = wsl.read_text(encoding="utf-8")
    assert "[boot]\nsystemd=true" in texto
    assert re.search(r"\[network\]\ngenerateHosts = false", texto)


def test_configure_hosts_wsl_usa_la_seccion_network_existente(tmp_path):
    proc, _, wsl = _configure(tmp_path, "wsl", "", "[network]\nhostname = caja\n")
    assert proc.returncode == 0, proc.stderr
    texto = wsl.read_text(encoding="utf-8")
    assert texto.count("[network]") == 1
    assert "hostname = caja" in texto
    assert "generateHosts = false" in texto


@pytest.mark.parametrize("sistema", ["macos", "linux"])
def test_configure_hosts_fuera_de_wsl_no_toca_wsl_conf(tmp_path, sistema):
    proc, hosts, wsl = _configure(tmp_path, sistema, "")
    assert proc.returncode == 0, proc.stderr
    assert not wsl.exists()
    assert LINEA in hosts.read_text(encoding="utf-8")


def test_configure_hosts_sin_permiso_pide_sudo(tmp_path):
    hosts = tmp_path / "hosts"
    hosts.write_text("", encoding="utf-8")
    hosts.chmod(0o444)
    proc = subprocess.run(
        ["bash", str(CONFIGURE_HOSTS)],
        env={"PATH": "/usr/bin:/bin", "CAUDAL_OS": "linux", "CAUDAL_HOSTS_FILE": str(hosts)},
        capture_output=True,
        text=True,
    )
    hosts.chmod(0o644)
    assert proc.returncode == 1
    assert "sudo" in proc.stderr
