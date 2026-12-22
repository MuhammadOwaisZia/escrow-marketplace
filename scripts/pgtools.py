"""Finds the PostgreSQL command-line tools (pg_dump, pg_restore, ...) on Windows, macOS and Linux."""
from __future__ import annotations

import glob
import os
import re
import shutil
import sys
from pathlib import Path

from psycopg2.extensions import parse_dsn

ROOT = Path(__file__).resolve().parents[1]


def read_app_dsn() -> str | None:
    """Use the same connection string as the app (app/.streamlit/secrets.toml), if it exists."""
    f = ROOT / "app" / ".streamlit" / "secrets.toml"
    if f.exists():
        m = re.search(r'DATABASE_URL\s*=\s*"([^"]+)"', f.read_text(encoding="utf-8"))
        if m:
            return m.group(1)
    return None


def default_dsn() -> str:
    """Same connection as the app: DATABASE_URL, else app/.streamlit/secrets.toml, else a local default."""
    return os.environ.get("DATABASE_URL") or read_app_dsn() or "postgresql://postgres:postgres@localhost:5432/escrow"


def describe_dsn_source() -> str:
    if os.environ.get("DATABASE_URL"):
        return "the DATABASE_URL environment variable"
    if read_app_dsn():
        return r"app\.streamlit\secrets.toml"
    return "the built-in default (postgres / postgres) - no secrets.toml found"


def safe_dsn(dsn: str) -> str:
    """The connection string with the password hidden, for printing."""
    p = parse_dsn(dsn)
    return f"user {p.get('user', 'postgres')} on {p.get('host', 'localhost')}:{p.get('port', 5432)}, database {p.get('dbname', 'escrow')}"


PG_BIN_FILE = ROOT / ".pg_bin"   # remembers the folder once found (not committed)


def _server_bindir(dsn: str | None) -> list[str]:
    """Ask the running PostgreSQL server where its own programs are (works when it runs on this PC)."""
    if not dsn:
        return []
    try:
        import psycopg2
        with psycopg2.connect(dsn, dbname="postgres", connect_timeout=5) as conn, conn.cursor() as cur:
            cur.execute("SELECT setting FROM pg_config WHERE name = 'BINDIR'")
            row = cur.fetchone()
        conn.close()
        return [row[0]] if row else []
    except Exception:
        return []


def _windows_registry_dirs() -> list[str]:
    """PostgreSQL folders recorded by the Windows installer and by the PostgreSQL service."""
    if sys.platform != "win32":
        return []
    import winreg
    dirs = []
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        # 1. The EnterpriseDB installer: HKLM\SOFTWARE\PostgreSQL\Installations\<id>\Base Directory
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\PostgreSQL\Installations", 0,
                                winreg.KEY_READ | view) as k:
                for i in range(winreg.QueryInfoKey(k)[0]):
                    with winreg.OpenKey(k, winreg.EnumKey(k, i)) as inst:
                        try:
                            dirs.append(str(Path(winreg.QueryValueEx(inst, "Base Directory")[0]) / "bin"))
                        except OSError:
                            pass
        except OSError:
            pass
    # 2. Windows services whose program is pg_ctl.exe (e.g. "postgresql-x64-18")
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services") as k:
            for i in range(winreg.QueryInfoKey(k)[0]):
                name = winreg.EnumKey(k, i)
                if "postgres" not in name.lower() and "pgsql" not in name.lower():
                    continue
                try:
                    with winreg.OpenKey(k, name) as svc:
                        image = winreg.QueryValueEx(svc, "ImagePath")[0]
                except OSError:
                    continue
                m = re.search(r'"?([^"]*?)\\pg_ctl(?:\.exe)?"?', image, re.I)
                if m:
                    dirs.append(m.group(1))
    except OSError:
        pass
    return dirs


def _glob_dirs() -> list[str]:
    patterns = ["/usr/lib/postgresql/*/bin", "/Library/PostgreSQL/*/bin", "/opt/homebrew/opt/postgresql*/bin",
                "/Applications/Postgres.app/Contents/Versions/*/bin"]
    if sys.platform == "win32":
        drives = [f"{d}:" for d in "CDEFGH" if os.path.exists(f"{d}:\\")]
        for d in drives:
            patterns += [d + r"\Program Files\PostgreSQL\*\bin", d + r"\Program Files (x86)\PostgreSQL\*\bin",
                         d + r"\PostgreSQL\*\bin", d + r"\pgsql\bin"]
        home = os.environ.get("USERPROFILE", "")
        patterns += [home + r"\scoop\apps\postgresql\*\bin", r"C:\ProgramData\chocolatey\lib\postgresql*\tools\*\bin"]
    found = []
    for pat in patterns:
        found += glob.glob(pat)
    return found


def _version(d: str) -> int:
    ver = re.findall(r"\d+", d)
    return int(ver[-1]) if ver else 0


def find_tool(name: str, pg_bin: str | None = None, dsn: str | None = None) -> str:
    """Find pg_dump / pg_restore. Order: --pg-bin, remembered folder, PATH, the server itself,
    the Windows registry and service, common install folders, and pgAdmin's own copy last."""
    exe = name + (".exe" if sys.platform == "win32" else "")
    if pg_bin:
        p = Path(pg_bin.strip('"')) / exe
        if p.exists():
            PG_BIN_FILE.write_text(str(p.parent), encoding="utf-8")
            return str(p)
        raise SystemExit(f"{exe} not found in {pg_bin}")
    if PG_BIN_FILE.exists():
        p = Path(PG_BIN_FILE.read_text(encoding="utf-8").strip()) / exe
        if p.exists():
            return str(p)
    found = shutil.which(name)
    if found:
        return found
    for d in _server_bindir(dsn) + _windows_registry_dirs():
        p = Path(d) / exe
        if p.exists():
            PG_BIN_FILE.write_text(str(p.parent), encoding="utf-8")
            return str(p)
    candidates = [(_version(d), str(Path(d) / exe)) for d in _glob_dirs() if (Path(d) / exe).exists()]
    if candidates:
        best = max(candidates)[1]          # newest PostgreSQL version wins
        PG_BIN_FILE.write_text(str(Path(best).parent), encoding="utf-8")
        return best
    if sys.platform == "win32":            # pgAdmin 4 ships its own pg_dump / pg_restore
        for d in glob.glob(r"C:\Program Files\pgAdmin 4\runtime") + glob.glob(
                os.environ.get("LOCALAPPDATA", "") + r"\Programs\pgAdmin 4\runtime"):
            p = Path(d) / exe
            if p.exists():
                print(f"Using pgAdmin's copy of {exe}: {p}")
                return str(p)
    raise SystemExit(
        f"Could not find {exe}.\n"
        "To find your PostgreSQL bin folder: open the Windows 'Services' app, double-click the\n"
        "'postgresql-x64-18' service and look at 'Path to executable' (the folder that holds pg_ctl.exe).\n"
        "Then run once with --pg-bin, e.g.  --pg-bin \"D:\\PostgreSQL\\18\\bin\"   (it is remembered after that).")


def conn_env(dsn: str) -> tuple[list[str], dict]:
    """Connection arguments for pg_dump / pg_restore, with the password passed safely via PGPASSWORD."""
    p = parse_dsn(dsn)
    args = []
    if p.get("host"):
        args += ["-h", p["host"]]
    if p.get("port"):
        args += ["-p", str(p["port"])]
    args += ["-U", p.get("user", "postgres")]
    env = dict(os.environ)
    if p.get("password"):
        env["PGPASSWORD"] = p["password"]
    return args, env


def dbname(dsn: str) -> str:
    return parse_dsn(dsn).get("dbname", "escrow")
