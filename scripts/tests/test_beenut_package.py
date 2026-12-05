"""Tests for scripts/beenut_package.py. Run: python -m unittest discover scripts/tests"""

import copy
import hashlib
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import beenut_package as bp  # noqa: E402


def _varint(value: int) -> bytes:
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        out.append(byte | (0x80 if value else 0))
        if not value:
            return bytes(out)


def _len_field(number: int, payload: bytes) -> bytes:
    return _varint(number << 3 | 2) + _varint(len(payload)) + payload


def _int_field(number: int, value: int) -> bytes:
    return _varint(number << 3) + _varint(value)


def fake_onnx(names=("nut", "washer"), size=640) -> bytes:
    """Smallest ModelProto the reader accepts: metadata + one NCHW input."""
    dims = b"".join(_len_field(1, _int_field(1, d)) for d in (1, 3, size, size))
    tensor = _len_field(2, dims)  # shape
    value_info = _len_field(1, b"images") + _len_field(2, _len_field(1, tensor))
    graph = _len_field(11, value_info)
    meta = {"task": "detect", "imgsz": f"[{size}, {size}]",
            "names": "{" + ", ".join(f"{i}: '{n}'" for i, n in enumerate(names)) + "}"}
    props = b"".join(_len_field(14, _len_field(1, k.encode()) + _len_field(2, v.encode())) for k, v in meta.items())
    return _int_field(1, 8) + _len_field(7, graph) + props


def manifest_for(model: bytes) -> dict:
    return {
        "format": "beenut.model",
        "format_version": 1,
        "id": "test.nut-washer",
        "version": "1.0.0",
        "name": {"th": "น็อตและแหวนรอง", "en": "Nuts and washers"},
        "author": {"name": "Test"},
        "license": "MIT",
        "model": {"file": "model.onnx", "sha256": hashlib.sha256(model).hexdigest(), "size": len(model),
                  "engine": "onnx", "task": "detect", "input": {"width": 640, "height": 640, "color": "RGB"}},
        "classes": [
            {"id": 0, "key": "nut", "name": {"th": "น็อต", "en": "Nut"}, "color": "#F59E0B"},
            {"id": 1, "key": "washer", "name": {"th": "แหวนรอง", "en": "Washer"}},
        ],
        "parts": [
            {"id": "all", "name": {"th": "ทั้งหมด", "en": "All"}, "classes": ["nut", "washer"]},
            {"id": "nut_only", "name": {"th": "น็อต", "en": "Nuts"}, "classes": ["nut"]},
        ],
        "defaults": {"confidence_threshold": 0.65, "nms_threshold": 0.7, "exposure_mode": "highlight"},
    }


def write_zip(path: Path, entries: dict) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)


class OnnxReaderTest(unittest.TestCase):
    def test_reads_names_and_size(self):
        info = bp.read_onnx(fake_onnx(("hex_nut", "flat_washer"), 320))
        self.assertEqual(info.class_names, ["hex_nut", "flat_washer"])
        self.assertEqual(info.input_size, (320, 320))
        self.assertEqual(info.inputs[0], ("images", [1, 3, 320, 320]))

    def test_rejects_non_onnx(self):
        with self.assertRaises(ValueError):
            bp.read_onnx(b"not a model at all")


class ManifestTest(unittest.TestCase):
    def setUp(self):
        self.model = fake_onnx()
        self.manifest = manifest_for(self.model)

    def errors(self, manifest):
        return bp.validate_manifest(manifest).errors

    def test_valid(self):
        report = bp.validate_manifest(self.manifest)
        self.assertEqual(report.errors, [])

    def test_class_ids_follow_order(self):
        m = copy.deepcopy(self.manifest)
        m["classes"][1]["id"] = 5
        self.assertTrue(any("classes[1].id" in e for e in self.errors(m)))

    def test_part_must_use_known_class(self):
        m = copy.deepcopy(self.manifest)
        m["parts"][1]["classes"] = ["bolt"]
        self.assertTrue(any("unknown class key 'bolt'" in e for e in self.errors(m)))

    def test_required_fields(self):
        for key in ("id", "version", "name", "author", "license", "model", "classes", "parts"):
            m = copy.deepcopy(self.manifest)
            del m[key]
            self.assertTrue(self.errors(m), key)

    def test_bad_values(self):
        cases = [
            ("id", "Bad ID"), ("version", "1.0"), ("format_version", 2),
            ("name", {"fr": "écrou"}), ("license", ""),
        ]
        for key, value in cases:
            m = copy.deepcopy(self.manifest)
            m[key] = value
            self.assertTrue(self.errors(m), key)
        m = copy.deepcopy(self.manifest)
        m["model"]["file"] = "../model.onnx"
        self.assertTrue(any("model.file" in e for e in self.errors(m)))
        m = copy.deepcopy(self.manifest)
        m["defaults"]["confidence_threshold"] = 1.5
        self.assertTrue(any("confidence_threshold" in e for e in self.errors(m)))

    def test_substring_keys_warn(self):
        m = copy.deepcopy(self.manifest)
        m["classes"][1]["key"] = "wing_nut"
        m["parts"][0]["classes"] = ["nut", "wing_nut"]
        report = bp.validate_manifest(m)
        self.assertEqual(report.errors, [])
        self.assertTrue(any("substring" in w for w in report.warnings))


class PackageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.model = fake_onnx()
        self.manifest = manifest_for(self.model)

    def tearDown(self):
        self.tmp.cleanup()

    def package(self, manifest=None, extra=None, model=None):
        path = self.dir / "p.beenut"
        entries = {"manifest.json": json.dumps(manifest or self.manifest, ensure_ascii=False),
                   "model.onnx": model if model is not None else self.model}
        entries.update(extra or {})
        write_zip(path, entries)
        return path

    def test_valid_package(self):
        report, manifest = bp.verify_package(self.package())
        self.assertEqual(report.errors, [])
        self.assertEqual(manifest["id"], "test.nut-washer")

    def test_checksum_mismatch(self):
        report, _ = bp.verify_package(self.package(model=self.model + b"\x00"))
        self.assertTrue(any("sha256" in e for e in report.errors))

    def test_classes_must_match_model(self):
        model = fake_onnx(("washer", "nut"))
        m = manifest_for(model)
        report, _ = bp.verify_package(self.package(manifest=m, model=model))
        self.assertTrue(any("do not match" in e for e in report.errors))

    def test_input_size_must_match_model(self):
        model = fake_onnx(size=320)
        report, _ = bp.verify_package(self.package(manifest=manifest_for(model), model=model))
        self.assertTrue(any("model expects 320x320" in e for e in report.errors))

    def test_unsafe_paths_and_missing_manifest(self):
        report, _ = bp.verify_package(self.package(extra={"../evil.sh": b"x"}))
        self.assertTrue(any("unsafe path" in e for e in report.errors))
        path = self.dir / "empty.beenut"
        write_zip(path, {"model.onnx": self.model})
        report, _ = bp.verify_package(path)
        self.assertTrue(any("manifest.json missing" in e for e in report.errors))

    def test_not_a_zip(self):
        path = self.dir / "x.beenut"
        path.write_bytes(b"hello")
        report, _ = bp.verify_package(path)
        self.assertFalse(report.ok)

    def test_icon_must_be_png(self):
        m = copy.deepcopy(self.manifest)
        m["icon"] = "icon.png"
        report, _ = bp.verify_package(self.package(manifest=m, extra={"icon.png": b"GIF89a"}))
        self.assertTrue(any("not a PNG" in e for e in report.errors))

    def test_init_then_pack_roundtrip(self):
        src = self.dir / "model.onnx"
        src.write_bytes(self.model)
        folder = self.dir / "pkg"
        self.assertEqual(bp.main(["init", str(src), "-o", str(folder), "--id", "test.round-trip"]), 0)
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual([c["key"] for c in manifest["classes"]], ["nut", "washer"])
        manifest["author"]["name"] = "Test"
        manifest["license"] = "MIT"
        (folder / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        out = self.dir / "rt.beenut"
        with _quiet():
            self.assertEqual(bp.main(["pack", str(folder), "-o", str(out)]), 0)
            self.assertEqual(bp.main(["verify", str(out)]), 0)
        with zipfile.ZipFile(out) as archive:
            self.assertEqual(archive.namelist()[0], "manifest.json")


class _quiet:
    def __enter__(self):
        self._stdout = sys.stdout
        sys.stdout = io.StringIO()

    def __exit__(self, *exc):
        sys.stdout = self._stdout


if __name__ == "__main__":
    unittest.main()
