"""
AirPods Windows Fix
===================
Fixes persistent Bluetooth disconnection issues with AirPods (and other
Apple Bluetooth headphones) on Windows by:

  - Disabling Power Management on all Bluetooth device nodes (including
    SWD\\MMDEVAPI AudioEndpoint paths that standard tools miss)
  - Disabling the HFP Hands-Free profile that triggers disconnect cascades
  - Disabling Intel Smart Sound Bluetooth Audio (known conflict source)
  - Setting DisableAbsoluteVolume to prevent profile-switching disconnects
  - Disabling Audio Exclusive Mode on all render devices
  - Ensuring all Bluetooth services are set to Automatic

Usage:
  python airpods_fix.py                    # interactive mode (recommended)
  python airpods_fix.py --diagnose         # diagnose only
  python airpods_fix.py --fix              # apply fix (requires Admin)
  python airpods_fix.py --run              # start watcher
  python airpods_fix.py --fix --run        # fix + watcher (requires Admin)
  python airpods_fix.py --device "AirPods Pro"  # skip device selection
"""

import argparse
import ctypes
import json
import logging
import os
import subprocess
import sys
import threading
import time

# ──────────────────────────────────────────────────────────────────────────────
# Logging
# ──────────────────────────────────────────────────────────────────────────────
LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "airpods_fix.log")

logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(LOG_PATH, encoding="utf-8", mode="a"),
    ],
)
log = logging.getLogger("AirPodsFix")


# ──────────────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────────────
def ps(script: str, timeout: int = 30) -> str:
    """Run a PowerShell snippet and return stdout (UTF-8, errors tolerated)."""
    wrapped = (
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8\n"
        "$ErrorActionPreference = 'SilentlyContinue'\n"
        + script
    )
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive",
             "-ExecutionPolicy", "Bypass", "-Command", wrapped],
            capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
        return r.stdout.strip()
    except subprocess.TimeoutExpired:
        return "TIMEOUT"
    except Exception as e:
        return f"ERROR:{e}"


def is_admin() -> bool:
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False


def relaunch_as_admin():
    """Re-launch the current script with admin privileges."""
    script = os.path.abspath(__file__)
    params = " ".join(f'"{a}"' for a in sys.argv[1:])
    ctypes.windll.shell32.ShellExecuteW(
        None, "runas", sys.executable, f'"{script}" {params}', None, 1
    )


# ──────────────────────────────────────────────────────────────────────────────
# Device selection
# ──────────────────────────────────────────────────────────────────────────────
def discover_bluetooth_audio_devices() -> list[str]:
    """
    Returns a deduplicated list of Bluetooth audio device name fragments
    currently visible to Windows (paired or connected).
    """
    out = ps("""
$seen = @{}
$results = @()

# AudioEndpoint devices (most reliable – always present when paired)
Get-PnpDevice -Class AudioEndpoint -EA SilentlyContinue |
  Where-Object { $_.InstanceId -like 'SWD\\MMDEVAPI*' -and $_.Status -eq 'OK' } |
  ForEach-Object {
      # Strip common suffixes so we get the base device name
      $name = $_.FriendlyName `
          -replace ' Headphones$','' `
          -replace ' Headset$',''    `
          -replace ' Hands-Free$','' `
          -replace ' Audio$',''
      if (-not $seen[$name]) {
          $seen[$name] = $true
          $results += $name
      }
  }

# Also scan BTHENUM for paired-but-not-connected devices
Get-PnpDevice -Class Bluetooth -EA SilentlyContinue |
  Where-Object { $_.InstanceId -like 'BTHENUM\\DEV_*' } |
  ForEach-Object {
      $name = $_.FriendlyName
      if ($name -and -not $seen[$name]) {
          $seen[$name] = $true
          $results += $name
      }
  }

$results | Sort-Object | ForEach-Object { Write-Output $_ }
""", timeout=15)

    devices = [line.strip() for line in out.splitlines() if line.strip()]
    return devices


def select_device_interactive() -> str:
    """
    Discovers Bluetooth audio devices and lets the user pick one,
    or enter a custom name. Returns the chosen search filter string.
    """
    print()
    print("  Scanning for Bluetooth audio devices ...")
    devices = discover_bluetooth_audio_devices()

    print()
    if devices:
        print("  Detected Bluetooth devices:")
        for i, name in enumerate(devices, 1):
            print(f"    [{i}] {name}")
        print(f"    [{len(devices) + 1}] Enter a custom name")
        print()

        while True:
            try:
                choice = input(f"  Select device [1-{len(devices) + 1}]: ").strip()
                idx = int(choice)
                if 1 <= idx <= len(devices):
                    chosen = devices[idx - 1]
                    # Use first two meaningful words as filter so partial
                    # names (e.g. "AirPods Pro") match all related profiles
                    words = chosen.split()
                    filter_str = " ".join(words[:3]) if len(words) >= 3 else chosen
                    log.info(f"  Selected device filter: '{filter_str}'")
                    return filter_str
                elif idx == len(devices) + 1:
                    break
                else:
                    print("  Invalid choice, try again.")
            except (ValueError, EOFError):
                break
    else:
        print("  No Bluetooth audio devices found automatically.")
        print("  Make sure your headphones are paired (they don't need to be")
        print("  connected right now).")
        print()

    # Manual entry fallback
    while True:
        custom = input("  Enter device name (or part of it): ").strip()
        if custom:
            log.info(f"  Custom device filter: '{custom}'")
            return custom
        print("  Please enter a non-empty name.")


# ──────────────────────────────────────────────────────────────────────────────
# Diagnose
# ──────────────────────────────────────────────────────────────────────────────
def run_diagnose(device_filter: str):
    log.info("")
    log.info("=" * 64)
    log.info("  DIAGNOSE")
    log.info("=" * 64)

    # [1] Matching PnP devices
    log.info("")
    log.info(f"-- [1] PnP devices matching '{device_filter}' --")
    out = ps(f"""
Get-PnpDevice | Where-Object {{ $_.FriendlyName -like '*{device_filter}*' }} |
  Sort-Object Class, FriendlyName |
  Format-Table -AutoSize FriendlyName, Status, Class, InstanceId |
  Out-String -Width 250
""")
    found = False
    for line in out.splitlines():
        if line.strip():
            log.info(f"  {line}")
            if device_filter.lower() in line.lower():
                found = True
    if not found:
        log.warning(f"  !! No devices found for filter '{device_filter}'.")
        log.warning("     Run without arguments to pick a device interactively.")

    # [2] Audio endpoints
    log.info("")
    log.info("-- [2] Audio endpoints (all playback) --")
    out = ps("""
Get-PnpDevice -Class AudioEndpoint |
  Format-Table -AutoSize FriendlyName, Status, InstanceId |
  Out-String -Width 250
""")
    for line in out.splitlines():
        if line.strip():
            log.info(f"  {line}")

    # [3] HFP profiles
    log.info("")
    log.info("-- [3] HFP Hands-Free profiles (common cascade trigger) --")
    out = ps(f"""
Get-PnpDevice | Where-Object {{
    ($_.InstanceId -like '*111E*' -or $_.InstanceId -like '*111F*' -or
     $_.FriendlyName -like '*Hands-Free*') -and
    $_.FriendlyName -like '*{device_filter}*'
}} | Format-Table -AutoSize FriendlyName, Status, Class, InstanceId |
  Out-String -Width 250
""")
    for line in out.splitlines():
        if line.strip():
            log.info(f"  [HFP] {line}")

    # [4] Power management flags
    log.info("")
    log.info(f"-- [4] Power management flags for '{device_filter}' --")
    out = ps(f"""
Get-PnpDevice | Where-Object {{ $_.FriendlyName -like '*{device_filter}*' }} |
ForEach-Object {{
    $dp  = "HKLM:\\SYSTEM\\CurrentControlSet\\Enum\\$($_.InstanceId)\\Device Parameters"
    $epm = (Get-ItemProperty $dp 'EnhancedPowerManagementEnabled' -EA SilentlyContinue).EnhancedPowerManagementEnabled
    $sse = (Get-ItemProperty $dp 'SelectiveSuspendEnabled'        -EA SilentlyContinue).SelectiveSuspendEnabled
    $die = (Get-ItemProperty $dp 'DeviceIdleEnabled'              -EA SilentlyContinue).DeviceIdleEnabled
    $dpx = Test-Path $dp
    Write-Output "Name  : $($_.FriendlyName)"
    Write-Output "Class : $($_.Class)  Status=$($_.Status)"
    Write-Output "Flags : EPM=$epm  SSE=$sse  DIE=$die  (DPExists=$dpx)"
    Write-Output "---"
}}
""")
    for line in out.splitlines():
        if line.strip():
            bad = "EPM=1" in line or ("EPM=" in line and "EPM=0" not in line and "EPM= " not in line and "EPM=$" not in line)
            log.info(f"  {'[!!]' if bad else '    '} {line}")

    # [5] Intel SST
    log.info("")
    log.info("-- [5] Intel Smart Sound Bluetooth Audio (conflict source) --")
    out = ps(r"""
Get-PnpDevice | Where-Object {
    $_.FriendlyName -like '*Intel*Smart Sound*Bluetooth*' -or
    ($_.FriendlyName -like '*Intel*' -and $_.FriendlyName -like '*Bluetooth*Audio*')
} | Format-Table -AutoSize FriendlyName, Status | Out-String -Width 250
""")
    if out.strip():
        for line in out.splitlines():
            if line.strip():
                log.info(f"  [!!] {line}")
        log.info("  Intel SST BT-Audio found – this competes with the Windows BT stack.")
    else:
        log.info("  Not found – no problem here.")

    # [6] Services
    log.info("")
    log.info("-- [6] Bluetooth services --")
    out = ps(r"""
@('BTAGService','BthAvctpSvc','bthserv','AudioEndpointBuilder','Audiosrv') |
ForEach-Object {
    $s = Get-Service $_ -EA SilentlyContinue
    if ($s) {
        Write-Output "$($s.Name.PadRight(24)) $($s.Status.ToString().PadRight(12)) $($s.StartType)"
    }
}
""")
    for line in out.splitlines():
        if line.strip():
            ok = "Running" in line and "Automatic" in line
            log.info(f"  [{'OK' if ok else '!!'}] {line}")

    # [7] Key registry values
    log.info("")
    log.info("-- [7] Key registry values --")
    out = ps(r"""
$p = 'HKLM:\SYSTEM\CurrentControlSet\Control\Bluetooth\Audio\AVRCP\CT'
$v = if (Test-Path $p) { (Get-ItemProperty $p 'DisableAbsoluteVolume' -EA SilentlyContinue).DisableAbsoluteVolume } else { 'MISSING' }
Write-Output "DisableAbsoluteVolume    = $v  (should be 1)"

$p2 = 'HKLM:\SYSTEM\CurrentControlSet\Services\BthA2dp'
$v2 = if (Test-Path $p2) { (Get-ItemProperty $p2 'DisableSelectiveSuspend' -EA SilentlyContinue).DisableSelectiveSuspend } else { 'MISSING' }
Write-Output "BthA2dp\DisableSelectiveSuspend = $v2  (should be 1)"
""")
    for line in out.splitlines():
        if line.strip():
            ok = "= 1" in line
            log.info(f"  [{'OK' if ok else '!!'}] {line}")

    log.info("")
    log.info("=" * 64)
    log.info(f"  Diagnose complete.  Full log: {LOG_PATH}")
    log.info("=" * 64)


# ──────────────────────────────────────────────────────────────────────────────
# System fix
# ──────────────────────────────────────────────────────────────────────────────
def apply_fix(device_filter: str):
    if not is_admin():
        log.error("ERROR: Administrator privileges required.")
        log.error("Re-run this script as Administrator, or use --fix without --run")
        log.error("and Windows will prompt for elevation automatically.")
        return False

    log.info("")
    log.info("=" * 64)
    log.info("  APPLYING SYSTEM FIX")
    log.info("=" * 64)

    # Fix A – Power management flags across all BT registry roots
    log.info("")
    log.info("[A] Disabling power management on all BT device nodes ...")
    result = ps(r"""
$total = 0
$roots = @(
    'HKLM:\SYSTEM\CurrentControlSet\Enum\BTHENUM',
    'HKLM:\SYSTEM\CurrentControlSet\Enum\BTH',
    'HKLM:\SYSTEM\CurrentControlSet\Enum\BTHLE',
    'HKLM:\SYSTEM\CurrentControlSet\Enum\BTHLEDEVICE',
    'HKLM:\SYSTEM\CurrentControlSet\Enum\SWD\MMDEVAPI'
)
$flags = @{
    'EnhancedPowerManagementEnabled' = 0
    'SelectiveSuspendEnabled'        = 0
    'DeviceIdleEnabled'              = 0
    'AllowIdleIrpInD3'               = 0
    'WaitWakeEnabled'                = 0
}
foreach ($root in $roots) {
    if (-not (Test-Path $root)) { continue }
    Get-ChildItem $root -Recurse -Depth 3 -EA SilentlyContinue |
      Where-Object { $_.PSChildName -eq 'Device Parameters' } |
      ForEach-Object {
          foreach ($k in $flags.GetEnumerator()) {
              Set-ItemProperty $_.PSPath -Name $k.Key -Value $k.Value `
                  -Type DWord -Force -EA SilentlyContinue
              $total++
          }
      }
}
Write-Output "Set $total flags across all BT device nodes."
""", timeout=90)
    log.info(f"  -> {result}")

    # Fix B – Disable HFP Hands-Free profile (cascade trigger)
    log.info("")
    log.info("[B] Disabling HFP Hands-Free profile (disconnect cascade trigger) ...")
    result = ps(f"""
$hfp = Get-PnpDevice | Where-Object {{
    ($_.InstanceId -like '*111E*' -or $_.InstanceId -like '*111F*' -or
     $_.FriendlyName -like '*Hands-Free*') -and
    $_.FriendlyName -like '*{device_filter}*'
}}
$count = 0
foreach ($d in $hfp) {{
    Disable-PnpDevice -InstanceId $d.InstanceId -Confirm:$false -EA SilentlyContinue
    Write-Output "  Disabled: $($d.FriendlyName)"
    $count++
}}
if ($count -eq 0) {{ Write-Output "  No HFP devices found for this device." }}
else {{ Write-Output "$count HFP profile(s) disabled." }}
""")
    log.info(f"  -> {result.replace(chr(10), ' | ')}")

    # Fix C – Disable Intel SST BT Audio
    log.info("")
    log.info("[C] Disabling Intel Smart Sound Bluetooth Audio ...")
    result = ps(r"""
$intel = Get-PnpDevice | Where-Object {
    $_.FriendlyName -like '*Intel*Smart Sound*Bluetooth*' -or
    ($_.FriendlyName -like '*Intel*' -and $_.FriendlyName -like '*Bluetooth*Audio*')
}
$count = 0
foreach ($d in $intel) {
    Disable-PnpDevice -InstanceId $d.InstanceId -Confirm:$false -EA SilentlyContinue
    Write-Output "  Disabled: $($d.FriendlyName)"
    $count++
}
if ($count -eq 0) { Write-Output "  Not found – nothing to do." }
else { Write-Output "$count device(s) disabled." }
""")
    log.info(f"  -> {result.replace(chr(10), ' | ')}")

    # Fix D – Registry keys
    log.info("")
    log.info("[D] Setting registry keys (DisableAbsoluteVolume, BT service flags) ...")
    result = ps(r"""
foreach ($cs in @('ControlSet001','CurrentControlSet')) {
    $p = "HKLM:\SYSTEM\$cs\Control\Bluetooth\Audio\AVRCP\CT"
    if (-not (Test-Path $p)) { New-Item -Path $p -Force | Out-Null }
    Set-ItemProperty $p 'DisableAbsoluteVolume' 1 -Type DWord -Force -EA SilentlyContinue
}
foreach ($svc in @('BthA2dp','BTHPORT','BthEnum','BthHFEnum','BthMini')) {
    $p = "HKLM:\SYSTEM\CurrentControlSet\Services\$svc"
    if (Test-Path $p) {
        Set-ItemProperty $p 'DisableSelectiveSuspend' 1 -Type DWord -Force -EA SilentlyContinue
        Set-ItemProperty $p 'DisableDeviceIdle'       1 -Type DWord -Force -EA SilentlyContinue
    }
}
Write-Output "Done."
""")
    log.info(f"  -> {result}")

    # Fix E – Audio Exclusive Mode
    log.info("")
    log.info("[E] Disabling Audio Exclusive Mode on all render devices ...")
    result = ps(r"""
$base = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Render'
$count = 0
if (Test-Path $base) {
    Get-ChildItem $base -EA SilentlyContinue | ForEach-Object {
        $props = "$($_.PSPath)\Properties"
        if (Test-Path $props) {
            Set-ItemProperty $props '{886d8eeb-8cf2-4446-8d02-cdba1dbdcf99},3' `
                0 -Type DWord -Force -EA SilentlyContinue
            $count++
        }
    }
}
Write-Output "$count render device(s) updated."
""")
    log.info(f"  -> {result}")

    # Fix F – Services
    log.info("")
    log.info("[F] Ensuring Bluetooth services are set to Automatic ...")
    result = ps(r"""
foreach ($svc in @('BTAGService','BthAvctpSvc','bthserv','AudioEndpointBuilder','Audiosrv')) {
    Set-Service $svc -StartupType Automatic -EA SilentlyContinue
    $s = Get-Service $svc -EA SilentlyContinue
    if ($s -and $s.Status -ne 'Running') { Start-Service $svc -EA SilentlyContinue }
}
Write-Output "Done."
""")
    log.info(f"  -> {result}")

    log.info("")
    log.info("=" * 64)
    log.info("  FIX COMPLETE")
    log.info("  -> Please RESTART WINDOWS now.")
    log.info(f"  -> Then run:  python airpods_fix.py --run --device \"{device_filter}\"")
    log.info("=" * 64)
    return True


# ──────────────────────────────────────────────────────────────────────────────
# Bluetooth watcher
# ──────────────────────────────────────────────────────────────────────────────
class BluetoothWatcher:
    """
    Polls all BT device profiles every 5 s.
    Logs exactly which profile changes state and when.
    Detects HFP/A2DP disconnect cascades.
    Attempts targeted repair on audio-endpoint disconnects.
    """

    PROFILE_UUIDS = {
        "110B": "A2DP-Sink",
        "110A": "A2DP-Source",
        "110C": "AVRCP-Target",
        "110E": "AVRCP-Controller",
        "111E": "HFP-HandsFree",
        "111F": "HFP-AudioGateway",
        "1000": "ServiceDiscovery",
        "1200": "PnP-Info",
    }

    def __init__(self, device_filter: str, interval: int = 5):
        self.device_filter = device_filter
        self.interval      = interval
        self._stop         = threading.Event()
        self._thread       = threading.Thread(target=self._loop, daemon=True, name="BTWatcher")
        self._last: dict[str, str]           = {}
        self._events: list[tuple[float, str]] = []
        self._tick = 0

    def _get_devices(self) -> list[dict]:
        out = ps(
            f"Get-PnpDevice | Where-Object {{ $_.FriendlyName -like '*{self.device_filter}*' }} | "
            "Select-Object FriendlyName, Status, Class, InstanceId | ConvertTo-Json -Compress",
            timeout=10,
        )
        if not out or out.startswith("ERROR") or out == "TIMEOUT":
            return []
        try:
            data = json.loads(out)
            return data if isinstance(data, list) else [data]
        except (json.JSONDecodeError, ValueError):
            return []

    def _profile_label(self, iid: str) -> str:
        for uuid, label in self.PROFILE_UUIDS.items():
            if uuid.lower() in iid.lower():
                return label
        if "MMDEVAPI" in iid:
            return "AudioEndpoint-Render" if "0.0.0" in iid else "AudioEndpoint-Capture"
        if "BTHENUM\\DEV_" in iid:
            return "BT-Device-Base"
        return "BT-Profile"

    def _check(self):
        devices = self._get_devices()
        now = time.time()

        if not devices:
            if self._last:
                log.warning(
                    f"  [Watcher] !! ALL profiles disappeared "
                    f"({len(self._last)} were known)"
                )
                self._events.append((now, "ALL-GONE"))
                self._last.clear()
            return

        seen: set[str] = set()
        for dev in devices:
            iid    = dev.get("InstanceId", "?")
            name   = dev.get("FriendlyName", "?")
            status = dev.get("Status", "?")
            cls    = dev.get("Class", "?")
            label  = self._profile_label(iid)
            seen.add(iid)
            prev = self._last.get(iid)

            if prev is None:
                log.info(f"  [Watcher] + [{label}] '{name}'  status={status}")
            elif prev != status:
                if status == "OK":
                    log.info(f"  [Watcher] + RECOVERED: [{label}] '{name}'")
                else:
                    log.warning(
                        f"  [Watcher] !! DISCONNECT: [{label}] '{name}'  "
                        f"{prev} -> {status}"
                    )
                    self._events.append((now, f"[{label}] {name}"))
                    self._repair(dev, label)
            self._last[iid] = status

        for iid in list(self._last):
            if iid not in seen:
                label = self._profile_label(iid)
                log.warning(f"  [Watcher] !! VANISHED: [{label}]  id={iid}")
                self._events.append((now, f"[{label}] VANISHED"))
                del self._last[iid]

        recent = [(t, d) for t, d in self._events if now - t < 8]
        if len(recent) >= 3:
            desc = " | ".join(d for _, d in recent)
            log.warning("")
            log.warning("  !! DISCONNECT CASCADE detected:")
            log.warning(f"     {len(recent)} events in <8s:  {desc}")
            log.warning("     Cause: Windows disconnects each BT profile individually.")
            log.warning("     Solution: run  python airpods_fix.py --fix  as Administrator.")
            log.warning("")
            self._events.clear()

    def _repair(self, dev: dict, label: str):
        cls = dev.get("Class", "")
        iid = dev.get("InstanceId", "")
        if cls == "AudioEndpoint":
            log.info("  [Watcher] Repair: restarting AudioEndpointBuilder ...")
            ps("Restart-Service AudioEndpointBuilder -Force -EA SilentlyContinue",
               timeout=10)
        elif "A2DP" in label or "AVRCP" in label:
            log.info(f"  [Watcher] Repair: re-enabling {label} ...")
            ps(f"Enable-PnpDevice -InstanceId '{iid}' -Confirm:$false -EA SilentlyContinue",
               timeout=12)
        elif "HFP" in label:
            log.info(f"  [Watcher] HFP disconnect – no reconnect (HFP should be disabled by --fix).")

    def _status_report(self):
        ok  = sum(1 for s in self._last.values() if s == "OK")
        bad = [self._profile_label(iid) for iid, s in self._last.items() if s != "OK"]
        log.info(
            f"  [Watcher] Status: {ok}/{len(self._last)} profiles OK"
            + (f"  ISSUES: {', '.join(bad)}" if bad else "")
        )

    def _loop(self):
        log.info(
            f"  [Watcher] Started  filter='{self.device_filter}'  "
            f"poll_interval={self.interval}s"
        )
        while not self._stop.wait(self.interval):
            self._tick += 1
            try:
                self._check()
            except Exception as e:
                log.debug(f"  [Watcher] Exception: {e}")
            if self._tick % 12 == 0:
                self._status_report()

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._thread.join(timeout=6)


# ──────────────────────────────────────────────────────────────────────────────
# Entry point
# ──────────────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(
        description="AirPods Windows Fix – stops Bluetooth disconnection cascades",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--diagnose", action="store_true",
                        help="Print full diagnostic report")
    parser.add_argument("--fix", action="store_true",
                        help="Apply system fix (requires Administrator)")
    parser.add_argument("--run", action="store_true",
                        help="Start connection watcher")
    parser.add_argument("--device", default=None,
                        help="Device name filter (skips interactive selection)")
    args = parser.parse_args()

    print()
    print("  ╔══════════════════════════════════════════════════════╗")
    print("  ║                AirPods Windows Fix                   ║")
    print("  ║       github.com/300sosa/airpods-windows-fix         ║")
    print("  ╚══════════════════════════════════════════════════════╝")

    # Interactive mode: no arguments given
    interactive = not any([args.diagnose, args.fix, args.run])

    # Determine device filter
    device_filter = args.device
    if device_filter is None:
        device_filter = select_device_interactive()

    log.info("")
    log.info("=" * 64)
    log.info("  AirPods Windows Fix")
    log.info(f"  Admin : {'YES' if is_admin() else 'NO'}")
    log.info(f"  Device: '{device_filter}'")
    log.info(f"  Log   : {LOG_PATH}")
    log.info("=" * 64)

    if interactive:
        # Walk the user through all three steps
        print()
        print("  What would you like to do?")
        print("    [1] Full run  (diagnose → fix → watch)  ← recommended")
        print("    [2] Diagnose only")
        print("    [3] Apply fix only  (requires Admin)")
        print("    [4] Start watcher only")
        print()
        choice = input("  Choice [1]: ").strip() or "1"

        if choice == "1":
            args.diagnose = True
            args.fix      = True
            args.run      = True
        elif choice == "2":
            args.diagnose = True
        elif choice == "3":
            args.fix = True
        elif choice == "4":
            args.run = True
        else:
            print("  Invalid choice. Exiting.")
            return

    # ── Diagnose ──────────────────────────────────────────────────────────────
    if args.diagnose:
        run_diagnose(device_filter)
        if not args.fix and not args.run:
            return

    # ── Fix ───────────────────────────────────────────────────────────────────
    if args.fix:
        if not is_admin():
            print()
            print("  The fix requires Administrator privileges.")
            answer = input("  Relaunch as Administrator now? [Y/n]: ").strip().lower()
            if answer in ("", "y", "yes"):
                relaunch_as_admin()
                sys.exit(0)
            else:
                log.error("Fix skipped (no admin rights).")
                if not args.run:
                    return
        else:
            if not apply_fix(device_filter):
                sys.exit(1)
            if not args.run:
                print()
                input("  Press Enter to exit ...")
                return

    # ── Watcher ───────────────────────────────────────────────────────────────
    if args.run:
        if args.fix:
            log.info("")
            log.info("  Fix applied. Starting watcher ...")
            log.info("  Note: a full reboot is recommended for all changes to take effect.")

        watcher = BluetoothWatcher(device_filter=device_filter, interval=5)
        watcher.start()

        log.info("")
        log.info("  Watcher running. Press Ctrl+C to stop.")
        log.info("")

        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            log.info("Stopping ...")
            watcher.stop()
            log.info("Done.")


if __name__ == "__main__":
    main()
