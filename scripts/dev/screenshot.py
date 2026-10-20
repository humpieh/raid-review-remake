"""Screenshot an app page: opens a visible window on the URL, captures only that window
(Win32 PrintWindow, works while it's behind other windows), saves a PNG, closes.
Needs the app running. Look at the PNG to review layout/design changes.

    .venv\\Scripts\\python.exe scripts\\dev\\screenshot.py "http://127.0.0.1:47820/bosses?boss=Sszorak" out.png
    (optional 3rd arg: JavaScript to run before the capture, e.g. clicking a tab)
"""
import ctypes, sys, time
import webview

URL, OUT = sys.argv[1], sys.argv[2]
JS = sys.argv[3] if len(sys.argv) > 3 else None
TITLE = "raid-review-screenshot"


def capture_win32(path: str) -> None:
    """PrintWindow via PowerShell/System.Drawing (no extra Python packages needed)."""
    import subprocess
    hwnd = ctypes.windll.user32.FindWindowW(None, TITLE)
    ps = rf"""
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System; using System.Runtime.InteropServices;
public class W {{
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr hdc, uint f);
  [StructLayout(LayoutKind.Sequential)] public struct RECT {{ public int L, T, R, B; }}
}}
"@
$h = [IntPtr]{hwnd}; $r = New-Object W+RECT; [W]::GetWindowRect($h, [ref]$r) | Out-Null
$bmp = New-Object System.Drawing.Bitmap ($r.R - $r.L), ($r.B - $r.T)
$g = [System.Drawing.Graphics]::FromImage($bmp); $hdc = $g.GetHdc()
[W]::PrintWindow($h, $hdc, 2) | Out-Null; $g.ReleaseHdc($hdc); $g.Dispose()
$bmp.Save('{path}', [System.Drawing.Imaging.ImageFormat]::Png); $bmp.Dispose()
"""
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)


def run(w):
    time.sleep(2)
    if JS:
        w.evaluate_js(JS)
        time.sleep(1)
    capture_win32(OUT)
    print("saved", OUT)
    w.destroy()


w = webview.create_window(TITLE, URL, width=1400, height=1000)
webview.start(run, w, private_mode=True)
