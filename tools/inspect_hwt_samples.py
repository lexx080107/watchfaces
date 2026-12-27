"""Print a semantic inventory of the real Huawei HWT regression samples."""
from collections import Counter
from pathlib import Path
from io import BytesIO
import json
import struct
import sys
import zipfile

# GitHub Actions on Windows may use cp1252 for stdout. HWT metadata contains
# Russian names, so force UTF-8 before printing any decoded archive content.
for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")

# When executed as ``python tools/inspect_hwt_samples.py``, Python places
# tools/ (not the repository root) at sys.path[0]. Add the checkout root so
# the application package and sample archives resolve from any working dir.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from glorydial_next.porting.huawei_hwt import open_hwt
from glorydial_next.porting.converter import port_huawei_semantic

def print_binary_header(path: Path) -> None:
    """Show the embedded Huawei binary header even if the current parser rejects it."""
    try:
        with zipfile.ZipFile(path) as outer:
            payload = outer.read("com.huawei.watchface")
        if payload.startswith(b"PK\x03\x04"):
            with zipfile.ZipFile(BytesIO(payload)) as inner:
                name = next((n for n in inner.namelist()
                             if n.lower().endswith("watchface.bin")), None)
                if not name:
                    print("BINARY_HEADER: nested package has no watchface.bin")
                    return
                payload = inner.read(name)
        if len(payload) >= 16:
            values = struct.unpack_from("<HHIII", payload, 0)
            print("BINARY_HEADER:", json.dumps({
                "length": len(payload), "first16": payload[:16].hex(),
                "version": values[0], "layout_len": values[1],
                "table_len": values[2], "data_len": values[3],
                "reserved": values[4],
            }, ensure_ascii=True))
    except Exception as exc:
        print("BINARY_HEADER_ERROR:", type(exc).__name__, str(exc))


for sample_name in ("1.hwt", "2.hwt"):
    path = ROOT / sample_name
    if not path.is_file():
        print(f"MISSING: {path}")
        continue
    print(f"===== {path.name} =====")
    print_binary_header(path)
    try:
        face = open_hwt(path)
    except Exception as exc:
        print("HWT_PARSE_ERROR:", type(exc).__name__, str(exc))
        continue
    print(json.dumps({
        "title": face.title, "device": face.device_name, "screen_code": face.screen_code,
        "size": [face.width, face.height], "image_count": face.image_count,
        "layer_count": face.layer_count, "kinds": dict(Counter(x.kind for x in face.layers)),
        "option_groups": face.selectable_option_groups, "aod": face.has_separate_aod,
        "xml_layout": face.has_xml_layout, "widgets": face.widget_count,
        "unknown_layout_fields": face.unknown_layout_fields,
        "archive_names": face.archive_names,
    }, ensure_ascii=False, indent=2))
    for layer in face.layers:
        print(json.dumps({
            "index": layer.layer_index, "name": layer.name, "kind": layer.kind,
            "group": layer.group, "source": layer.source, "x": layer.x, "y": layer.y,
            "width": layer.width, "height": layer.height, "images": layer.images,
            "defaults": layer.default_images, "sign_image": layer.sign_image,
            "sign_size": ([face.images[layer.sign_image].width, face.images[layer.sign_image].height]
                          if layer.sign_image is not None and 0 <= layer.sign_image < len(face.images)
                          else None),
            "pivot": [layer.pivot_x, layer.pivot_y],
            "angles": [layer.start_angle, layer.end_angle],
            "radius": layer.radius, "line_width": layer.line_width,
            "font_code": layer.font_code, "font_size": layer.font_size,
            "align": layer.align, "ambient": layer.ambient_mode,
            "widget": layer.widget, "unknown": layer.unknown_fields,
            "invalid_refs": layer.invalid_image_references,
            "raw_fields": layer.raw_fields,
            "image_sizes": [
                [face.images[index].width, face.images[index].height]
                for index in layer.images if 0 <= index < len(face.images)
            ],
        }, ensure_ascii=False))
    try:
        result = port_huawei_semantic(face, allow_partial=True)
        print("BIN_BLOCKS:", json.dumps([
            {"type": b.type_id, "x": b.x, "y": b.y, "frames": len(b.frames),
             "size": [b.width, b.height], "arrow": [b.arrow_full_length,
             b.arrow_length_to_center, b.arrow_width]} for b in result.blocks
        ], ensure_ascii=False))
        print("REPORT:", result.report.as_text())
    except Exception as exc:
        print("CONVERSION_ERROR:", type(exc).__name__, str(exc))
