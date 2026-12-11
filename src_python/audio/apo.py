import os
from pathlib import Path
import re
import tempfile
import winreg

FILE = "room-corrector-auto.txt"
INCLUDE = f"Include: {FILE}"
HEADER = "# Room Corrector managed profile"
DATA = Path(os.environ["LOCALAPPDATA"]) / "Room Corrector"
SAVED = DATA / FILE


def config_path():
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\EqualizerAPO",
            access=winreg.KEY_READ | winreg.KEY_WOW64_64KEY,
        ) as key:
            path, _ = winreg.QueryValueEx(key, "ConfigPath")
        return Path(path) / "config.txt"
    except OSError:
        return (
            Path(os.environ["ProgramFiles"]) / "EqualizerAPO" / "config" / "config.txt"
        )


def atomic_write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(data)
            file.close()
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def profile(output, results):
    lines = [
        HEADER,
        f"Device: {output['guid']}",
        "Stage: post-mix",
        f"If: inputChannelCount == {output['count']}",
    ]
    for index, result in results.items():
        pairs = "; ".join(
            f"{hz:g} {cut:.1f}"
            for hz, cut in zip(result["frequencies"], result["cuts"])
        )
        lines.extend(
            (
                f"# {output['channels'][index]['name']}",
                f"Channel: {index + 1}",
                f"Preamp: {result['trim']:.1f} dB",
                f"GraphicEQ: {pairs}",
            )
        )
    return "\n".join([*lines, "EndIf:", ""]).encode("utf-8")


def included(config):
    return bool(
        re.search(rb"(?im)^\s*" + re.escape(INCLUDE.encode()) + rb"[ \t]*\r?$", config)
    )


def status():
    root = config_path()
    installed = root.is_file()
    target = root.with_name(FILE)
    linked = installed and included(root.read_bytes())
    configured = linked and target.is_file() and b"\nDevice:" in target.read_bytes()
    if configured:
        message = "Room Corrector profile is linked in Equalizer APO."
    elif installed:
        message = "Equalizer APO is installed. Apply a saved profile to link it."
    else:
        message = "Install Equalizer APO and enable it on your output to apply the saved profile."
    return dict(
        installed=installed,
        configured=configured,
        saved=SAVED.is_file(),
        message=message,
    )


def apply():
    root = config_path()
    if not root.is_file():
        raise RuntimeError("Equalizer APO is required. Your profile is saved locally.")
    if not SAVED.is_file():
        raise RuntimeError("Run a calibration first.")
    current = root.read_bytes()
    target = root.with_name(FILE)
    if target.is_file() and not target.read_bytes().startswith(HEADER.encode()):
        raise RuntimeError(f"The Equalizer APO folder already has a different {FILE}.")
    try:
        atomic_write(target, SAVED.read_bytes())
        if not included(current):
            if root.read_bytes() != current:
                raise RuntimeError("Equalizer APO config changed. Apply again.")
            DATA.mkdir(parents=True, exist_ok=True)
            backup = DATA / "equalizer-apo-config-before-link.txt"
            if not backup.exists():
                atomic_write(backup, current)
            newline = b"\r\n" if b"\r\n" in current else b"\n"
            atomic_write(root, current + newline + INCLUDE.encode() + newline)
    except PermissionError as error:
        raise RuntimeError(
            "Windows denied access to the Equalizer APO config folder. "
            "Run the app from an administrator terminal to apply."
        ) from error


def bypass():
    root = config_path()
    target = root.with_name(FILE)
    if status()["configured"] and target.read_bytes().startswith(HEADER.encode()):
        try:
            atomic_write(target, (HEADER + "\n# Bypassed\n").encode())
        except PermissionError as error:
            raise RuntimeError(
                "Run the app from an administrator terminal to bypass the profile."
            ) from error
