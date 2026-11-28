# Clipboard Link

Send clipboard text and images between a Linux or Windows desktop and any phone, tablet, or computer with a compatible web browser on the same local network. Scan a QR code or open the pairing link, then transfer in either direction.

## Why I built it

When I study with YouTube on Linux, I often want to put a screenshot from the video into my notes on my iPad. Having to open a separate file-sharing app every time interrupted my studying. I built Clipboard Link so I can copy a screenshot on Linux, receive it in Safari, and add it to my notes without installing a separate app on the iPad.

## Get the code

Clone the repository and enter the project folder before running the Ubuntu or Windows setup commands:

```sh
git clone https://github.com/ThPhong20/Side-quest.git
cd Side-quest
```

## Run on Ubuntu

Install the desktop dependencies:

```sh
sudo apt install wl-clipboard libqrencode4
python3 clipboardSync.py --native
```

1. Connect both devices to the same Wi-Fi network, or have the other device join a hotspot hosted by Ubuntu.
2. On Ubuntu, open `http://127.0.0.1:8765/pairing` and scan the QR code or open the pairing link on the other device.
3. Copy text or an image on Ubuntu, then select **Receive from Ubuntu** on the other device. To go the other way, paste text or select **Choose image** in its browser and tap **Send to Ubuntu**.

Without `--native`, the program prints separate browser links for Linux and the other device. Use those pages to send and receive manually. This mode works without `wl-clipboard`.

## Run on Windows

Install Python 3.10 or later with the Windows Python launcher. From the project folder, run:

```bat
py -3 -m pip install -r requirements-windows.txt
start-windows.cmd
```

After installing the dependencies, you can double-click **start-windows.cmd**. It uses Windows PowerShell to read and write the Windows clipboard and opens the QR code in your default browser. If Windows Firewall prompts for access, allow it on a trusted **Private** network. Keep the launcher window open while transferring.

Copy text or an image on Windows, then select **Receive from Windows** on the paired device. Select **Send to Windows** to put text or an image directly on the PC's clipboard. Windows clipboard images are transferred as PNG.

### Start at Windows sign-in

After installing the dependencies, run this once from the project folder:

```bat
py -3 windows_startup.py
```

Clipboard Link starts in the background when you sign in to your Windows account and opens the pairing QR page once the network is ready. Setup applies to your account and needs no administrator access. If you move the project, rerun the command from its new location. If you previously added a shortcut in `shell:startup`, remove it to avoid launching two instances.

To turn automatic startup off:

```bat
py -3 windows_startup.py --disable
```

## Options

- `--open-pairing` opens the pairing page in your default browser when the bridge starts.
- `--watch-wifi` opens the pairing page when the Wi-Fi connection or its IPv4 address changes on Linux. It uses NetworkManager (`nmcli`) and GIO (`gio`).
- `--pairing-file PATH` reuses a token across runs. Create a private file with `(umask 077; python3 -c 'import secrets; print(secrets.token_urlsafe(24))' > pairing-token)`. Keep that file outside anything you publish.
- `--bind ADDRESS` and `--port PORT` select the listening address and port. The defaults are all IPv4 interfaces and port 8765.
- `--cert PATH --key PATH` serve HTTPS with your own certificate. Use the printed pairing URL for HTTPS. Direct image copying requires a browser with Clipboard API support and a trusted HTTPS connection on the receiving device.

Run `python3 clipboardSync.py --help` for all options.

## Transfer limits

Text is limited to 256 KiB. PNG, JPEG, WebP, and GIF images are limited to 10 MiB. Transfers are manual. Use **Save image** when clipboard image access is unavailable. The default HTTP connection sends clipboard contents unencrypted over the local network, so use it on a trusted network.
