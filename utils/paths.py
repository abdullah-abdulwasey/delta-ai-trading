import sys
import os
from pathlib import Path

def get_base_dir() -> Path:
    """
    Returns the application root directory.
    When running as a packaged PyInstaller executable (frozen), returns the
    folder containing the .exe. Otherwise returns the repository root.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent

def get_data_dir() -> Path:
    """Returns the writable data directory (data_access/data), creating it if necessary."""
    d = get_base_dir() / "data_access" / "data"
    d.mkdir(parents=True, exist_ok=True)
    return d
