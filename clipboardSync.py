#!/usr/bin/env python3
"""Pair a Linux or Windows desktop with another device for clipboard transfers."""

import argparse
import ctypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.util import find_spec
from ipaddress import IPv4Address, IPv4Interface
from pathlib import Path
import re
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
from threading import Event, Lock, Thread
import webbrowser

from windows_clipboard import WindowsClipboard

LIMIT = 256 * 1024
IMAGE_LIMIT = 10 * 1024 * 1024
IMAGE_TYPES = ("image/png", "image/jpeg", "image/webp", "image/gif")
TEXT_TYPE = "text/plain; charset=utf-8"
PEERS = {"ubuntu": "device", "device": "ubuntu"}
WINDOWS = sys.platform == "win32"
DESKTOP = "Windows" if WINDOWS else "Ubuntu"


def image_size_alert(size):
    return (
        f"Image is too large ({size:,} bytes). "
        f"The limit is 10 MiB ({IMAGE_LIMIT:,} bytes)."
    ).encode("utf-8")


def pairing_qr(link):
    if WINDOWS:
        import qrcode
        from qrcode.image.svg import SvgPathFillImage

        return qrcode.make(link, image_factory=SvgPathFillImage).to_string()

    class QRCode(ctypes.Structure):
        _fields_ = [("version", ctypes.c_int), ("width", ctypes.c_int),
                    ("data", ctypes.POINTER(ctypes.c_ubyte))]

    library = ctypes.CDLL("libqrencode.so.4")
    encode = library.QRcode_encodeString8bit
    encode.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_int]
    encode.restype = ctypes.POINTER(QRCode)
    library.QRcode_free.argtypes = [ctypes.POINTER(QRCode)]
    library.QRcode_free.restype = None
    code = encode(link.encode("ascii"), 0, 1)
    if not code:
        raise OSError("QR encoding failed")
    try:
        width = code.contents.width
        data = code.contents.data
        modules = [
            f"M{x + 4} {y + 4}h1v1h-1z"
            for y in range(width) for x in range(width) if data[y * width + x] & 1
        ]
    finally:
        library.QRcode_free(code)
    size = width + 8
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" '
        f'shape-rendering="crispEdges"><rect width="{size}" height="{size}" fill="white"/>'
        f'<path d="{" ".join(modules)}" fill="black"/></svg>'
    ).encode("ascii")


class Bridge(ThreadingHTTPServer):
    def __init__(self, address, native, token=None):
        self.token = token if token is not None else secrets.token_urlsafe(24)
        self.native = native
        self.windows_clipboard = WindowsClipboard() if native and WINDOWS else None
        self.inbox = {}
        self.lock = Lock()
        self.page = Path(__file__).with_name("clipboard.html").read_bytes().replace(
            b"__DESKTOP_OS__", DESKTOP.encode("ascii")
        )
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(10)
        super().setup()

    def log_message(self, *_):
        pass

    def reply(self, status, body=b"", content_type=TEXT_TYPE):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; connect-src 'self'; img-src blob:; "
                         "script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def peer(self):
        token = self.headers.get("Authorization", "").encode()
        if not secrets.compare_digest(token, f"Bearer {self.server.token}".encode()):
            self.reply(401, b"Open the pairing link shown on the host computer.")
            return None
        peer = self.path.removeprefix("/clipboard/")
        if self.path != f"/clipboard/{peer}" or (peer not in PEERS and peer != "ipad"):
            self.reply(404)
            return None
        if peer == "ubuntu" and self.server.native:
            self.reply(409, f"{DESKTOP} is using its system clipboard in this session.".encode())
            return None
        return "device" if peer == "ipad" else peer

    def do_GET(self):
        if self.path == "/":
            self.reply(200, self.server.page, "text/html; charset=utf-8")
            return
        if self.path == "/pairing" or self.path.startswith("/pairing-qr/"):
            self.show_pairing()
            return
        peer = self.peer()
        if peer is None:
            return
        if self.server.windows_clipboard:
            try:
                with self.server.lock:
                    payload = self.server.windows_clipboard.read()
            except (OSError, subprocess.SubprocessError, UnicodeError):
                self.reply(503, b"Could not read the Windows clipboard. Try again.")
                return
            if payload is None:
                self.reply(204)
                return
            mime, data = payload
        elif self.server.native:
            try:
                formats = subprocess.run(
                    ["wl-paste", "--list-types"],
                    capture_output=True, timeout=4, check=True,
                ).stdout.decode().splitlines()
                mime = next((item for item in IMAGE_TYPES if item in formats), TEXT_TYPE)
                data = subprocess.run(
                    ["wl-paste", "--no-newline", "--type", "text" if mime == TEXT_TYPE else mime],
                    capture_output=True, timeout=4, check=True,
                ).stdout
                if mime == TEXT_TYPE:
                    data.decode("utf-8")
            except (OSError, subprocess.SubprocessError, UnicodeError):
                self.reply(503, b"Could not read text or a supported image from the Ubuntu clipboard.")
                return
        else:
            with self.server.lock:
                payload = self.server.inbox.get(peer)
            if payload is None:
                self.reply(204)
                return
            mime, data = payload
        if len(data) > (LIMIT if mime == TEXT_TYPE else IMAGE_LIMIT):
            message = b"Clipboard text exceeds 256 KiB." if mime == TEXT_TYPE else image_size_alert(len(data))
            self.reply(413, message)
            return
        self.reply(200, data, mime)

    def show_pairing(self):
        port = self.server.server_port
        hosts = {f"127.0.0.1:{port}"} if port != 80 else {"127.0.0.1", "127.0.0.1:80"}
        if self.client_address[0] != "127.0.0.1" or self.headers.get("Host") not in hosts:
            self.reply(404)
            return
        if self.path == "/pairing":
            address = pairing_address()
            if not address:
                self.reply(503, b"Connect the host computer to the local network first.")
                return
            self.send_response(303)
            self.send_header("Location", f"/#pair/{address}/{self.server.token}")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if not secrets.compare_digest(
            self.headers.get("Authorization", "").encode(), f"Bearer {self.server.token}".encode()
        ):
            self.reply(401)
            return
        try:
            address = IPv4Address(self.path.removeprefix("/pairing-qr/"))
            with self.server.lock:
                qr = pairing_qr(f"http://{address}:{port}/#device/{self.server.token}")
        except ValueError:
            self.reply(400)
        except OSError:
            self.reply(503)
        else:
            self.reply(200, qr, "image/svg+xml")

    def do_POST(self):
        peer = self.peer()
        if peer is None:
            return
        mime = self.headers.get_content_type()
        is_text = mime == "text/plain"
        if not is_text and mime not in IMAGE_TYPES:
            self.reply(415, b"Choose a PNG, JPEG, WebP or GIF image.")
            return
        try:
            size = int(self.headers.get("Content-Length", ""))
        except ValueError:
            self.reply(411)
            return
        if size < 0:
            self.reply(400, b"Invalid clipboard transfer size.")
            return
        if size > (LIMIT if is_text else IMAGE_LIMIT):
            message = b"Clipboard text exceeds 256 KiB." if is_text else image_size_alert(size)
            self.reply(413, message)
            return
        data = self.rfile.read(size)
        if len(data) != size or (not is_text and not data):
            self.reply(400, b"Incomplete clipboard transfer.")
            return
        try:
            if is_text:
                data.decode("utf-8")
        except UnicodeError:
            self.reply(400, b"Clipboard text must be UTF-8.")
            return
        with self.server.lock:
            if self.server.native:
                try:
                    if self.server.windows_clipboard:
                        self.server.windows_clipboard.write(mime, data)
                    else:
                        subprocess.run(
                            ["wl-copy", "--type", TEXT_TYPE.replace(" ", "") if is_text else mime],
                            input=data, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            timeout=4, check=True,
                        )
                except ValueError as error:
                    self.reply(400, str(error).encode("utf-8"))
                    return
                except (OSError, subprocess.SubprocessError):
                    self.reply(503, f"Could not write to the {DESKTOP} clipboard.".encode())
                    return
            else:
                self.server.inbox[PEERS[peer]] = (TEXT_TYPE if is_text else mime, data)
        self.reply(204)


def local_address():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))
            return probe.getsockname()[0]
        except OSError:
            return None


def wifi_connection():
    def nmcli(*args):
        return subprocess.run(
            ["nmcli", *args], capture_output=True, text=True, timeout=3, check=True,
        ).stdout.splitlines()

    try:
        active = nmcli("-t", "-f", "UUID,TYPE,DEVICE", "connection", "show", "--active")
        for entry in active:
            profile, kind, device = entry.split(":", 2)
            if kind == "802-11-wireless" and device:
                for address in nmcli("-g", "IP4.ADDRESS", "device", "show", device):
                    ip = IPv4Interface(address).ip
                    if not (ip.is_link_local or ip.is_loopback or ip.is_unspecified):
                        return profile, str(ip)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return None


def pairing_address():
    wifi = None if WINDOWS else wifi_connection()
    address = wifi[1] if wifi else local_address()
    if address:
        ip = IPv4Address(address)
        if not (ip.is_loopback or ip.is_link_local or ip.is_unspecified):
            return address
    return None


def open_startup_pairing(port, stopped):
    # At desktop sign-in, the session can start before Wi-Fi gets an address.
    page = f"http://127.0.0.1:{port}/pairing"
    gio = None if WINDOWS else shutil.which("gio")
    reported_failure = False
    while not stopped.wait(3):
        if pairing_address() is None:
            continue
        try:
            if gio:
                subprocess.run([gio, "open", page], timeout=10, check=True)
            elif not webbrowser.open(page):
                raise OSError("No default browser accepted the pairing page")
        except (OSError, subprocess.SubprocessError):
            if not reported_failure:
                print("Clipboard Link could not open the startup pairing page. Retrying.", file=sys.stderr)
                reported_failure = True
        else:
            print("Clipboard Link handed the startup pairing page to the default browser.", file=sys.stderr)
            return


def watch_wifi(bridge, stopped):
    previous = None
    while not stopped.is_set():
        current = wifi_connection()
        if current is not None:
            if previous is not None and current != previous:
                _, address = current
                page = f"http://127.0.0.1:{bridge.server_port}/#pair/{address}/{bridge.token}"
                try:
                    subprocess.run(["gio", "open", page], timeout=10, check=True)
                except (OSError, subprocess.SubprocessError):
                    print("Clipboard Link could not open the default browser.", file=sys.stderr)
            previous = current
        stopped.wait(5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default="0.0.0.0", help="IPv4 address to listen on")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--native", action="store_true", help="use the Windows or Wayland system clipboard")
    parser.add_argument("--open-pairing", action="store_true", help="show the pairing page at launch")
    parser.add_argument("--pairing-file", type=Path, help="read a persistent pairing token from this file")
    parser.add_argument("--watch-wifi", action="store_true", help="open the device pairing page when Wi-Fi changes")
    parser.add_argument("--cert", help="PEM certificate for HTTPS")
    parser.add_argument("--key", help="PEM private key for HTTPS")
    args = parser.parse_args()
    if bool(args.cert) != bool(args.key):
        parser.error("--cert and --key must be supplied together")
    if args.open_pairing and (args.bind != "0.0.0.0" or args.cert):
        parser.error("--open-pairing requires an HTTP bridge listening on all IPv4 addresses")
    if args.watch_wifi and (args.bind != "0.0.0.0" or args.cert):
        parser.error("--watch-wifi requires an HTTP bridge listening on all IPv4 addresses")
    if args.watch_wifi and not all(shutil.which(name) for name in ("nmcli", "gio")):
        parser.error("--watch-wifi requires nmcli and gio")
    if WINDOWS and (find_spec("qrcode") is None or args.native and find_spec("PIL") is None):
        parser.error("install Windows dependencies with py -3 -m pip install -r requirements-windows.txt")
    if args.native and WINDOWS and not shutil.which("powershell.exe"):
        parser.error("--native requires Windows PowerShell")
    if args.native and not WINDOWS and not all(shutil.which(name) for name in ("wl-paste", "wl-copy")):
        parser.error("--native requires wl-clipboard. Install it with sudo apt install wl-clipboard.")
    try:
        token = args.pairing_file.read_text(encoding="ascii").strip() if args.pairing_file else None
        if token is not None and not re.fullmatch(r"[A-Za-z0-9_-]{32}", token):
            parser.error("--pairing-file must contain a 32-character URL-safe token")
        with Bridge((args.bind, args.port), args.native, token) as bridge:
            scheme = "http"
            if args.cert:
                context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                context.load_cert_chain(args.cert, args.key)
                bridge.socket = context.wrap_socket(bridge.socket, server_side=True)
                scheme = "https"
            port = bridge.server_port
            address = args.bind if args.bind != "0.0.0.0" else local_address()
            if not args.native:
                desktop = "127.0.0.1" if scheme == "http" and args.bind == "0.0.0.0" else address
                print(f"{DESKTOP}: {scheme}://{desktop or 'HOST-IP'}:{port}/#ubuntu/{bridge.token}", flush=True)
            print(f"Device: {scheme}://{address or 'HOST-IP'}:{port}/#device/{bridge.token}", flush=True)
            if scheme == "http":
                print("HTTP sends clipboard content unencrypted. Use a trusted network.", flush=True)
            print("Press Ctrl+C to stop.", flush=True)
            stopped = Event()
            if args.open_pairing:
                Thread(target=open_startup_pairing, args=(port, stopped), daemon=True).start()
            if args.watch_wifi:
                Thread(target=watch_wifi, args=(bridge, stopped), daemon=True).start()
            try:
                bridge.serve_forever()
            finally:
                stopped.set()
    except KeyboardInterrupt:
        pass
    except (OSError, UnicodeError) as error:
        parser.exit(1, f"Clipboard Link: {error}\n")


if __name__ == "__main__":
    main()
