# BeeNut Deployment & Validation Guide

This document describes how to build the custom Appliance OS, generate Debian packaging, install the system on target hardware, and verify operations using validation scripts.

---

## 1. Appliance OS Image Build

BeeNut runs as a dedicated appliance OS on target hardware. The build scripts and configurations reside under the `os/` directory.

### Configuration (`os/config/`)
Environment-specific files specify OS components, package groups, kernels, and configurations:
* `rpi4.env` / `rpi5.env`: Raspberry Pi 4 & 5 board setups.
* `x86_64.env` / `arm64.env`: Target architecture base definitions.
* `beenut.yaml`: Main configuration matrix declaring base packages, overlays, and users.

### Main OS Build Scripts
* **`os/build-beenut-image.sh`**: The main orchestrator script that pulls down base Debian images, injects dependencies, applies overlays, and compiles the final bootable image.
* **`os/configure-rpi-boot.sh`**: Configures kernel parameters, camera modules (`libcamerasrc` setup), and overlays specific to Raspberry Pi.
* **`os/enable-appliance-services.sh`**: Installs boot banners (`/etc/issue`, `/etc/motd`), configures systemd target services, and registers kiosk autostart options.

---

## 2. Debian Packaging & Services

BeeNut code, configurations, and services are packaged into a standard `.deb` file for simple distribution.

### Build Package (`scripts/build-debian.sh`)
Packs the compiled C++ daemon (`beenutd`), the Flutter bundle assets, systemd files, and CLI tools into a Debian archive.

### Systemd Service Profiles (`packaging/systemd/`)
The Debian package installs two primary service definitions:
1. **`beenut-service.service`**:
   * Starts the native backend service `/opt/beenut/bin/beenutd` with config `/etc/beenut/config.json`.
   * Listens on socket `/tmp/beenutd.sock`.
2. **`beenut-kiosk-linux.service` / `beenut-kiosk-flutter-pi.service`**:
   * Waits for the backend socket to be active.
   * Launces the frontend on TTY7 (either standard X11/GTK or raw KMS/DRM using `flutter-pi`).

### Setup Helper CLI (`packaging/setup/beenut_setup.py`)
Provides a command-line utility installed as `beenut-setup` to query connected cameras, test GPIO lines, detect system capabilities, and configure the local system profile.

---

## 3. One-Command Installer

The script **`scripts/install-linux.sh`** is designed to allow one-command installation directly from GitHub Releases:

```bash
curl -fsSL https://raw.githubusercontent.com/mengsokool/app.beenut/master/scripts/install-linux.sh | sudo bash
```

It auto-detects system architecture (ARM64 vs. AMD64), determines the target profile (`appliance-pi`, `appliance-linux`, or `desktop`), downloads the latest release `.deb`, verifies SHA256 checksums, and installs the package.

---

## 4. QA and Validation Scripts

To verify correct system operation under different configurations, the `scripts/` directory provides several QA sweeps:

* **`scripts/validate-phase-gates.sh`**:
  Performs code-level verification (runs Flutter analyzer, Dart formatting tests, and executes native service C++ unit tests).
* **`scripts/pi-field-validation.sh`**:
  Performs field verification on Raspberry Pi targets:
  - Exercises GPIO relay state toggles.
  - Simulates the first-boot setup sequence.
  - Tests the factory reset cycle.
  - Simulates systemd service crashes and recovery actions.
* **`scripts/desktop-field-validation.sh`**:
  Simulates camera permission prompts, lifecycle interrupts, and mock camera fallbacks on macOS/Linux workstations.

---

## 5. Raspberry Pi 5 Field Notes

Settings used on the BeeNut prototype (Pi 5, Camera Module 3, 7" DSI touchscreen, power fed to the GPIO 5 V pins).

### Wi-Fi permission
`packaging/debian/DEBIAN/postinst` writes `/etc/polkit-1/rules.d/50-beenut-networkmanager.rules`, which lets the `beenut` user scan, connect, toggle the radio and edit system connections through NetworkManager. Without it the Wi-Fi tab reports "not authorized". Check with `sudo -u beenut nmcli general permissions`.

### Camera (`/etc/beenut/config.json` → `camera`)
| Key | Value | Why |
|---|---|---|
| `source` | `libcamera` | Pi cameras only work through libcamera; `auto` now resolves to it as well. Do not pick `/dev/video*` nodes. |
| `exposure_mode` | `highlight` | Caps the brightest 2 % so the dark tray does not wash out shiny parts. Models trained on normal-exposure photos may need retraining or a check. |
| `lens_position` | `3.25` | Manual focus for the tray distance; `-1` (unset) keeps continuous autofocus. |
| `idle_fps` | `2` | Frame rate while no tray is present. |

### Fast boot (manual, not in the package yet)
Applied by hand on the prototype; the kiosk starts about 6 s after the kernel, and the logo stays on screen from boot until the app draws:
* EEPROM (`rpi-eeprom-config --edit`): `BOOT_UART=0`, `NET_INSTALL_ENABLED=0`, `NET_INSTALL_AT_POWER_ON=0`, `PSU_MAX_CURRENT=5000` (5 A supply on GPIO).
* `/boot/firmware/config.txt`: `auto_initramfs=0`, `max_framebuffers=0`, `force_eeprom_read=0`, `camera_auto_detect=0` with `dtoverlay=imx708,cam0`, `display_auto_detect=0` with `dtoverlay=vc4-kms-dsi-7inch`. Without `,cam0` the camera overlay lands on the DSI port and the camera fails.
* `beenut-service.service`: `After=network.target` without waiting for network-online.
* Plymouth: `plymouth-quit` and `plymouth-quit-wait` overridden with `ExecStart=/bin/true`; the kiosk unit runs `plymouth quit --retain-splash` and `chvt 7` just before flutter-pi starts, so the boot logo stays until the app draws.

### Rebuilding the kiosk app for the Pi
* Build `app.so` with the Flutter version that matches the Pi's `libflutter_engine.so` (3.44.4 at the time of writing) using `flutterpi_tool build --arch=arm64 --release`; only `app.so` needs replacing when fonts and assets are unchanged.
* Build from the branch that is actually deployed. Fonts are listed in `/opt/beenut/flutter-pi/FontManifest.json`; an `app.so` that asks for a font family not in that file renders no Thai text.
* Keep the Pi's own `flutter-pi` binary; it contains the preview bridge.
* Back up before replacing anything (`app.so.bak-<date>`, `beenutd.bak-<date>`, `config.json.bak-<date>`). Stopping `beenut-service` also stops the kiosk; start `beenut-kiosk` again afterwards.

