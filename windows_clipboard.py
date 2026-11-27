"""Access the Windows clipboard from an STA Windows PowerShell process."""

from base64 import b64encode
from io import BytesIO
from pathlib import Path
import subprocess
import warnings


def clipboard_command():
    script = Path(__file__).with_name("windows_clipboard.ps1").read_text(encoding="utf-8")
    encoded = b64encode(script.encode("utf-16le")).decode("ascii")
    return ["powershell.exe", "-NoProfile", "-NonInteractive", "-STA", "-EncodedCommand", encoded]


class WindowsClipboard:
    def __init__(self):
        self.command = clipboard_command()

    def request(self, payload):
        return subprocess.run(
            self.command, input=payload, capture_output=True, timeout=8,
            check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout

    def read(self):
        response = self.request(b"R")
        if not response:
            return None
        if response[:1] == b"P":
            return "image/png", response[1:]
        if response[:1] == b"T":
            response[1:].decode("utf-8")
            return "text/plain; charset=utf-8", response[1:]
        raise OSError("Unexpected Windows clipboard response")

    def write(self, mime, data):
        if mime == "text/plain":
            self.request(b"T" + data)
            return
        from PIL import Image

        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(BytesIO(data)) as source:
                    with source.convert("RGBA") as image:
                        png = BytesIO()
                        image.save(png, format="PNG")
        except (OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning) as error:
            raise ValueError("Could not decode the image for the Windows clipboard.") from error
        self.request(b"P" + png.getvalue())
