# Adds the Command Center shortcuts for this user. Safe to re-run (it replaces them).
#   Start menu + desktop: "Command Center" opens the dashboard (starts the server first if needed).
#   Startup folder: "Command Center server" starts the server at sign-in with no window and no browser.
# Remove: delete those three .lnk files. Run: powershell -NoProfile -ExecutionPolicy Bypass -File tools\install_shortcuts.ps1
# After installing the app from Chrome (the install icon in the address bar at http://127.0.0.1:5000), run this again:
# the Start menu and desktop shortcuts then take the Chrome app's taskbar identity (AppUserModelID), so a pinned
# shortcut and the app's window share one taskbar button, and the pinned icon still starts the server first.
$root = Split-Path -Parent $PSScriptRoot
$pyw  = "C:\Users\Jack.Lightner\AppData\Local\Programs\Python\Python313\pythonw.exe"
$icon = Join-Path $root "web\favicon.ico"
$shell = New-Object -ComObject WScript.Shell

Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class Aumid {
    [StructLayout(LayoutKind.Sequential, Pack = 4)] struct PKEY { public Guid fmtid; public uint pid; }
    [StructLayout(LayoutKind.Explicit, Size = 24)] struct PROPVARIANT { [FieldOffset(0)] public ushort vt; [FieldOffset(8)] public IntPtr p; }
    [ComImport, Guid("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IPropertyStore {
        void GetCount(out uint c); void GetAt(uint i, out PKEY k);
        void GetValue(ref PKEY k, out PROPVARIANT v); void SetValue(ref PKEY k, ref PROPVARIANT v); void Commit();
    }
    [DllImport("shell32.dll", CharSet = CharSet.Unicode, PreserveSig = false)]
    static extern void SHGetPropertyStoreFromParsingName(string path, IntPtr bc, int flags, ref Guid iid, out IPropertyStore store);
    [DllImport("ole32.dll")] static extern int PropVariantClear(ref PROPVARIANT v);
    static PKEY Key() { PKEY k; k.fmtid = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"); k.pid = 5; return k; }   // System.AppUserModel.ID
    static IPropertyStore Open(string path, int flags) {
        Guid iid = typeof(IPropertyStore).GUID; IPropertyStore s;
        SHGetPropertyStoreFromParsingName(path, IntPtr.Zero, flags, ref iid, out s); return s;
    }
    public static string Get(string path) {
        IPropertyStore s = Open(path, 0); PKEY k = Key(); PROPVARIANT v;
        s.GetValue(ref k, out v);
        string id = v.vt == 31 ? Marshal.PtrToStringUni(v.p) : null;   // VT_LPWSTR
        PropVariantClear(ref v); Marshal.ReleaseComObject(s); return id;
    }
    public static void Set(string path, string id) {
        IPropertyStore s = Open(path, 2); PKEY k = Key(); PROPVARIANT v = new PROPVARIANT();   // GPS_READWRITE
        v.vt = 31; v.p = Marshal.StringToCoTaskMemUni(id);
        s.SetValue(ref k, ref v); s.Commit();
        PropVariantClear(ref v); Marshal.ReleaseComObject(s);
    }
}
"@

$chromeApp = Join-Path ([Environment]::GetFolderPath("Programs")) "Chrome Apps\Command Center.lnk"
$appId = $null
if (Test-Path $chromeApp) {
    $appId = [Aumid]::Get($chromeApp)
    if ($appId) { "Chrome app found: the shortcuts share its taskbar button ($appId)" }
    else { "Chrome app found, but its shortcut has no taskbar id; the shortcuts keep their own" }
} else {
    "Chrome app not installed yet: install it from Chrome at http://127.0.0.1:5000, then run this again"
}

function Add-Shortcut($path, $arguments, $description, $taskbarId) {
    $s = $shell.CreateShortcut($path)
    $s.TargetPath = $pyw
    $s.Arguments = $arguments
    $s.WorkingDirectory = $root
    $s.IconLocation = "$icon,0"
    $s.Description = $description
    $s.Save()
    if ($taskbarId) { [Aumid]::Set($path, $taskbarId) }
    "Added $path"
}

$launch = '"' + (Join-Path $root "launch.pyw") + '"'
Add-Shortcut (Join-Path ([Environment]::GetFolderPath("Programs")) "Command Center.lnk") $launch "Open Command Center" $appId
Add-Shortcut (Join-Path ([Environment]::GetFolderPath("Desktop")) "Command Center.lnk") $launch "Open Command Center" $appId
Add-Shortcut (Join-Path ([Environment]::GetFolderPath("Startup")) "Command Center server.lnk") "$launch --no-browser" "Start the Command Center server at sign-in" $null
