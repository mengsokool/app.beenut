#!/usr/bin/env python3
"""Create, pack and verify BeeNut model packages (.beenut).

Spec: docs/BEENUT_PACKAGE.md. Python 3.9+ standard library only, so it runs on
a laptop, in CI and on the Pi without installing onnx.

    python scripts/beenut_package.py init model.onnx -o my-model/
    # edit my-model/manifest.json (names, parts, author, license)
    python scripts/beenut_package.py pack my-model/ -o my-model.beenut
    python scripts/beenut_package.py verify my-model.beenut
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import shutil
import struct
import sys
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

FORMAT = "beenut.model"
FORMAT_VERSION = 1
MANIFEST = "manifest.json"
MAX_MANIFEST_BYTES = 64 * 1024
MAX_ICON_BYTES = 256 * 1024
MAX_TOTAL_BYTES = 200 * 1024 * 1024
ALLOWED_FILES = {"README.md", "LICENSE", "LICENSE.txt"}

ID_RE = re.compile(r"^[a-z0-9]+(?:[._-][a-z0-9]+)*$")
KEY_RE = re.compile(r"^[a-z0-9]+(?:_[a-z0-9]+)*$")
SEMVER_RE = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)
COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
LANGS = ("th", "en")
TASKS = {"detect"}
ENGINES = {"onnx"}
OUTPUT_FORMATS = {"auto", "yolov8", "yolo26-end2end"}
EXPOSURE_MODES = {"normal", "highlight", "shadows"}
COLOR_ORDERS = {"RGB"}


# --------------------------------------------------------------------------- ONNX


@dataclass
class OnnxInfo:
    metadata: dict[str, str] = field(default_factory=dict)
    inputs: list[tuple[str, list]] = field(default_factory=list)
    outputs: list[tuple[str, list]] = field(default_factory=list)

    @property
    def class_names(self) -> list[str] | None:
        """Class names by index from Ultralytics-style metadata, if present."""
        for key in ("names", "labels", "classes", "class_names"):
            raw = self.metadata.get(key)
            if not raw:
                continue
            try:
                value = ast.literal_eval(raw)
            except (ValueError, SyntaxError):
                value = [part.strip() for part in raw.split(",") if part.strip()]
            if isinstance(value, dict):
                try:
                    return [str(value[i]) for i in range(len(value))]
                except KeyError:
                    return None
            if isinstance(value, (list, tuple)):
                return [str(v) for v in value]
        return None

    @property
    def input_size(self) -> tuple[int, int] | None:
        """(width, height) from metadata imgsz or the first input's NCHW shape."""
        raw = self.metadata.get("imgsz")
        if raw:
            try:
                value = ast.literal_eval(raw)
                if isinstance(value, int):
                    return value, value
                if isinstance(value, (list, tuple)) and len(value) == 2:
                    return int(value[1]), int(value[0])
            except (ValueError, SyntaxError):
                pass
        if self.inputs:
            dims = self.inputs[0][1]
            if len(dims) == 4 and all(isinstance(d, int) and d > 0 for d in dims[2:]):
                return dims[3], dims[2]
        return None


def _varint(data: bytes, pos: int) -> tuple[int, int]:
    result = shift = 0
    while True:
        if pos >= len(data):
            raise ValueError("truncated varint")
        byte = data[pos]
        pos += 1
        result |= (byte & 0x7F) << shift
        shift += 7
        if byte < 0x80:
            return result, pos


def _fields(data: bytes):
    """Yield (field_number, value) for one protobuf message; length-delimited values as bytes."""
    pos = 0
    while pos < len(data):
        key, pos = _varint(data, pos)
        number, wire = key >> 3, key & 7
        if wire == 0:
            value, pos = _varint(data, pos)
        elif wire == 2:
            length, pos = _varint(data, pos)
            value = data[pos : pos + length]
            if len(value) != length:
                raise ValueError("truncated field")
            pos += length
        elif wire == 1:
            value, pos = data[pos : pos + 8], pos + 8
        elif wire == 5:
            value, pos = data[pos : pos + 4], pos + 4
        else:
            raise ValueError(f"unsupported wire type {wire}")
        yield number, value


def _value_info(data: bytes) -> tuple[str, list]:
    name, dims = "", []
    for number, value in _fields(data):
        if number == 1:
            name = value.decode("utf-8", "replace")
        elif number == 2:  # TypeProto
            for t_num, t_val in _fields(value):
                if t_num != 1:  # tensor_type
                    continue
                for x_num, x_val in _fields(t_val):
                    if x_num != 2:  # shape
                        continue
                    for d_num, d_val in _fields(x_val):
                        if d_num != 1:
                            continue
                        dim: int | str = "?"
                        for q_num, q_val in _fields(d_val):
                            if q_num == 1:
                                dim = q_val
                            elif q_num == 2:
                                dim = q_val.decode("utf-8", "replace")
                        dims.append(dim)
    return name, dims


def read_onnx(data: bytes) -> OnnxInfo:
    """Read metadata and graph input/output shapes from ONNX bytes (ModelProto)."""
    info = OnnxInfo()
    saw_graph = False
    for number, value in _fields(data):
        if number == 14:  # metadata_props
            entry = dict(_fields(value))
            key = entry.get(1, b"").decode("utf-8", "replace")
            info.metadata[key] = entry.get(2, b"").decode("utf-8", "replace")
        elif number == 7:  # graph
            saw_graph = True
            for g_num, g_val in _fields(value):
                if g_num == 11:
                    info.inputs.append(_value_info(g_val))
                elif g_num == 12:
                    info.outputs.append(_value_info(g_val))
    if not saw_graph:
        raise ValueError("not an ONNX model (no graph)")
    return info


# ----------------------------------------------------------------------- validation


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def error(self, message: str) -> None:
        self.errors.append(message)

    def warn(self, message: str) -> None:
        self.warnings.append(message)

    @property
    def ok(self) -> bool:
        return not self.errors


def _localized(report: Report, value, where: str, required: bool = True) -> None:
    if value is None:
        if required:
            report.error(f"{where}: required")
        return
    if not isinstance(value, dict) or not value:
        report.error(f"{where}: must be an object like {{\"th\": \"...\", \"en\": \"...\"}}")
        return
    for lang, text in value.items():
        if lang not in LANGS:
            report.error(f"{where}.{lang}: unknown language (use th, en)")
        elif not isinstance(text, str) or not text.strip():
            report.error(f"{where}.{lang}: must be non-empty text")
    if not any(lang in value for lang in LANGS):
        report.error(f"{where}: needs th or en")
    elif len([lang for lang in LANGS if lang in value]) < len(LANGS):
        report.warn(f"{where}: give both th and en")


def _number(report: Report, value, where: str, low: float, high: float, integer: bool = False) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or (integer and not isinstance(value, int)):
        report.error(f"{where}: must be {'an integer' if integer else 'a number'}")
    elif not low <= value <= high:
        report.error(f"{where}: must be between {low} and {high}")


def _safe_path(name: str) -> bool:
    path = PurePosixPath(name)
    return bool(name) and "\\" not in name and not path.is_absolute() and ".." not in path.parts


def validate_manifest(manifest, report: Report | None = None) -> Report:
    """Check manifest.json content on its own (no files)."""
    report = report or Report()
    if not isinstance(manifest, dict):
        report.error("manifest: must be a JSON object")
        return report

    if manifest.get("format") != FORMAT:
        report.error(f"format: must be \"{FORMAT}\"")
    version = manifest.get("format_version")
    if version != FORMAT_VERSION:
        report.error(f"format_version: this tool reads version {FORMAT_VERSION}, got {version!r}")

    package_id = manifest.get("id")
    if not isinstance(package_id, str) or len(package_id) > 64 or not ID_RE.match(package_id):
        report.error("id: lowercase letters/digits with . _ - separators, max 64 chars (e.g. stc.nut-washer)")
    if not isinstance(manifest.get("version"), str) or not SEMVER_RE.match(manifest["version"]):
        report.error("version: must be semantic version like 1.0.0")
    _localized(report, manifest.get("name"), "name")
    _localized(report, manifest.get("description"), "description", required=False)

    author = manifest.get("author")
    if not isinstance(author, dict) or not isinstance(author.get("name"), str) or not author["name"].strip():
        report.error("author.name: required")
    elif "url" in author and not (isinstance(author["url"], str) and author["url"].startswith("https://")):
        report.error("author.url: must start with https://")
    if not isinstance(manifest.get("license"), str) or not manifest["license"].strip():
        report.error("license: required (SPDX id like AGPL-3.0-only, MIT, or LicenseRef-...)")
    for key in ("created", "min_app_version"):
        if key in manifest and not isinstance(manifest[key], str):
            report.error(f"{key}: must be text")
    if "min_app_version" in manifest and isinstance(manifest["min_app_version"], str):
        if not SEMVER_RE.match(manifest["min_app_version"]):
            report.error("min_app_version: must be semantic version like 0.3.0")

    model = manifest.get("model")
    if not isinstance(model, dict):
        report.error("model: required object")
        model = {}
    if not isinstance(model.get("file"), str) or not _safe_path(model["file"]) or not model["file"].endswith(".onnx"):
        report.error("model.file: relative path to an .onnx file inside the package")
    if model.get("engine", "onnx") not in ENGINES:
        report.error(f"model.engine: one of {sorted(ENGINES)}")
    if model.get("task", "detect") not in TASKS:
        report.error(f"model.task: one of {sorted(TASKS)}")
    if model.get("output_format", "auto") not in OUTPUT_FORMATS:
        report.error(f"model.output_format: one of {sorted(OUTPUT_FORMATS)}")
    if not isinstance(model.get("sha256"), str) or not SHA256_RE.match(model["sha256"]):
        report.error("model.sha256: lowercase hex SHA-256 of the model file (pack fills this in)")
    if not isinstance(model.get("size"), int) or model["size"] <= 0:
        report.error("model.size: byte size of the model file (pack fills this in)")
    model_input = model.get("input")
    if not isinstance(model_input, dict):
        report.error("model.input: required object {width, height, color}")
    else:
        _number(report, model_input.get("width"), "model.input.width", 32, 4096, integer=True)
        _number(report, model_input.get("height"), "model.input.height", 32, 4096, integer=True)
        if model_input.get("color", "RGB") not in COLOR_ORDERS:
            report.error(f"model.input.color: one of {sorted(COLOR_ORDERS)}")

    classes = manifest.get("classes")
    keys: list[str] = []
    if not isinstance(classes, list) or not classes:
        report.error("classes: non-empty list, in the model's class-index order")
        classes = []
    for index, item in enumerate(classes):
        where = f"classes[{index}]"
        if not isinstance(item, dict):
            report.error(f"{where}: must be an object")
            continue
        if item.get("id") != index:
            report.error(f"{where}.id: must be {index} (list order = model class index)")
        key = item.get("key")
        if not isinstance(key, str) or not KEY_RE.match(key):
            report.error(f"{where}.key: lowercase snake_case like hex_nut")
        elif key in keys:
            report.error(f"{where}.key: duplicate \"{key}\"")
        else:
            keys.append(key)
        _localized(report, item.get("name"), f"{where}.name")
        if "color" in item and not (isinstance(item["color"], str) and COLOR_RE.match(item["color"])):
            report.error(f"{where}.color: #RRGGBB")
    for key in keys:
        for other in keys:
            if key != other and key in other:
                report.warn(
                    f"class key \"{key}\" is part of \"{other}\": BeeNut apps up to 0.2.x match by substring "
                    "and would count both; rename one"
                )

    parts = manifest.get("parts")
    part_ids: list[str] = []
    if not isinstance(parts, list) or not parts:
        report.error("parts: non-empty list of countable part types")
        parts = []
    for index, item in enumerate(parts):
        where = f"parts[{index}]"
        if not isinstance(item, dict):
            report.error(f"{where}: must be an object")
            continue
        part_id = item.get("id")
        if not isinstance(part_id, str) or not KEY_RE.match(part_id):
            report.error(f"{where}.id: lowercase snake_case like nut_only")
        elif part_id in part_ids:
            report.error(f"{where}.id: duplicate \"{part_id}\"")
        else:
            part_ids.append(part_id)
        _localized(report, item.get("name"), f"{where}.name")
        part_classes = item.get("classes")
        if not isinstance(part_classes, list) or not part_classes:
            report.error(f"{where}.classes: non-empty list of class keys")
        else:
            for key in part_classes:
                if key not in keys:
                    report.error(f"{where}.classes: unknown class key {key!r}")
            if len(set(part_classes)) != len(part_classes):
                report.error(f"{where}.classes: duplicate keys")

    defaults = manifest.get("defaults", {})
    if not isinstance(defaults, dict):
        report.error("defaults: must be an object")
        defaults = {}
    if "confidence_threshold" in defaults:
        _number(report, defaults["confidence_threshold"], "defaults.confidence_threshold", 0.01, 0.99)
    if "nms_threshold" in defaults:
        _number(report, defaults["nms_threshold"], "defaults.nms_threshold", 0.01, 0.99)
    if "max_fps" in defaults:
        _number(report, defaults["max_fps"], "defaults.max_fps", 1, 30)
    if "stable_frames" in defaults:
        _number(report, defaults["stable_frames"], "defaults.stable_frames", 1, 30, integer=True)
    if "exposure_mode" in defaults and defaults["exposure_mode"] not in EXPOSURE_MODES:
        report.error(f"defaults.exposure_mode: one of {sorted(EXPOSURE_MODES)}")

    if "icon" in manifest and not (
        isinstance(manifest["icon"], str) and _safe_path(manifest["icon"]) and manifest["icon"].endswith(".png")
    ):
        report.error("icon: relative path to a .png inside the package")
    return report


def _check_model_against_manifest(report: Report, manifest: dict, model_bytes: bytes) -> None:
    model = manifest.get("model") or {}
    digest = hashlib.sha256(model_bytes).hexdigest()
    if model.get("sha256") != digest:
        report.error("model.sha256 does not match the model file")
    if model.get("size") != len(model_bytes):
        report.error("model.size does not match the model file")
    try:
        info = read_onnx(model_bytes)
    except ValueError as exc:
        report.error(f"model file is not readable ONNX: {exc}")
        return
    if len(info.inputs) != 1:
        report.warn(f"model has {len(info.inputs)} inputs; BeeNut feeds only the first")
    names = info.class_names
    keys = [c.get("key") for c in manifest.get("classes") or [] if isinstance(c, dict)]
    if names is None:
        report.warn("model has no class-name metadata; BeeNut will use the manifest class order as-is")
    elif names != keys:
        report.error(f"classes do not match the model's metadata names {names} (keys must equal them, same order)")
    size = info.input_size
    model_input = model.get("input") or {}
    if size and (model_input.get("width"), model_input.get("height")) != size:
        report.error(f"model.input is {model_input.get('width')}x{model_input.get('height')} but the model expects {size[0]}x{size[1]}")
    task = info.metadata.get("task")
    if task and task != model.get("task", "detect"):
        report.error(f"model metadata says task \"{task}\"")


def _png_ok(data: bytes) -> tuple[int, int] | None:
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", data[16:24])


def verify_package(path: Path) -> tuple[Report, dict | None]:
    """Full check of a .beenut file, as a device must do before installing it."""
    report = Report()
    try:
        archive = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        report.error(f"not a zip archive: {exc}")
        return report, None
    with archive:
        infos = archive.infolist()
        names = [i.filename for i in infos]
        total = 0
        for info in infos:
            total += info.file_size
            if not _safe_path(info.filename):
                report.error(f"unsafe path in archive: {info.filename!r}")
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                report.error(f"symlinks are not allowed: {info.filename}")
            if info.flag_bits & 0x1:
                report.error(f"encrypted entries are not allowed: {info.filename}")
            if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                report.error(f"{info.filename}: use stored or deflate compression")
        if len(set(names)) != len(names):
            report.error("archive has duplicate entries")
        if total > MAX_TOTAL_BYTES:
            report.error(f"package unpacks to {total} bytes; limit is {MAX_TOTAL_BYTES}")
        if MANIFEST not in names:
            report.error(f"{MANIFEST} missing at the archive root")
            return report, None
        if archive.getinfo(MANIFEST).file_size > MAX_MANIFEST_BYTES:
            report.error(f"{MANIFEST} is larger than {MAX_MANIFEST_BYTES} bytes")
            return report, None
        try:
            manifest = json.loads(archive.read(MANIFEST).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            report.error(f"{MANIFEST}: not valid UTF-8 JSON ({exc})")
            return report, None
        validate_manifest(manifest, report)
        if not isinstance(manifest, dict):
            return report, None

        expected = {MANIFEST}
        model_file = (manifest.get("model") or {}).get("file")
        if isinstance(model_file, str):
            expected.add(model_file)
            if model_file not in names:
                report.error(f"model file {model_file!r} missing from archive")
            else:
                _check_model_against_manifest(report, manifest, archive.read(model_file))
        icon = manifest.get("icon")
        if isinstance(icon, str):
            expected.add(icon)
            if icon not in names:
                report.error(f"icon {icon!r} missing from archive")
            else:
                icon_bytes = archive.read(icon)
                size = _png_ok(icon_bytes)
                if size is None:
                    report.error("icon: not a PNG file")
                else:
                    if size[0] != size[1] or size[0] < 128:
                        report.warn(f"icon is {size[0]}x{size[1]}; use a square image of at least 256x256")
                    if len(icon_bytes) > MAX_ICON_BYTES:
                        report.error(f"icon is larger than {MAX_ICON_BYTES} bytes")
        for name in names:
            if name not in expected and name not in ALLOWED_FILES and not name.endswith("/"):
                report.warn(f"extra file {name!r} will be ignored")
    return report, manifest


# -------------------------------------------------------------------------- commands


def cmd_init(args) -> int:
    source = Path(args.model)
    data = source.read_bytes()
    info = read_onnx(data)
    out = Path(args.output)
    if (out / MANIFEST).exists() and not args.force:
        print(f"{out / MANIFEST} exists; use --force to overwrite", file=sys.stderr)
        return 1
    out.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, out / "model.onnx")
    names = info.class_names or []
    size = info.input_size or (640, 640)
    task = info.metadata.get("task", "detect")
    manifest = {
        "format": FORMAT,
        "format_version": FORMAT_VERSION,
        "id": args.id or "change-me." + re.sub(r"[^a-z0-9]+", "-", source.stem.lower()).strip("-"),
        "version": "1.0.0",
        "name": {"th": "TODO ชื่อโมเดล", "en": "TODO model name"},
        "description": {"th": "TODO", "en": "TODO"},
        "author": {"name": "TODO"},
        "license": info.metadata.get("license", "TODO"),
        "model": {
            "file": "model.onnx",
            "sha256": hashlib.sha256(data).hexdigest(),
            "size": len(data),
            "engine": "onnx",
            "task": task,
            "output_format": "auto",
            "input": {"width": size[0], "height": size[1], "color": "RGB"},
        },
        "classes": [
            {"id": i, "key": re.sub(r"[^a-z0-9]+", "_", n.lower()).strip("_") or f"class_{i}", "name": {"th": n, "en": n}}
            for i, n in enumerate(names)
        ],
        "parts": [
            {"id": "all", "name": {"th": "ทั้งหมด", "en": "All"}, "classes": [
                re.sub(r"[^a-z0-9]+", "_", n.lower()).strip("_") or f"class_{i}" for i, n in enumerate(names)
            ]}
        ],
        "defaults": {"confidence_threshold": 0.5, "nms_threshold": 0.7},
    }
    (out / MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out / MANIFEST} and {out / 'model.onnx'}")
    print(f"  classes from model: {names or 'none found - add them by hand'}")
    print(f"  input: {size[0]}x{size[1]}  task: {task}")
    print("edit the TODO fields, names, parts and defaults, then run: pack")
    return 0


def build_package(src: Path, dest: Path) -> Report:
    report = Report()
    manifest_path = src / MANIFEST
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        report.error(f"{manifest_path}: {exc}")
        return report
    model_file = (manifest.get("model") or {}).get("file") if isinstance(manifest, dict) else None
    if isinstance(model_file, str) and (src / model_file).is_file():
        data = (src / model_file).read_bytes()
        manifest["model"]["sha256"] = hashlib.sha256(data).hexdigest()
        manifest["model"]["size"] = len(data)
    validate_manifest(manifest, report)
    if not report.ok:
        return report
    files = [model_file]
    if isinstance(manifest.get("icon"), str):
        files.append(manifest["icon"])
    files += sorted(name for name in ALLOWED_FILES if (src / name).is_file())
    for name in files:
        if not (src / name).is_file():
            report.error(f"missing file {src / name}")
    if not report.ok:
        return report
    manifest_text = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    manifest_path.write_text(manifest_text, encoding="utf-8")
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    with zipfile.ZipFile(tmp, "w") as archive:
        archive.writestr(zipfile.ZipInfo(MANIFEST, date_time=(2020, 1, 1, 0, 0, 0)), manifest_text, zipfile.ZIP_DEFLATED)
        for name in files:
            entry = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
            entry.external_attr = 0o644 << 16
            archive.writestr(entry, (src / name).read_bytes(), zipfile.ZIP_DEFLATED)
    tmp.replace(dest)
    final, _ = verify_package(dest)
    report.errors += final.errors
    report.warnings += final.warnings
    return report


def _print_report(report: Report) -> None:
    for message in report.warnings:
        print(f"warning: {message}")
    for message in report.errors:
        print(f"error: {message}")


def cmd_pack(args) -> int:
    src = Path(args.directory)
    dest = Path(args.output) if args.output else src.with_suffix(".beenut")
    report = build_package(src, dest)
    _print_report(report)
    if not report.ok:
        if dest.exists():
            dest.unlink()
        return 1
    print(f"packed {dest} ({dest.stat().st_size} bytes)")
    return 0


def cmd_verify(args) -> int:
    report, manifest = verify_package(Path(args.package))
    if manifest and isinstance(manifest, dict):
        name = manifest.get("name") or {}
        print(f"{manifest.get('id')} {manifest.get('version')}  {name.get('th', '')} / {name.get('en', '')}")
        classes = manifest.get("classes") or []
        print("classes: " + ", ".join(
            f"{c.get('id')}:{c.get('key')}" for c in classes if isinstance(c, dict)))
        for part in manifest.get("parts") or []:
            if isinstance(part, dict):
                print(f"part {part.get('id')}: {', '.join(map(str, part.get('classes') or []))}")
    _print_report(report)
    print("OK" if report.ok else "INVALID")
    return 0 if report.ok else 1


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")  # Thai names on Windows consoles
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("init", help="start a package folder from an ONNX model")
    p.add_argument("model")
    p.add_argument("-o", "--output", required=True, help="package folder to create")
    p.add_argument("--id", help="package id, e.g. stc.nut-washer")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_init)
    p = sub.add_parser("pack", help="fill checksums, validate and zip a package folder")
    p.add_argument("directory")
    p.add_argument("-o", "--output")
    p.set_defaults(func=cmd_pack)
    p = sub.add_parser("verify", help="check a .beenut file the way a device does")
    p.add_argument("package")
    p.set_defaults(func=cmd_verify)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
