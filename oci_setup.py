# -*- coding: utf-8 -*-
import os
import shutil
import sys
from pathlib import Path
from typing import Optional, Tuple
from utils import run, pip_install_packages, print_section

def which_oci_cli():
    """Return path to oci executable if found."""
    p = shutil.which("oci")
    if p:
        return p
    user_base = Path(os.environ.get("APPDATA", "")) / "Python"
    ver = f"Python{sys.version_info.major}{sys.version_info.minor}"
    candidates = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Python" / ver / "Scripts" / "oci.exe",
        Path(os.environ.get("APPDATA", "")) / "Python" / ver / "Scripts" / "oci.exe",
        Path(os.environ.get("USERPROFILE", "")) / "AppData" / "Roaming" / "Python" / ver / "Scripts" / "oci.exe",
    ]
    for c in candidates:
        if c.is_file():
            return str(c)
    return None

def ensure_oci_cli(try_install: bool = False) -> None:
    if which_oci_cli():
        print("OCI CLI already on PATH.")
        return
    if not try_install:
        print("oci not found; skipping optional oci-cli install.")
        print("The script only needs the 'oci' Python package.")
        return
    print("oci not found; trying optional oci-cli install...")
    try:
        pip_install_packages("oci-cli")
    except RuntimeError as exc:
        print_section(
            "Skipping oci-cli",
            "Install failed. The script only needs the oci package; the oci.exe CLI is not required.\n"
            "Error summary:\n" + str(exc)[:800],
        )
        return

def public_pem_for_oracle_api(private_path):
    private_path = Path(private_path).resolve()
    ssh_keygen = shutil.which("ssh-keygen")
    if ssh_keygen:
        r = run([ssh_keygen, "-f", str(private_path), "-e", "-m", "PEM"], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout and "BEGIN" in r.stdout:
            return r.stdout.strip()
    openssl = shutil.which("openssl")
    if openssl:
        r = run([openssl, "rsa", "-in", str(private_path), "-pubout"], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout and "BEGIN" in r.stdout:
            return r.stdout.strip()
    candidates = [private_path.with_name(private_path.name + ".pub"), private_path.with_suffix(".pub")]
    for cand in candidates:
        if cand.is_file():
            txt = cand.read_text(encoding="utf-8", errors="replace").strip()
            if "BEGIN" in txt:
                return txt
    raise RuntimeError("Could not derive PEM public key.")

def get_oci_dir() -> Path:
    root = Path(os.environ.get("USERPROFILE", str(Path.home())))
    d = root / ".oci"
    d.mkdir(parents=True, exist_ok=True)
    return d

def generate_rsa_keypair(oci_dir: Path) -> Tuple[Path, Path]:
    key_private = oci_dir / "oci_api_key"
    key_public = oci_dir / "oci_api_key.pub"
    if key_private.exists() and key_public.exists():
        print("Key files already exist.")
        return key_private, key_public

    ssh_keygen = shutil.which("ssh-keygen")
    if ssh_keygen:
        run([ssh_keygen, "-t", "rsa", "-b", "2048", "-m", "PEM", "-N", "", "-f", str(key_private)], check=True)
    else:
        openssl = shutil.which("openssl")
        if openssl:
            run([openssl, "genrsa", "-out", str(key_private), "2048"], check=True)
            run([openssl, "rsa", "-in", str(key_private), "-pubout", "-out", str(key_public)], check=True)
        else:
            print("ssh-keygen/openssl not found; installing cryptography...")
            pip_install_packages("cryptography")
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric import rsa
            from cryptography.hazmat.backends import default_backend
            key = rsa.generate_private_key(public_exponent=65537, key_size=2048, backend=default_backend())
            priv_pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption())
            pub_pem = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
            key_private.write_bytes(priv_pem)
            key_public.write_bytes(pub_pem)

    if not key_private.exists() or not key_public.exists():
        raise RuntimeError("Failed to create key files.")
    try:
        os.chmod(key_private, 0o600)
    except OSError:
        pass
    return key_private, key_public

def write_oci_config(oci_dir: Path, key_private: Path, user_ocid: str, fingerprint: str, tenancy_ocid: str, region: str) -> Path:
    key_path_oci = str(key_private).replace("\\", "\\\\")
    lines = [
        "[DEFAULT]",
        f"user={user_ocid.strip()}",
        f"fingerprint={fingerprint.strip()}",
        f"tenancy={tenancy_ocid.strip()}",
        f"region={region.strip()}",
        f"key_file={key_path_oci}",
        "",
    ]
    cfg = oci_dir / "config"
    cfg.write_text("\n".join(lines), encoding="utf-8")
    try:
        import oci as oci_mod
        oci_mod.config.validate_config(oci_mod.config.from_file(str(cfg), "DEFAULT"))
        print("OCI config validated successfully.")
    except Exception as exc:
        print(f"Warning: could not validate config automatically: {exc}")
    return cfg
