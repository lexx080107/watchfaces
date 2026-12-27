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

from glorydial_next.porting.huawei_hwt import open_hwt, parse_protobuf_fields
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
    print(f"\n===== {path.name} =====")
    if sample_name == "2.hwt":
        # Version 1 stores layer wrappers differently from version 2. Print a
        # bounded wire-level outline to identify the actual nested draw message.
        root_fields = parse_protobuf_fields(face.layout)
        groups = [field for field in root_fields if field["field"] == 1 and field["wire"] == 2]
        for group_number, group_entry in enumerate(groups, 1):
            group_fields = parse_protobuf_fields(group_entry["data"])
            layer_entries = [field for field in group_fields if field["field"] == 5 and field["wire"] == 2]
            widget_entries = [field for field in group_fields if field["field"] == 8 and field["wire"] == 2]
            print("V1_GROUP_SHAPE:", json.dumps({
                "group": group_number,
                "fields": [{"field": x["field"], "wire": x["wire"], "value": x["value"],
                            "length": len(x["data"]) if x["data"] is not None else None}
                           for x in group_fields],
                "layers": len(layer_entries), "widgets": len(widget_entries),
            }, ensure_ascii=True))
            samples = [("layer", x["data"]) for x in layer_entries[:1]]
            samples.extend(
                (f"container_field_{field['field']}", field["data"])
                for field in group_fields
                if field["field"] in {2, 4, 8} and field["wire"] == 2
            )
            for sample_kind, sample_data in samples:
                try:
                    nested = parse_protobuf_fields(sample_data)
                    print("V1_NESTED_SHAPE:", json.dumps({
                        "group": group_number, "kind": sample_kind,
                        "fields": [{"field": x["field"], "wire": x["wire"], "value": x["value"],
                                    "length": len(x["data"]) if x["data"] is not None else None,
                                    "prefix": x["data"][:24].hex() if x["data"] is not None else None}
                                   for x in nested],
                    }, ensure_ascii=True))
                    for child in nested:
                        if child["wire"] == 2 and child["data"]:
                            try:
                                subfields = parse_protobuf_fields(child["data"])
                                if subfields:
                                    print("V1_DEEP_SHAPE:", json.dumps({
                                        "group": group_number, "kind": sample_kind,
                                        "parent_field": child["field"],
                                        "fields": [{"field": x["field"], "wire": x["wire"],
                                                    "value": x["value"],
                                                    "text": x["data"].decode("ascii", "replace")
                                                            if x["data"] is not None else None}
                                                   for x in subfields],
                                    }, ensure_ascii=True))
                            except Exception:
                                pass
                except Exception as exc:
                    print("V1_NESTED_ERROR:", group_number, sample_kind, type(exc).__name__, str(exc))
        if sample_name == "2.hwt":
            print("V1_IMAGE_DIMENSIONS:", json.dumps([
                {"index": im.index + 1, "width": im.width, "height": im.height,
                 "format": im.format} for im in face.images
            ], ensure_ascii=True))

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
            "pivot": [layer.pivot_x, layer.pivot_y],
            "angles": [layer.start_angle, layer.end_angle],
            "radius": layer.radius, "line_width": layer.line_width,
            "font_code": layer.font_code, "font_size": layer.font_size,
            "align": layer.align, "ambient": layer.ambient_mode,
            "widget": layer.widget, "unknown": layer.unknown_fields,
            "invalid_refs": layer.invalid_image_references,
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
