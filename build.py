import subprocess
import sys
from pathlib import Path


def build():
    root = Path(__file__).resolve().parent
    subprocess.run(["npm.cmd", "run", "build"], cwd=root, check=True)
    subprocess.run([
        sys.executable, "-m", "PyInstaller",
        "--name", "room-corrector",
        "--onedir" if "--onedir" in sys.argv else "--onefile",
        "--windowed",
        "--noupx",
        "--distpath", "dist_pyinstaller",
        "--workpath", "build_pyinstaller",
        "--specpath", "build_pyinstaller",
        "--paths", str(root),
        "--add-data", f"{root / 'dist'};dist",
        str(root / "src_python" / "__main__.py"),
    ], cwd=root, check=True)


if __name__ == "__main__":
    build()
