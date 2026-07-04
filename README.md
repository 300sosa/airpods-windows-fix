# AirPods Windows Fix

Fixes persistent Bluetooth disconnection issues with AirPods (and other Apple Bluetooth headphones) on Windows 10/11.

## The Problem

After pairing AirPods with Windows, many users experience:

- Headphones disconnecting every 1–2 minutes
- A repeated disconnect sound playing in a loop
- Reconnection attempts that immediately fail again

The root causes are:

1. **Windows Power Management** aggressively suspends Bluetooth device nodes, including `SWD\MMDEVAPI` AudioEndpoint paths that standard tools don't reach
2. **HFP Hands-Free profile** – Windows registers AirPods as multiple simultaneous profiles (A2DP stereo + HFP headset). When one disconnects, it triggers a cascade that disconnects all of them one by one, producing the repeated disconnect sound
3. **Intel Smart Sound Bluetooth Audio** driver conflicts with the Windows Bluetooth stack on some systems
4. **DisableAbsoluteVolume** not set – causes Windows to switch Bluetooth profiles on volume changes, triggering disconnects

## Requirements

- Windows 10 or 11
- Python 3.10 or newer
- No external Python packages required

## Usage

### Recommended: Interactive mode

Just run the script without any arguments:

```
python airpods_fix.py
```

It will:
1. Automatically scan for paired Bluetooth audio devices
2. Let you pick your device from a list (or type a custom name)
3. Ask what you want to do (diagnose / fix / watch)

### Command-line mode

```
# Full diagnostic report
python airpods_fix.py --diagnose --device "AirPods Pro"

# Apply the fix (requires Administrator – script will prompt for elevation)
python airpods_fix.py --fix --device "AirPods Pro"

# Start the connection watcher
python airpods_fix.py --run --device "AirPods Pro"

# Recommended: fix + watch in one go
python airpods_fix.py --fix --run --device "AirPods Pro"
```

The `--device` flag accepts any part of your device name. For example, `"AirPods"` will match `"AirPods Pro from Tim - Find My"`.

## Step-by-step guide

**Step 1 – Run the diagnostic**

```
python airpods_fix.py --diagnose
```

Make sure your AirPods are paired (they don't need to be connected). The report shows which profiles are registered, which power management flags are set, and whether any known conflict sources are present.

**Step 2 – Apply the fix (one-time, requires Admin)**

```
python airpods_fix.py --fix
```

If you are not running as Administrator, the script will ask to relaunch itself with elevation automatically.

Restart Windows after the fix.2222

**Step 3 – Start the watcher**

```
python airpods_fix.py --run
```

The watcher polls all Bluetooth profiles every 5 seconds and logs exactly which profile changes state. If a disconnect cascade is detected it will tell you which profiles are involved and in what order.

### Optional: run the watcher at startup

Save a shortcut to `airpods_fix.py --run --device "Your Device Name"` in:

```
C:\Users\<YourName>\AppData\Roaming\Microsoft\Windows\Start Menu\Programs\Startup
```

Or rename the file to `.pyw` and launch it with `pythonw.exe` to run without a console window.

## What the fix does

| Step | What it changes | Why |
|------|----------------|-----|
| A | Sets 5 power management flags to 0 across all BT registry roots (`BTHENUM`, `BTH`, `BTHLE`, `BTHLEDEVICE`, `SWD\MMDEVAPI`) | Prevents Windows from suspending BT device nodes |
| B | Disables the HFP Hands-Free profile (`{0000111E}`) | Stops the disconnect cascade triggered by A2DP↔HFP switching |
| C | Disables Intel Smart Sound Bluetooth Audio | Removes driver conflict with the Windows BT stack |
| D | Sets `DisableAbsoluteVolume = 1` and BT service suspend flags | Prevents profile switching on volume changes |
| E | Disables Audio Exclusive Mode on all render devices | Prevents apps from taking over the BT audio connection |
| F | Sets all BT-related services to Automatic | Ensures services are always available |

All changes are reversible via Device Manager and Registry Editor.

## Log file

A log file `airpods_fix.log` is created in the same folder as the script. It records every profile status change with timestamps, making it easy to diagnose what exactly is causing disconnections on your system.

## Compatibility

Tested on:
- Windows 11 with Intel Wireless Bluetooth (AX211)
- AirPods Pro (3rd generation)

Should also work with:
- AirPods (all generations)
- AirPods Max
- Beats headphones (which use the same Apple Bluetooth stack)
- Other Bluetooth headphones that experience the same cascade disconnect issue

## Contributing

If the fix works for you on a different configuration, feel free to open a PR adding your setup to the compatibility list. If it doesn't work, open an issue and attach the output of `python airpods_fix.py --diagnose`.

## Other projects in this repository

- [`lbv-termine-monitor/`](lbv-termine-monitor/) — an unrelated Python tool that monitors the LBV Hamburg appointment booking site and sends a Telegram alert when a slot opens up. See its own [README](lbv-termine-monitor/README.md) for details.

## License

MIT
