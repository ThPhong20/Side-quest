"""Enable or disable Clipboard Link at Windows sign-in for this account."""

import argparse
from importlib.util import find_spec
from pathlib import Path
import shutil
from subprocess import list2cmdline
import sys

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_NAME = "Clipboard Link"


def startup_command():
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    if not pythonw.is_file():
        raise OSError("Could not find pythonw.exe beside the installed Python interpreter.")
    if find_spec("PIL") is None or find_spec("qrcode") is None:
        raise OSError("Install dependencies with py -3 -m pip install -r requirements-windows.txt")
    if not shutil.which("powershell.exe"):
        raise OSError("Native clipboard access requires Windows PowerShell.")
    bridge = Path(__file__).resolve().with_name("clipboardSync.py")
    command = list2cmdline([str(pythonw), str(bridge), "--native", "--open-pairing"])
    if len(command.encode("utf-16-le")) // 2 > 260:
        raise OSError("Move Clipboard Link to a shorter path and run setup again.")
    return command


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--disable", action="store_true", help="remove Clipboard Link from startup")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("This command must run on the Windows PC.")

    import winreg

    try:
        if args.disable:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                    winreg.DeleteValue(key, APP_NAME)
            except FileNotFoundError:
                pass
            print("Clipboard Link startup is disabled for this Windows account.")
        else:
            command = startup_command()
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, command)
            print("Clipboard Link will start at the next Windows sign-in.")
    except OSError as error:
        parser.exit(1, f"Clipboard Link: {error}\n")


if __name__ == "__main__":
    main()
