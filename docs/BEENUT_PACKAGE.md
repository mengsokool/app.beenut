# มาตรฐานไฟล์โมเดล BeeNut (`.beenut`) — เวอร์ชัน 1

ไฟล์ `.beenut` คือ "แพ็กเกจโมเดล" หนึ่งไฟล์ที่มีทุกอย่างที่เครื่อง BeeNut ต้องใช้เพื่อนับชิ้นงานชนิดใหม่:
ตัวโมเดล AI, รายชื่อคลาสพร้อมชื่อไทย/อังกฤษ, ประเภทชิ้นงานที่ให้ผู้ใช้เลือก และค่าแนะนำ
เครื่องเปิดไฟล์นี้ ตรวจว่าถูกต้องและไม่เสียหาย แล้วติดตั้งได้เลย โดยไม่ต้องแก้ config ด้วยมือ

ใช้สำหรับ: แจกโมเดลผ่าน USB, ดาวน์โหลดจาก marketplace, และสำรองโมเดลที่เทรนเอง

| | |
|---|---|
| นามสกุลไฟล์ | `.beenut` |
| MIME type | `application/vnd.beenut.model+zip` |
| รูปแบบ | ZIP (stored หรือ deflate) |
| ข้อมูลหลัก | `manifest.json` (UTF-8 JSON) |
| เครื่องมือ | `python scripts/beenut_package.py init / pack / verify` |
| Schema | [`docs/schemas/beenut-manifest-v1.schema.json`](schemas/beenut-manifest-v1.schema.json) |
| ตัวอย่างจริง | [`docs/examples/stc.nut-washer.manifest.json`](examples/stc.nut-washer.manifest.json) |

## 1. โครงสร้างไฟล์

```
stc.nut-washer-1.0.0.beenut   (ZIP)
├── manifest.json     ต้องมี — อยู่ที่ราก ควรเป็นไฟล์แรกใน ZIP, ไม่เกิน 64 KB
├── model.onnx        ต้องมี — ชื่อ/ตำแหน่งตาม manifest.model.file
├── icon.png          ไม่บังคับ — PNG สี่เหลี่ยมจัตุรัส แนะนำ 256×256, ไม่เกิน 256 KB
├── README.md         ไม่บังคับ — คำอธิบายเพิ่มเติม, วิธีเก็บข้อมูล, ข้อจำกัด
└── LICENSE           ไม่บังคับ — ข้อความสัญญาอนุญาตฉบับเต็ม
```

กฎของ ZIP (เครื่องต้องปฏิเสธไฟล์ที่ผิดข้อใดข้อหนึ่ง):

- path ต้องเป็นแบบ relative ใช้ `/` เท่านั้น ห้ามมี `..`, ห้ามขึ้นต้นด้วย `/`, ห้ามใช้ `\`
- ห้าม symlink, ห้ามเข้ารหัส, ห้ามชื่อไฟล์ซ้ำ
- ขนาดรวมหลังแตกไฟล์ไม่เกิน 200 MB
- ไฟล์อื่นที่ไม่อยู่ในรายการด้านบนจะถูกเพิกเฉย (เครื่องมือ `verify` จะเตือน)

## 2. `manifest.json`

```json
{
  "format": "beenut.model",
  "format_version": 1,
  "id": "stc.nut-washer",
  "version": "1.0.0",
  "name": { "th": "น็อตและแหวนรอง", "en": "Nuts and washers" },
  "description": { "th": "นับน็อตและแหวนรองบนถาดของเครื่อง BeeNut", "en": "Counts nuts and washers on the BeeNut tray." },
  "author": { "name": "BeeNut, Surin Technical College" },
  "license": "AGPL-3.0",
  "created": "2026-12-03",
  "model": {
    "file": "model.onnx",
    "sha256": "4eee5f6d…",
    "size": 9853282,
    "engine": "onnx",
    "task": "detect",
    "output_format": "auto",
    "input": { "width": 640, "height": 640, "color": "RGB" }
  },
  "classes": [
    { "id": 0, "key": "nut",    "name": { "th": "น็อต",    "en": "Nut" } },
    { "id": 1, "key": "washer", "name": { "th": "แหวนรอง", "en": "Washer" } }
  ],
  "parts": [
    { "id": "nut_washer_all", "name": { "th": "น็อตและแหวนรอง", "en": "Nuts and washers" }, "classes": ["nut", "washer"] },
    { "id": "nut_only",       "name": { "th": "น็อต",           "en": "Nuts" },             "classes": ["nut"] },
    { "id": "washer_only",    "name": { "th": "แหวนรอง",        "en": "Washers" },          "classes": ["washer"] }
  ],
  "defaults": { "confidence_threshold": 0.65, "nms_threshold": 0.7, "max_fps": 5, "stable_frames": 5, "exposure_mode": "highlight" }
}
```

### 2.1 ข้อมูลแพ็กเกจ

| ฟิลด์ | บังคับ | ความหมาย |
|---|---|---|
| `format` | ✓ | ต้องเป็น `"beenut.model"` |
| `format_version` | ✓ | `1` — เครื่องต้องปฏิเสธเวอร์ชันที่อ่านไม่ได้ |
| `id` | ✓ | รหัสถาวรของโมเดล ตัวพิมพ์เล็ก/ตัวเลข คั่นด้วย `.` `_` `-` ยาวไม่เกิน 64 เช่น `stc.nut-washer` ห้ามนำ id เดิมไปใช้กับโมเดลคนละตัว |
| `version` | ✓ | [Semantic version](https://semver.org) เช่น `1.0.0` — เทรนใหม่ด้วยคลาสเดิมให้ขึ้น minor/patch, เปลี่ยนคลาสให้ขึ้น major |
| `name` | ✓ | ชื่อที่แสดงบนเครื่อง (ข้อความ 2 ภาษา ดูข้อ 2.5) |
| `description` | | คำอธิบายสั้น ๆ |
| `author.name` | ✓ | ผู้สร้าง/ผู้เทรนโมเดล |
| `author.url` | | ลิงก์ `https://` |
| `license` | ✓ | สัญญาอนุญาต ใช้รหัส [SPDX](https://spdx.org/licenses/) หรือ `LicenseRef-…` ดูข้อ 5 |
| `created` | | วันที่เทรน/ส่งออกโมเดล (ISO 8601) |
| `min_app_version` | | เวอร์ชันแอป BeeNut ต่ำสุดที่ใช้แพ็กเกจนี้ได้ |
| `icon` | | path ของไฟล์ `.png` ในแพ็กเกจ |

### 2.2 `model`

| ฟิลด์ | บังคับ | ความหมาย |
|---|---|---|
| `file` | ✓ | path ของไฟล์ `.onnx` ในแพ็กเกจ |
| `sha256` | ✓ | SHA-256 ของไฟล์โมเดล (hex ตัวเล็ก) — `pack` ใส่ให้อัตโนมัติ |
| `size` | ✓ | ขนาดไฟล์โมเดลเป็นไบต์ — `pack` ใส่ให้อัตโนมัติ |
| `engine` | | `onnx` (ค่าเริ่มต้น) — เวอร์ชันนี้รองรับ ONNX อย่างเดียว |
| `task` | | `detect` (ค่าเริ่มต้น) — object detection แบบ YOLO |
| `output_format` | | `auto` (ค่าเริ่มต้น, เครื่องดูจาก shape เอง), `yolov8` (`[1, 4+คลาส, N]`), `yolo26-end2end` (`[1, N, 6]` ไม่ต้องทำ NMS) |
| `input.width` / `input.height` | ✓ | ขนาดภาพเข้าโมเดล ต้องตรงกับโมเดลจริง |
| `input.color` | | `RGB` (ค่าเริ่มต้น) — ค่าพิกเซล 0–1, NCHW, batch 1 |

### 2.3 `classes` — คลาสของโมเดล

รายการต้อง **เรียงตาม index ของ output โมเดล** และ `id` ต้องเท่ากับลำดับ (0, 1, 2, …)

| ฟิลด์ | บังคับ | ความหมาย |
|---|---|---|
| `id` | ✓ | index ของคลาสในโมเดล |
| `key` | ✓ | ชื่อคลาสแบบเครื่องอ่าน `snake_case` เช่น `hex_nut` — ถ้าโมเดลมี metadata `names` (เช่นโมเดลจาก Ultralytics) ต้องตรงกันทุกตัวและเรียงเหมือนกัน |
| `name` | ✓ | ชื่อที่แสดงบนหน้าจอ |
| `color` | | สีกรอบตรวจจับ `#RRGGBB` |

> ข้อควรระวัง: แอป BeeNut ถึงเวอร์ชัน 0.2.x จับคู่คลาสแบบ "มีคำนี้อยู่ในชื่อ" ดังนั้นถ้ามี `nut` กับ `wing_nut` ในโมเดลเดียวกัน ประเภท "nut" จะนับ `wing_nut` ไปด้วย — `verify` จะเตือนกรณีนี้ ให้ตั้งชื่อไม่ให้ซ้อนกัน เช่น `hex_nut` กับ `wing_nut`

### 2.4 `parts` — ประเภทชิ้นงานที่ผู้ใช้เลือก

แต่ละรายการคือหนึ่งตัวเลือกในเมนูประเภทชิ้นงานบนหน้าจอหลัก นับเฉพาะคลาสที่ระบุใน `classes`

| ฟิลด์ | บังคับ | ความหมาย |
|---|---|---|
| `id` | ✓ | `snake_case` ไม่ซ้ำในแพ็กเกจ |
| `name` | ✓ | ชื่อที่แสดงในเมนู |
| `classes` | ✓ | รายการ `key` ของคลาสที่นับรวมกัน (ต้องมีอยู่ใน `classes`) |

### 2.5 `defaults` — ค่าแนะนำ (ไม่บังคับ)

เครื่องนำไปตั้งค่าตอนติดตั้ง ผู้ใช้เปลี่ยนเองภายหลังได้

| ฟิลด์ | ช่วง | ความหมาย |
|---|---|---|
| `confidence_threshold` | 0.01–0.99 | ความมั่นใจขั้นต่ำที่นับเป็นชิ้นงาน |
| `nms_threshold` | 0.01–0.99 | IoU สำหรับตัดกรอบซ้ำ |
| `max_fps` | 1–30 | จำนวนภาพที่ AI ประมวลผลต่อวินาที |
| `stable_frames` | 1–30 | จำนวนภาพที่ใช้ยืนยันผลนับ |
| `exposure_mode` | `normal` / `highlight` / `shadows` | โหมดวัดแสงของกล้องที่ใช้ตอนเก็บข้อมูลเทรน — ควรตรงกับตอนใช้งานจริง |

### ข้อความ 2 ภาษา

ฟิลด์ข้อความที่แสดงผลเป็น object ที่มีคีย์ `th` และ/หรือ `en` (ต้องมีอย่างน้อยหนึ่ง แนะนำให้มีทั้งคู่)
เครื่องแสดงภาษาตามที่ผู้ใช้ตั้งไว้ ถ้าไม่มีภาษานั้นจะใช้อีกภาษาแทน

## 3. การตรวจสอบก่อนติดตั้ง (เครื่องต้องทำทุกข้อ)

1. เป็น ZIP ที่ถูกต้องและผ่านกฎข้อ 1
2. `manifest.json` เป็น UTF-8 JSON ผ่านเงื่อนไขในข้อ 2 และ schema
3. `format_version` เป็นเวอร์ชันที่เครื่องรองรับ และแอปไม่เก่ากว่า `min_app_version`
4. SHA-256 และขนาดของไฟล์โมเดลตรงกับ `model.sha256` / `model.size`
5. ไฟล์โมเดลเป็น ONNX ที่อ่านได้ ขนาด input ตรงกับ `model.input` และถ้ามี metadata `names` ต้องตรงกับ `classes[].key`
6. ถ้ามี `icon` ต้องเป็น PNG

`python scripts/beenut_package.py verify ไฟล์.beenut` ทำตามข้อ 1–6 ทั้งหมด (ยกเว้นเช็กเวอร์ชันแอป)
ถ้าข้อใดไม่ผ่าน เครื่องต้องไม่ติดตั้งและไม่แตะโมเดล/ค่าที่ใช้อยู่

## 4. การติดตั้งบนเครื่อง

- แตกไฟล์ไว้ที่ `/var/lib/beenut/models/<id>/<version>/` — เก็บเวอร์ชันเก่าไว้เพื่อย้อนกลับได้ ไม่ลบทับ
- ตั้งค่าใน `/etc/beenut/config.json` (สำรองไฟล์เดิมก่อนเสมอ):

| ค่าใน config | มาจาก |
|---|---|
| `model.model_path` | `<โฟลเดอร์ติดตั้ง>/<model.file>` |
| `model.engine`, `model.input_size` | `model.engine`, `model.input.width` |
| `model.confidence_threshold`, `model.nms_threshold`, `model.max_fps` | `defaults.*` (ถ้ามี) |
| `counting.stable_frames` | `defaults.stable_frames` (ถ้ามี) |
| `camera.exposure_mode` | `defaults.exposure_mode` (ถ้ามี, `normal` = `""`) |
| `counting.part_types[]` | `parts[]` → `id`, `name` (ภาษาของเครื่อง), `keywords` = `classes`, `class_names` = `{key: ชื่อไทย}`, `enabled: true` |
| `counting.selected_part_type` | `parts[0].id` |

## 5. สัญญาอนุญาต (license)

ต้องระบุเสมอ เพราะเป็นตัวกำหนดว่าขาย/แจกโมเดลได้แค่ไหน
โมเดลที่เทรนด้วย Ultralytics YOLO (เช่น YOLOv8/YOLO11/YOLO26) ใช้สัญญา **AGPL-3.0** ติดมาด้วย
ถ้าจะนำไปขายแบบปิดซอร์ส ต้องซื้อ Ultralytics Enterprise License หรือเทรนด้วยโครงข่ายที่ใช้สัญญาแบบอนุญาตกว้าง (เช่น MIT/Apache-2.0)

## 6. เครื่องมือ

```bash
# 1) เริ่มจากไฟล์ ONNX — ดึงชื่อคลาส ขนาดภาพ และ license จาก metadata ให้อัตโนมัติ
python scripts/beenut_package.py init best.onnx -o stc.nut-washer --id stc.nut-washer

# 2) แก้ stc.nut-washer/manifest.json: ชื่อไทย/อังกฤษ, author, parts, defaults
#    (ใส่ icon.png / README.md / LICENSE ในโฟลเดอร์ได้)

# 3) คำนวณ checksum ตรวจ และบีบเป็นไฟล์เดียว
python scripts/beenut_package.py pack stc.nut-washer -o stc.nut-washer-1.0.0.beenut

# 4) ตรวจไฟล์แบบเดียวกับที่เครื่องตรวจ
python scripts/beenut_package.py verify stc.nut-washer-1.0.0.beenut
```

ใช้แค่ Python 3.9+ ไม่ต้องติดตั้งไลบรารีเพิ่ม (อ่าน ONNX เองโดยไม่ใช้แพ็กเกจ `onnx`)
เทสต์: `python -m unittest discover -s scripts/tests`

## 7. แผนต่อไป (ยังไม่อยู่ในเวอร์ชัน 1)

- `signature` — ลายเซ็นดิจิทัลของ marketplace เพื่อยืนยันว่าไฟล์มาจากผู้ขายจริง (เวอร์ชัน 1 ป้องกันไฟล์เสียด้วย SHA-256 เท่านั้น ไม่ได้ป้องกันการปลอม)
- `engine: ncnn` / `hailo` สำหรับเครื่องที่มีตัวเร่ง AI
- `task: segment` / `obb` สำหรับชิ้นงานที่ต้องการรูปร่างหรือมุมหมุน
- ฟิลด์ใหม่ที่เพิ่มในอนาคตจะเป็นแบบไม่บังคับ เครื่องเวอร์ชัน 1 ต้องเพิกเฉยฟิลด์ที่ไม่รู้จัก ส่วนการเปลี่ยนแปลงที่ทำให้ของเดิมใช้ไม่ได้จะขึ้น `format_version: 2`
