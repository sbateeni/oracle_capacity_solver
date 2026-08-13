# -*- coding: utf-8 -*-
import subprocess
import sys
import os
import tempfile
import urllib.request
from pathlib import Path

def print_section(title: str, body: str) -> None:
    print(title)
    print("-" * len(title))
    print(body.strip() + "\n")

def run(cmd, **kwargs):
    return subprocess.run(cmd, **kwargs)

def running_in_venv():
    # type: () -> bool
    """pip --user is invalid inside a venv; use per-user install only outside venv."""
    return getattr(sys, "base_prefix", sys.prefix) != sys.prefix

def pip_user_args():
    # type: () -> list
    return [] if running_in_venv() else ["--user"]

def pip_install_packages(*packages):
    # type: (*str) -> None
    cmd = (
        [sys.executable, "-m", "pip", "install"]
        + pip_user_args()
        + ["--upgrade"]
        + list(packages)
    )
    print("Running:", " ".join(cmd))
    r = run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("pip install failed:\n" + (r.stderr or r.stdout or ""))

def ensure_python_version(min_major: int = 3, min_minor: int = 6) -> None:
    if sys.version_info >= (min_major, min_minor):
        print(
            f"Python OK: {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
        )
        return

    print_section(
        "Unsupported Python version",
        f"Need {min_major}.{min_minor}+. Current: {sys.version_info[0]}.{sys.version_info[1]}.\n"
        "Will try a silent install from python.org (may need Administrator).",
    )

    installer_url = "https://www.python.org/ftp/python/3.12.7/python-3.12.7-amd64.exe"
    tmp = Path(tempfile.gettempdir()) / "python-3.12.7-amd64.exe"
    print(f"Downloading installer from:\n{installer_url}")
    urllib.request.urlretrieve(installer_url, tmp)

    args = [
        str(tmp),
        "/quiet",
        "InstallAllUsers=0",
        "PrependPath=1",
        "Include_test=0",
        "SimpleInstall=1",
    ]
    print("Running installer (may take a few minutes)...")
    r = run(args, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("Automatic Python install failed:\n" + (r.stderr or r.stdout or ""))

    print_section(
        "Python install finished",
        "Close this window, open a new PowerShell, and run this script again.",
    )
    sys.exit(0)
