"""Turn a page of this app into a PDF with the browser already on the machine (no SQL, no installs).

    render(url) -> PDF bytes

Microsoft Edge (or Chrome) runs headless with its own throwaway profile and prints `url` to a file. The page
sets its own paper size with CSS (@page), so the Growth Update comes out as one tall page that looks like the
screen. DASHBOARD_BROWSER picks a browser explicitly. Raises PdfError when no browser is found or it fails,
so the page can fall back to the print dialog.
"""
import os
import shutil
import subprocess
import tempfile

TIMEOUT = 60                 # seconds for the browser to load, wait for the page's data and print
WAIT_MS = 8000               # virtual time the page gets to draw (it doesn't run down while data is loading)
CANDIDATES = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
)


class PdfError(RuntimeError):
    """No PDF: no browser, or it failed or took too long."""


def find_browser():
    """The browser to print with: DASHBOARD_BROWSER, else Edge, else Chrome, else None."""
    env = os.environ.get("DASHBOARD_BROWSER")
    if env:
        return env if os.path.exists(env) else None
    local = os.environ.get("LOCALAPPDATA", "")
    for p in CANDIDATES + (os.path.join(local, r"Google\Chrome\Application\chrome.exe"),):
        if p and os.path.exists(p):
            return p
    return shutil.which("msedge") or shutil.which("chrome")


def command(browser, url, out, profile):
    """The browser's command line (kept separate so tests can check it without starting a browser)."""
    return [browser, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
            "--disable-extensions", "--disable-sync", "--hide-scrollbars", "--mute-audio",
            "--run-all-compositor-stages-before-draw", f"--virtual-time-budget={WAIT_MS}",
            "--window-size=1280,2400",    # the page's own width, so it lays out (and measures its height) as on screen
            f"--user-data-dir={profile}", "--no-pdf-header-footer", f"--print-to-pdf={out}", url]


def render(url, timeout=TIMEOUT):
    """Print `url` to PDF and return the bytes."""
    browser = find_browser()
    if not browser:
        raise PdfError("no Edge or Chrome found to make the PDF")
    work = tempfile.mkdtemp(prefix="gu-pdf-")
    out = os.path.join(work, "page.pdf")
    try:
        try:
            subprocess.run(command(browser, url, out, os.path.join(work, "profile")), stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired:
            raise PdfError("the browser took too long to make the PDF")
        except OSError as e:
            raise PdfError(f"couldn't start the browser: {e}")
        if not os.path.exists(out) or os.path.getsize(out) < 1000:
            raise PdfError("the browser didn't produce a PDF")
        with open(out, "rb") as f:
            data = f.read()
        if not data.startswith(b"%PDF"):
            raise PdfError("the browser didn't produce a PDF")
        return data
    finally:
        shutil.rmtree(work, ignore_errors=True)


def filename(person, label):
    """'Growth Update – Jack – Oct 19–23.pdf' (characters Windows refuses are dropped)."""
    parts = ["Growth Update"] + [p for p in (person, (label or "").replace(" – ", "–")) if p]
    name = " – ".join(parts) + ".pdf"
    return "".join(ch for ch in name if ch not in '<>:"/\\|?*')


def note_filename(title):
    """'Weekly notes.pdf' for a Notebook page (characters Windows refuses are dropped; untitled pages say so)."""
    name = "".join(ch for ch in (title or "").strip() if ch not in '<>:"/\\|?*' and ch >= " ").strip(" .")
    return (name[:120].strip(" .") or "Untitled") + ".pdf"
