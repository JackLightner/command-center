"""Opens Command Center: starts the server in the background if it isn't running yet, then opens the app window.

    pythonw launch.pyw                 the Command Center shortcut (Start menu / desktop)
    pythonw launch.pyw --no-browser    at sign-in: just start the server

No window anywhere: the server runs under pythonw. Its log is logs/server.log (previous run: server.old.log),
startup + errors only. Stop it with stop.bat. PORT picks another port (default 5000).
Python starts once here and once for the server; dependencies are installed only if the server can't start.
The window: Chrome's installed Command Center app (its Start menu shortcut, made when you install it from Chrome's
address bar), else a Chrome app window, else the default browser. tools/install_shortcuts.ps1 gives this launcher's
shortcuts that app's taskbar identity, so the pinned icon and the window are one taskbar button.
"""
import os
import socket
import subprocess
import sys
import time
import webbrowser

ROOT = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("PORT", 5000))
URL = f"http://127.0.0.1:{PORT}"
CHROME_APP = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Chrome Apps",
                          "Command Center.lnk")
CHROME = (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
          r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
          os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Google\Chrome\Application\chrome.exe"))
LOGS = os.path.join(ROOT, "logs")
LOG = os.path.join(LOGS, "server.log")
WAIT = 30          # seconds to wait for the server to answer
PYW = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
if not os.path.exists(PYW):
    PYW = sys.executable


def up():
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=0.3):
            return True
    except OSError:
        return False


def start_server():
    os.makedirs(LOGS, exist_ok=True)
    try:
        os.replace(LOG, os.path.join(LOGS, "server.old.log"))
    except OSError:
        pass       # no log yet, or another server still has it open
    log = open(LOG, "a", encoding="utf-8")
    log.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] starting\n")
    log.flush()
    return subprocess.Popen(
        [PYW, "-u", os.path.join(ROOT, "app", "api.py")], cwd=ROOT,
        env=dict(os.environ, DASHBOARD_QUIET="1"),
        stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
        creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)


def wait_for(proc):
    """True once the server answers; False if it exited or never answered."""
    end = time.monotonic() + WAIT
    while time.monotonic() < end:
        if up():
            return True
        if proc.poll() is not None:
            return up()      # another launcher may have started it a moment earlier
        time.sleep(0.2)
    return False


def deps_missing():
    return subprocess.run([PYW, "-c", "import flask, mcp"], capture_output=True).returncode != 0


def install_deps():
    with open(LOG, "a", encoding="utf-8") as log:
        subprocess.run([PYW, "-m", "pip", "install", "--user", "flask", "mcp<2"],
                       stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)


def fail():
    import ctypes
    ctypes.windll.user32.MessageBoxW(
        None, f"The dashboard server didn't start.\n\nSee {LOG}", "Command Center", 0x10)
    sys.exit(1)


def open_window():
    if PORT == 5000 and os.path.exists(CHROME_APP):     # the app was installed from port 5000
        os.startfile(CHROME_APP)        # its manifest brings back a window that's already open
        return
    chrome = next((p for p in CHROME if os.path.exists(p)), None)
    if chrome:
        subprocess.Popen([chrome, f"--app={URL}"], creationflags=subprocess.DETACHED_PROCESS)
    else:
        webbrowser.open(URL)


def main():
    if not up():
        if not wait_for(start_server()):
            if not deps_missing():
                fail()
            install_deps()
            if not wait_for(start_server()):
                fail()
    if "--no-browser" not in sys.argv and not os.environ.get("NOBROWSER"):
        open_window()


if __name__ == "__main__":
    main()
