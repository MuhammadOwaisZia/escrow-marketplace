"""Switch the app's look between the saved themes.

    python scripts/use_theme.py light
    python scripts/use_theme.py dark

Only the colours change (app/ui.py, app/.streamlit/config.toml, app/assets/logo.svg).
Pages, buttons and the database stay exactly as they are. Restart Streamlit afterwards.
"""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = {
    "ui.py": ROOT / "app" / "ui.py",
    "config.toml": ROOT / "app" / ".streamlit" / "config.toml",
    "logo.svg": ROOT / "app" / "assets" / "logo.svg",
}


def main() -> None:
    themes = sorted(p.name for p in (ROOT / "themes").iterdir() if p.is_dir())
    if len(sys.argv) != 2 or sys.argv[1] not in themes:
        raise SystemExit(f"Usage: python scripts/use_theme.py <{'|'.join(themes)}>")
    src = ROOT / "themes" / sys.argv[1]
    for name, dest in FILES.items():
        shutil.copyfile(src / name, dest)
    print(f"Switched to the {sys.argv[1]} theme. Restart the app: cd app; streamlit run app.py")


if __name__ == "__main__":
    main()
