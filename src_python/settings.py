import sys
from pathlib import Path


def entry():
    if "--dev" in sys.argv:
        return "http://localhost:3001"
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    dist = root / "dist" / "index.html"
    if not dist.is_file():
        raise SystemExit(
            "Build the frontend with npm run build, or run npm run dev and pass --dev."
        )
    return str(dist)
