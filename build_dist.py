import os
import sys
import shutil
import subprocess
import zipfile
import hashlib
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DIST_DIR = BASE_DIR / "dist"
BUILD_DIR = BASE_DIR / "build"
APP_DIR = DIST_DIR / "UniversalAlgoTrader"
ZIP_PATH = DIST_DIR / "UniversalAlgoTrader_Portable.zip"

def clean_previous_builds():
    print("[1/5] Cleaning previous builds and zip archive...")
    if ZIP_PATH.is_file():
        ZIP_PATH.unlink()
    if BUILD_DIR.is_dir():
        shutil.rmtree(BUILD_DIR, ignore_errors=True)
    if APP_DIR.is_dir():
        shutil.rmtree(APP_DIR, ignore_errors=True)
    print("      Cleanup complete.")

def run_pyinstaller():
    print("[2/5] Running PyInstaller build (UniversalAlgoTrader.spec)...")
    pyinstaller_exe = BASE_DIR / "venv" / "Scripts" / "pyinstaller.exe"
    if not pyinstaller_exe.exists():
        pyinstaller_exe = "pyinstaller"

    cmd = [str(pyinstaller_exe), "--clean", "--noconfirm", "UniversalAlgoTrader.spec"]
    result = subprocess.run(cmd, cwd=str(BASE_DIR), capture_output=True, text=True)
    if result.returncode != 0:
        print("[ERROR] PyInstaller failed!")
        print(result.stdout[-1500:])
        print(result.stderr[-1500:])
        sys.exit(1)
    print("      PyInstaller compiled successfully.")

def enrich_package():
    print("[3/5] Adding convenience helpers and documentation to bundle...")
    # Add Start batch file
    bat_content = (
        "@echo off\r\n"
        "title Universal Algo-Trader\r\n"
        "cd /d \"%~dp0\"\r\n"
        "start \"\" \"UniversalAlgoTrader.exe\"\r\n"
        "exit\r\n"
    )
    with open(APP_DIR / "Start_UniversalAlgoTrader.bat", "w") as f:
        f.write(bat_content)

    # Add Debug batch file (keeps console open to see any warnings/logs)
    debug_bat = (
        "@echo off\r\n"
        "title Universal Algo-Trader (Console Debug)\r\n"
        "cd /d \"%~dp0\"\r\n"
        "echo Launching Universal Algo-Trader with console output...\r\n"
        "\"UniversalAlgoTrader.exe\"\r\n"
        "pause\r\n"
    )
    with open(APP_DIR / "Debug_UniversalAlgoTrader.bat", "w") as f:
        f.write(debug_bat)

    # Ensure .env is copied if it exists
    if (BASE_DIR / ".env").exists():
        shutil.copy2(BASE_DIR / ".env", APP_DIR / ".env")
    elif (BASE_DIR / ".env.example").exists():
        shutil.copy2(BASE_DIR / ".env.example", APP_DIR / ".env")

    # Ensure data_access/data directory and json defaults are in place
    data_target = APP_DIR / "data_access" / "data"
    data_target.mkdir(parents=True, exist_ok=True)
    src_data = BASE_DIR / "data_access" / "data"
    if src_data.exists():
        for jf in src_data.glob("*.json"):
            shutil.copy2(jf, data_target / jf.name)

    print("      Package enriched with launcher scripts and default settings.")

def smoke_test_binary():
    print("[4/5] Executing smoke test on packaged binary...")
    exe_path = APP_DIR / "UniversalAlgoTrader.exe"
    if not exe_path.exists():
        print(f"[ERROR] Executable not found at {exe_path}!")
        sys.exit(1)

    import time
    p = subprocess.Popen([str(exe_path)], cwd=str(APP_DIR))
    time.sleep(3)
    status = p.poll()
    if status is not None and status != 0:
        print(f"[ERROR] Executable crashed on startup with exit code {status}!")
        sys.exit(1)
    
    # Process is running happily; terminate cleanly
    p.terminate()
    try:
        p.wait(timeout=5)
    except subprocess.TimeoutExpired:
        p.kill()
    print("      Binary smoke test PASSED: UniversalAlgoTrader.exe launched & ran happily!")

def create_zip_archive():
    print("[5/5] Creating portable ZIP archive for easy distribution...")
    if ZIP_PATH.exists():
        ZIP_PATH.unlink()

    total_files = 0
    with zipfile.ZipFile(ZIP_PATH, "w", zipfile.ZIP_DEFLATED) as zipf:
        for root, dirs, files in os.walk(APP_DIR):
            for file in files:
                full_path = Path(root) / file
                rel_path = Path("UniversalAlgoTrader") / full_path.relative_to(APP_DIR)
                zipf.write(full_path, rel_path)
                total_files += 1

    zip_size_mb = ZIP_PATH.stat().st_size / (1024 * 1024)

    # Compute sha256 checksum
    hasher = hashlib.sha256()
    with open(ZIP_PATH, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    checksum = hasher.hexdigest()

    print("\n" + "=" * 70)
    print("[SUCCESS] PORTABLE BUILD COMPLETED SUCCESSFULLY!")
    print("=" * 70)
    print(f"[+] Dist Folder: {APP_DIR}")
    print(f"[+] Zip Archive: {ZIP_PATH}")
    print(f"[+] Package Size: {zip_size_mb:.2f} MB ({total_files} files bundled)")
    print(f"[+] SHA-256:      {checksum}")
    print("=" * 70)

if __name__ == "__main__":
    clean_previous_builds()
    run_pyinstaller()
    enrich_package()
    smoke_test_binary()
    create_zip_archive()
