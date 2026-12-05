# Changelog

All notable changes to BeeNut will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- `.beenut` model package format v1: a zip with `manifest.json` (id, version, Thai/English names, license, model checksum and input size, ordered classes, part types, recommended settings) and the ONNX model. Spec in `docs/BEENUT_PACKAGE.md`, JSON Schema in `docs/schemas/`, and `scripts/beenut_package.py` (`init` / `pack` / `verify`, standard library only).
- Phone-style Wi-Fi settings (Settings → Wi-Fi): scan, join with an on-screen password keyboard, reuse or forget saved networks, radio on/off. Uses NetworkManager (`nmcli`); the package installs a polkit rule so the `beenut` user may control it.
- On-screen keyboard: hidden-text mode with a show/hide toggle, and more symbols.
- Time-of-flight tray sensor (VL6180X / ToF050C on I2C) with median filtering and hysteresis (`gpio.tray_sensor: "tof"`, `tof_*` settings).
- Raspberry Pi `pinctrl` GPIO backend for the light relay.
- `camera.exposure_mode` (`highlight` / `shadows`) mapped to libcamera `ae-constraint-mode`, so a dark tray does not push shiny parts into over-exposure.
- `camera.lens_position` for manual focus on Camera Module 3; autofocus stays continuous when unset.

### Changed
- Switching part type re-counts the most recent frames, so the count appears at once instead of after `stable_frames` new frames. Inference now runs on all classes and the part filter is applied afterwards (results are unchanged because NMS is per class).
- Pause stops inference and the light but keeps the camera streaming, so resume no longer waits for a libcamera restart.
- The app uses Google Sans throughout; the Pi camera preview fills its pane and requests NV12 frames.
- Camera source `auto` uses libcamera wherever `libcamerasrc` is available.

### Fixed
- Camera list no longer offers Raspberry Pi receiver, ISP and codec nodes (`rp1-cfe`, `pispbe`, `rpi-hevc-dec`) or metadata nodes; picking one left the kiosk with a white, frozen preview and no counting.

## [v0.2.3-rc.1] - 2026-10-27

### Added
- Build a self-contained flutter-pi runtime and release bundle for the Pi appliance package.

### Fixed
- Select the appropriate ARM64 package for desktop and appliance installation.
- Recognize release-mode flutter-pi bundles and use the packaged preview bridge.

## [v0.2.2] - 2026-10-27

### Fixed
- Correct incompatible macOS and Windows camera defaults on Linux, including existing desktop configurations.
- Show backend validation details when a configuration save is rejected.
- Keep ONNX available for configuration before a model has been selected; inference remains unavailable until a model is loaded.
- Build the native shared library with position-independent code on Linux.

## [v0.1.0] - 2026-07-09

### Added
- Added custom target edit dialog for catalog configuration.
- Added virtual keyboard support for touch screen operators in settings dialogs.
- Added system resource usage charts for CPU, RAM, and thermals in Status settings.
- Added interactive file picker widget for model selection.
- Added product rules and guidelines file `PRODUCT.md`.

### Changed
- Replaced precompiled pill models with a modular configuration pattern, defaulting to `nuts_detection` model.
- Refined UI controls: control buttons, setting rows, panel decorations, and catalog/model tabs for a more robust user experience.
- Refined the ONNX YOLO engine to map dynamic output geometries more reliably.
- Updated automated unit and integration tests.

### Removed
- Removed large precompiled demo models (`yolo26n` and `pills_detection`) from repository history to keep bundle size lightweight.

## [v0] - 2026-07-08

### Added
- Launched BeeNut as the first product release.
- Added a clean Flutter kiosk UI for object-counting workflows.
- Added a native `beenutd` service for camera capture, preview transport, ONNX inference, GPIO, diagnostics, and shutdown.
- Added support for bundled and custom YOLO ONNX models with labels and manifests.
- Added a bundled pills detection demo model with `capsules` and `tablets` labels.
- Added preview inspection mode for bounding boxes, focused confidence labels, and dimmed background review.
- Added model, camera, GPIO, display, theme, target catalog, and hardware test settings.
- Added macOS, Linux desktop, and Raspberry Pi appliance packaging workflows.
- Added release validation, field diagnostics, checksums, and manifest tooling.

### Changed
- Branded the app with a clean white interface and `#F3C622` honey-yellow accents.
- Moved pause/resume to the main kiosk controls and shutdown to the Settings sidebar.
- Updated the splash screen to use the BeeNut logo.
- Refreshed the README with product positioning and app preview imagery.
