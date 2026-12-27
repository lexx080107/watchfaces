"""Huawei HWT reader and resource extractor.

Supports Huawei Theme Studio v2 picture containers used by GT 2, GT 2 Pro,
GT 3/4, Watch 3/4, Watch Fit, Fit 2 and Band 6-10 generations. The reader
never writes into archive paths and applies size/entry limits to hostile ZIPs.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
import re
import struct
import zipfile
import xml.etree.ElementTree as ET

from PIL import Image
import numpy as np

VERSION = 2
RLE_MARKER = 0x23456789
RGB565 = 0xF565
ARGB8888 = 0x8888
MAX_ARCHIVE_BYTES = 64 * 1024 * 1024
MAX_UNPACKED_BYTES = 128 * 1024 * 1024
MAX_DECODED_IMAGE_BYTES = 128 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 4096
MAX_PICTURE_DIMENSION = 2048

SCREENS = {
    "HWHD01": (390, 390, "round", "Huawei Watch GT 2 42 mm"),
    "HWHD02": (454, 454, "round", "Huawei Watch GT 2 46 mm / GT 2 Pro"),
    "HWHD06": (280, 456, "rectangular", "Huawei Watch Fit / Watch D"),
    "HWHD07": (194, 368, "rectangular", "Huawei Band 6-10 / Watch Fit mini"),
    "HWHD11": (336, 480, "rectangular", "Huawei Watch Fit 2"),
    "HWHD09": (466, 466, "round", "Huawei Watch GT 3/4 / Watch 3/4"),
    "HWHD10": (320, 360, "rectangular", "Huawei kids watch"),
    "HWHD12": (240, 240, "square", "Huawei kids watch small"),
    "HWHD13": (408, 480, "rectangular", "Huawei Watch Fit 3-5 (experimental)"),
    "HWHD14": (286, 482, "rectangular", "Huawei Band 11 (experimental)"),
}

DRAW_BODIES = {3: "text", 4: "image", 5: "digit", 6: "number", 8: "hand", 9: "bar", 10: "arc"}
AMBIENT_FIELDS = {3: 7, 4: 5, 5: 6, 6: 13, 8: 9, 9: 6, 10: 12}


@dataclass
class HwtImage:
    index: int
    format: int
    width: int
    height: int
    raw: bytes
    image: Image.Image


@dataclass
class HwtLayer:
    name: str
    kind: str
    group: int
    layer_index: int
    images: list[int] = field(default_factory=list)
    default_images: list[int] = field(default_factory=list)
    sign_image: int | None = None
    source: int | None = None
    x: int = 0
    y: int = 0
    width: int = 0
    height: int = 0
    ambient_mode: int = 0
    font_code: int | None = None
    font_size: int | None = None
    align: int = 0
    color: tuple[int, int, int, int] | None = None
    pivot_x: int = 0
    pivot_y: int = 0
    start_angle: int = 0
    end_angle: int = 0
    radius: int = 0
    line_width: int = 0
    widget: bool = False
    invalid_image_references: list[str] = field(default_factory=list)
    unknown_fields: list[str] = field(default_factory=list)
    raw_fields: dict = field(default_factory=dict)


@dataclass
class HuaweiFace:
    path: Path
    title: str
    author: str
    screen_code: str
    width: int
    height: int
    shape: str
    device_name: str
    version: str
    layout: bytes
    preamble: bytes
    images: list[HwtImage]
    layers: list[HwtLayer]
    cover: Image.Image | None
    description: str
    warnings: list[str] = field(default_factory=list)
    archive_names: list[str] = field(default_factory=list)
    archive_resources: dict[str, bytes] = field(default_factory=dict)
    selectable_option_groups: int = 0
    has_xml_layout: bool = False
    has_separate_aod: bool = False
    widget_count: int = 0
    screen_experimental: bool = False
    unknown_layout_fields: list[str] = field(default_factory=list)

    @property
    def image_count(self) -> int:
        return len(self.images)

    @property
    def layer_count(self) -> int:
        return len(self.layers)

    def summary(self) -> str:
        kinds: dict[str, int] = {}
        for layer in self.layers:
            kinds[layer.kind] = kinds.get(layer.kind, 0) + 1
        parts = [f"{self.title or self.path.stem}", self.device_name,
                 f"Экран {self.width}×{self.height}", f"Изображений: {self.image_count}",
                 f"Слоёв: {self.layer_count}"]
        if kinds:
            parts.append("Типы: " + ", ".join(f"{k}: {v}" for k, v in sorted(kinds.items())))
        return "\n".join(parts)


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _xml_text(root: ET.Element, tag: str, default: str = "") -> str:
    for node in root.iter():
        if _local_tag(node.tag) == tag and node.text:
            return node.text.strip()
    return default


def _safe_zip_entries(data: bytes, label: str) -> dict[str, bytes]:
    if len(data) > MAX_ARCHIVE_BYTES:
        raise ValueError(f"{label}: архив больше 64 МБ.")
    try:
        archive = zipfile.ZipFile(BytesIO(data))
    except (zipfile.BadZipFile, OSError) as exc:
        raise ValueError(f"{label}: повреждённый ZIP/HWT архив: {exc}") from exc
    with archive:
        infos = archive.infolist()
        if len(infos) > MAX_ARCHIVE_ENTRIES:
            raise ValueError(f"{label}: слишком много файлов внутри архива.")
        total = sum(item.file_size for item in infos)
        if total > MAX_UNPACKED_BYTES:
            raise ValueError(f"{label}: распакованный объём превышает 128 МБ.")
        result: dict[str, bytes] = {}
        for info in infos:
            if info.is_dir():
                continue
            name = info.filename.replace("\\", "/")
            if name.startswith("/") or ".." in Path(name).parts:
                raise ValueError(f"{label}: небезопасный путь внутри архива.")
            if info.file_size > MAX_UNPACKED_BYTES:
                raise ValueError(f"{label}: слишком большой файл {name}.")
            payload = archive.read(info)
            result[name] = payload
    return result


def _read_varint(data: bytes, offset: int) -> tuple[int, int]:
    value = 0
    shift = 0
    while True:
        if offset >= len(data) or shift >= 70:
            raise ValueError("Повреждённое protobuf-описание HWT.")
        byte = data[offset]
        offset += 1
        value |= (byte & 0x7F) << shift
        shift += 7
        if byte < 0x80:
            if value & (1 << 63):
                value -= 1 << 64
            return value, offset


def parse_protobuf_fields(data: bytes) -> list[dict]:
    """Decode generic protobuf wire fields without requiring Huawei's private .proto."""
    fields: list[dict] = []
    offset = 0
    while offset < len(data):
        start = offset
        key, offset = _read_varint(data, offset)
        number, wire = key >> 3, key & 7
        if number <= 0:
            raise ValueError("Недопустимый номер protobuf-поля.")
        entry = {"field": number, "wire": wire, "value": None, "data": None}
        if wire == 0:
            entry["value"], offset = _read_varint(data, offset)
        elif wire == 1:
            if offset + 8 > len(data):
                raise ValueError("Обрезанное protobuf fixed64 поле.")
            entry["data"] = data[offset:offset + 8]
            offset += 8
        elif wire == 2:
            length, offset = _read_varint(data, offset)
            if length < 0 or offset + length > len(data):
                raise ValueError("Обрезанное protobuf message поле.")
            entry["data"] = data[offset:offset + length]
            offset += length
        elif wire == 5:
            if offset + 4 > len(data):
                raise ValueError("Обрезанное protobuf fixed32 поле.")
            entry["data"] = data[offset:offset + 4]
            offset += 4
        else:
            raise ValueError(f"Неизвестный protobuf wire type {wire}.")
        entry["raw"] = data[start:offset]
        fields.append(entry)
    return fields


def _all(fields: list[dict], number: int) -> list[dict]:
    return [item for item in fields if item["field"] == number]


def _num(fields: list[dict], number: int, default: int = 0) -> int:
    item = next((x for x in fields if x["field"] == number and x["wire"] == 0), None)
    return int(item["value"]) if item else default


def _sub(fields: list[dict], number: int, occurrence: int = 0) -> bytes | None:
    matches = [x for x in fields if x["field"] == number and x["wire"] == 2]
    return matches[occurrence]["data"] if occurrence < len(matches) else None


def _str(data: bytes | None) -> str:
    return data.decode("ascii", errors="replace") if data else ""


def _rect(data: bytes | None, with_size: bool = False) -> tuple[int, int, int, int]:
    if not data:
        return (0, 0, 0, 0)
    f = parse_protobuf_fields(data)
    return (_num(f, 1), _num(f, 2), _num(f, 3) if with_size else 0,
            _num(f, 4) if with_size else 0)


def _unrle_words(data: bytes, expected: int) -> bytes:
    if len(data) % 4:
        raise ValueError("HWT: RLE-поток не выровнен по 4 байтам.")
    words = struct.unpack(f"<{len(data) // 4}I", data) if data else ()
    result = bytearray()
    i = 0
    while i < len(words):
        word = words[i]
        if word == RLE_MARKER:
            if i + 2 >= len(words):
                raise ValueError("HWT: оборванная RLE-последовательность.")
            count = words[i + 2]
            if count > expected // 4 or len(result) + count * 4 > expected:
                raise ValueError("HWT: RLE-данные выходят за пределы изображения.")
            result.extend(struct.pack("<I", words[i + 1]) * count)
            i += 3
        else:
            result.extend(struct.pack("<I", word))
            i += 1
        if len(result) > expected:
            raise ValueError("HWT: распакованные пиксели превышают ожидаемый размер.")
    if len(result) != expected:
        raise ValueError(f"HWT: размер изображения неверен: ожидалось {expected}, получено {len(result)}.")
    return bytes(result)


def _decode_huawei_binary(data: bytes) -> tuple[bytes, bytes, list[HwtImage]]:
    if len(data) < 16:
        raise ValueError("Внутренний файл Huawei слишком короткий.")
    version, layout_len, table_len, data_len, reserved = struct.unpack_from("<HHIII", data, 0)
    if version not in (1, VERSION) or reserved != 0:
        raise ValueError(f"Неизвестная версия бинарного HWT: {version}.")
    layout_end = len(data) - table_len - data_len
    if layout_end < 16 or table_len % 8 or layout_end - 16 != layout_len or data_len < 8:
        raise ValueError("Повреждённый заголовок бинарного HWT.")
    layout = data[16:layout_end]
    table_start = layout_end
    pixel_data = data[len(data) - data_len:]
    preamble = pixel_data[:8]
    images: list[HwtImage] = []
    decoded_total = 0
    for index in range(table_len // 8):
        offset, size = struct.unpack_from("<II", data, table_start + index * 8)
        if offset < 8 or offset + size > len(pixel_data) or size < 8:
            raise ValueError(f"HWT: неверная запись таблицы изображения {index + 1}.")
        blob = pixel_data[offset:offset + size]
        marker, fmt, width, height = struct.unpack_from("<4H", blob, 0)
        if marker != 0x2345 or fmt not in (RGB565, ARGB8888):
            raise ValueError(f"HWT: неизвестный формат изображения {index + 1}.")
        if not (1 <= width <= MAX_PICTURE_DIMENSION and 1 <= height <= MAX_PICTURE_DIMENSION):
            raise ValueError(f"HWT: недопустимый размер изображения {width}×{height}.")
        bpp = 4 if fmt == ARGB8888 else 2
        expected = ((width * height * bpp + 3) // 4) * 4
        decoded_total += expected
        if decoded_total > MAX_DECODED_IMAGE_BYTES:
            raise ValueError("HWT: общий объём распакованных изображений превышает 128 МБ.")
        raw = _unrle_words(blob[8:], expected)
        if fmt == ARGB8888:
            image = Image.frombytes("RGBA", (width, height), raw[:width * height * 4], "raw", "BGRA")
        else:
            pixels = np.frombuffer(raw[:width * height * 2], dtype="<u2").reshape((height, width)).astype(np.uint32)
            r = (pixels >> 11) & 31
            g = (pixels >> 5) & 63
            b = pixels & 31
            rgba = np.empty((height, width, 4), dtype=np.uint8)
            rgba[..., 0] = ((r << 3) | (r >> 2)).astype(np.uint8)
            rgba[..., 1] = ((g << 2) | (g >> 4)).astype(np.uint8)
            rgba[..., 2] = ((b << 3) | (b >> 2)).astype(np.uint8)
            rgba[..., 3] = 255
            image = Image.fromarray(rgba, "RGBA")
        images.append(HwtImage(index, fmt, width, height, raw, image))
    return layout, preamble, images


def _image_index(raw_name: str) -> int | None:
    if not re.fullmatch(r"\d{3}", raw_name or ""):
        return None
    return int(raw_name) - 1


def _decode_layout(layout: bytes, images: list[HwtImage]) -> tuple[list[HwtLayer], list[str]]:
    root = parse_protobuf_fields(layout)
    result: list[HwtLayer] = []
    unknown_layout_fields: list[str] = []
    value_labels = {
        0: "Шаги", 1: "Калории", 2: "Пульс", 9: "Батарея", 12: "Часы", 13: "Минуты",
        17: "Дата", 26: "Стресс", 50: "AM/PM", 51: "Месяц", 52: "День недели",
        59: "Часы (десятки)", 60: "Часы (единицы)", 61: "Минуты (десятки)", 62: "Минуты (единицы)",
        63: "Секунды (десятки)", 64: "Секунды (единицы)", 70: "Дата (десятки)", 71: "Дата (единицы)",
        150: "Часовая стрелка", 151: "Часовая стрелка 24 ч", 153: "Минутная стрелка", 154: "Секундная стрелка",
        231: "Название дня", 232: "Название месяца", 233: "AM/PM",
    }
    if any(field["field"] != 1 for field in root):
        fields = sorted({field["field"] for field in root if field["field"] != 1})
        unknown_layout_fields.append("root protobuf fields: " + ", ".join(map(str, fields)))

    known_body_fields = {
        "text": {1, 2, 3, 4, 5, 7},
        "image": {1, 2, 5},
        "digit": {1, 2, 3, 6},
        "number": {1, 2, 3, 4, 5, 6, 13},
        "hand": {1, 2, 3, 4, 5, 6, 9},
        "bar": {1, 2, 3, 6},
        "arc": {1, 2, 3, 4, 5, 6, 7, 8, 12},
    }

    # Legacy GT/GT2 version-1 layouts use a different protobuf shape from
    # the version-2 Theme Studio layout. Detect the old digit-set records:
    # group label 6 -> field 8 -> field 10 (repeated 3-digit image names).
    legacy_groups = []
    for group_entry in _all(root, 1):
        gf = parse_protobuf_fields(group_entry["data"])
        label = _num(gf, 1)
        if label == 6 and any(_sub(parse_protobuf_fields(item["data"]), 10) is not None
                              for item in _all(gf, 8)):
            legacy_groups.append((label, gf))
    legacy_layout = bool(legacy_groups)

    if legacy_layout:
        for group_index, group_entry in enumerate(_all(root, 1)):
            gf = parse_protobuf_fields(group_entry["data"])
            label = _num(gf, 1)

            # Legacy static image placement: field 2 contains image name, X, Y.
            if label == 0:
                for layer_index, item in enumerate(_all(gf, 2)):
                    fields = parse_protobuf_fields(item["data"])
                    raw_name = _str(_sub(fields, 1))
                    image_index = _image_index(raw_name)
                    invalid = []
                    image_refs = []
                    if image_index is not None and 0 <= image_index < len(images):
                        image_refs = [image_index]
                        width, height = images[image_index].width, images[image_index].height
                    else:
                        width = height = 0
                        invalid = [raw_name]
                    result.append(HwtLayer(
                        name="Фоновое изображение", kind="image", group=0,
                        layer_index=layer_index, images=image_refs,
                        x=_num(fields, 2), y=_num(fields, 3),
                        width=width, height=height, invalid_image_references=invalid,
                        raw_fields={"legacy_type": 0},
                    ))

            # Legacy digit sequence: X, Y, value source, then image refs 0..9.
            elif label == 6:
                for layer_index, item in enumerate(_all(gf, 8)):
                    fields = parse_protobuf_fields(item["data"])
                    sequence_data = _sub(fields, 10)
                    if sequence_data is None:
                        result.append(HwtLayer(
                            name=f"Цифровой элемент {layer_index + 1}", kind="unknown",
                            group=1, layer_index=layer_index,
                            unknown_fields=["legacy digit record has no image sequence"],
                        ))
                        continue
                    sequence = parse_protobuf_fields(sequence_data)
                    # Huawei pads digit arrays with empty string slots. They
                    # are not broken image references and must not invalidate
                    # the ten real digit sprites.
                    raw_names = [
                        name for entry in sequence if entry["wire"] == 2
                        if (name := _str(entry["data"]))
                    ]
                    parsed = [_image_index(name) for name in raw_names]
                    refs = [value for value in parsed if value is not None and 0 <= value < len(images)]
                    invalid = [name for name, value in zip(raw_names, parsed)
                               if value is None or not (0 <= value < len(images))]
                    source = _num(fields, 3)
                    width = images[refs[0]].width if refs else 0
                    height = images[refs[0]].height if refs else 0
                    result.append(HwtLayer(
                        name=value_labels.get(source, f"Цифровой показатель {source}"),
                        kind="digit", group=1, layer_index=layer_index,
                        images=refs, source=source, x=_num(fields, 1),
                        y=_num(fields, 2), width=width, height=height,
                        invalid_image_references=invalid,
                        raw_fields={"legacy_type": 6, "source": source},
                    ))

            # Legacy rotary indicators (e.g. steps/battery ratios). The source
            # IDs are retained even though UTE has no confirmed rotary-ratio block.
            elif label == 2:
                for layer_index, item in enumerate(_all(gf, 4)):
                    fields = parse_protobuf_fields(item["data"])
                    raw_name = _str(_sub(fields, 1))
                    image_index = _image_index(raw_name)
                    refs = [image_index] if image_index is not None and 0 <= image_index < len(images) else []
                    invalid = [] if refs else ([raw_name] if raw_name else ["missing image reference"])
                    source = _num(fields, 14)
                    result.append(HwtLayer(
                        name=value_labels.get(source, f"Вращающийся индикатор {source}"),
                        kind="rotary", group=2, layer_index=layer_index,
                        images=refs, source=source,
                        x=_num(fields, 2), y=_num(fields, 3),
                        width=_num(fields, 4), height=_num(fields, 5),
                        pivot_x=_num(fields, 6), pivot_y=_num(fields, 7),
                        start_angle=_num(fields, 10), end_angle=_num(fields, 11),
                        invalid_image_references=invalid,
                        raw_fields={"legacy_type": 2, "source": source},
                    ))

            # Legacy native text/data fields: position, size, RGB, data source,
            # alignment, font/style and alpha. Unknown source/font codes remain
            # visible in the report rather than silently disappearing.
            elif label == 3:
                for layer_index, item in enumerate(_all(gf, 5)):
                    fields = parse_protobuf_fields(item["data"])
                    source = _num(fields, 8)
                    color = (
                        max(0, min(255, _num(fields, 5))),
                        max(0, min(255, _num(fields, 6))),
                        max(0, min(255, _num(fields, 7))),
                        max(0, min(255, _num(fields, 12, 255))),
                    )
                    result.append(HwtLayer(
                        name=value_labels.get(source, f"Текст / показатель {source}"),
                        kind="text", group=3, layer_index=layer_index,
                        source=source, x=_num(fields, 1), y=_num(fields, 2),
                        width=_num(fields, 3), height=_num(fields, 4),
                        color=color, align=_num(fields, 9),
                        font_code=_num(fields, 11),
                        raw_fields={"legacy_type": 3, "source": source},
                    ))
        return result, unknown_layout_fields

    def read_layer(layer_data: bytes, group: int, index: int, is_widget: bool = False) -> None:
        lf = parse_protobuf_fields(layer_data)
        content = next((f for f in lf if f["wire"] == 2 and f["field"] >= 3), None)
        if not content:
            result.append(HwtLayer(f"Слой {index + 1}", "unknown", group, index, widget=is_widget,
                                   unknown_fields=[f"layer wrapper fields: {sorted({x['field'] for x in lf})}"]))
            return
        kind = DRAW_BODIES.get(content["field"], "unknown")
        body = parse_protobuf_fields(content["data"])
        source_field = {"text": 5, "digit": 3, "number": 5, "bar": 3, "hand": 6, "arc": 8}.get(kind)
        source = _num(body, source_field) if source_field else None
        raw_image_names = (
            [_str(x["data"]) for x in _all(body, 1) if x["wire"] == 2]
            if kind in {"image", "digit", "number", "hand", "bar", "arc"} else []
        )
        parsed_image_names = [_image_index(name) for name in raw_image_names]
        image_names = [x for x in parsed_image_names if x is not None and 0 <= x < len(images)]
        invalid_image_references = [
            name for name, index_value in zip(raw_image_names, parsed_image_names)
            if index_value is None or not (0 <= index_value < len(images))
        ]
        x = y = w = h = 0
        pivot_x = pivot_y = 0
        align = _num(body, 4)
        font_code = font_size = None
        color = None
        start_angle = end_angle = radius = line_width = 0
        if kind == "text":
            x, y, w, h = _rect(_sub(body, 1), True)
            font_code = _num(body, 3)
            font_size = {
                33: 18, 34: 20, 35: 22, 36: 24, 37: 26, 38: 32, 39: 36, 40: 42,
                41: 18, 42: 20, 43: 22, 44: 24, 45: 26, 46: 32, 47: 36, 48: 42,
                49: 24, 50: 22, 51: 26, 52: 22, 53: 22, 54: 24, 55: 26, 56: 22, 57: 22,
                127: 20, 128: 23, 129: 26, 130: 28, 131: 30, 132: 38, 133: 48,
                134: 20, 135: 23, 136: 26, 137: 28, 138: 30, 139: 38, 140: 48,
                141: 28, 142: 16, 143: 32, 144: 22, 145: 38,
                146: 20, 147: 22, 148: 23, 149: 26, 150: 34, 151: 60, 152: 82,
                153: 13, 154: 15, 155: 18, 156: 22, 157: 30, 158: 34, 159: 68,
                160: 20, 161: 26, 162: 30, 163: 22, 164: 30, 165: 18, 166: 24,
                167: 34, 168: 34, 169: 30, 172: 36, 173: 38, 174: 36,
            }.get(font_code)
            color_data = _sub(body, 2)
            if color_data:
                cf = parse_protobuf_fields(color_data)
                color = (
                    max(0, min(255, _num(cf, 1, 0))),
                    max(0, min(255, _num(cf, 2, 0))),
                    max(0, min(255, _num(cf, 3, 0))),
                    max(0, min(255, _num(cf, 4, 255))),
                )
                extra_color_fields = sorted({f["field"] for f in cf if f["field"] not in {1, 2, 3, 4}})
                if extra_color_fields:
                    unknown_layout_fields.append(f"{f'layer {index + 1} color'} protobuf fields: {extra_color_fields}")
            name = value_labels.get(source, f"Текст / показатель {source}")
        elif kind == "image":
            x, y, _, _ = _rect(_sub(body, 2))
            if image_names:
                im = images[image_names[0]]
                w, h = im.width, im.height
            name = "Изображение"
        elif kind in ("digit", "number"):
            rect_field = 2 if kind == "digit" else 3
            x, y, _, _ = _rect(_sub(body, rect_field))
            if image_names:
                im = images[image_names[0]]
                w, h = im.width, im.height
                if kind == "number":
                    places = {0: 5, 1: 4, 2: 3, 9: 3}.get(source, 2)
                    if align == 1:
                        x -= (w * places) // 2
                        y -= h // 2
                    w *= places
            name = value_labels.get(source, f"Числовой блок {source}")
        elif kind == "hand":
            x, y, w, h = _rect(_sub(body, 2), True)
            pivot_x, pivot_y, _, _ = _rect(_sub(body, 3))
            start_angle, end_angle = _num(body, 4), _num(body, 5)
            name = value_labels.get(source, "Стрелка")
        elif kind in ("bar", "arc"):
            x, y, w, h = _rect(_sub(body, 2), True)
            radius, line_width = _num(body, 4), _num(body, 5)
            start_angle, end_angle = _num(body, 6), _num(body, 7)
            name = value_labels.get(source, "Индикатор")
        else:
            name = f"Неподдерживаемый элемент {content['field']}"
        default_names = []
        sign_image = None
        if kind == "number":
            raw_defaults = [_str(x["data"]) for x in _all(body, 2) if x["wire"] == 2]
            parsed_defaults = [_image_index(name) for name in raw_defaults]
            default_names = [x for x in parsed_defaults if x is not None and 0 <= x < len(images)]
            invalid_image_references.extend(
                name for name, index_value in zip(raw_defaults, parsed_defaults)
                if index_value is None or not (0 <= index_value < len(images))
            )
            raw_sign = _str(_sub(body, 6))
            if raw_sign:
                sign_image = _image_index(raw_sign)
                if sign_image is None or not (0 <= sign_image < len(images)):
                    invalid_image_references.append(raw_sign)
                    sign_image = None
        unknown_fields: list[str] = []
        known = known_body_fields.get(kind, set())
        body_extra = sorted({field["field"] for field in body if field["field"] not in known})
        if body_extra:
            unknown_fields.append("body protobuf fields: " + ", ".join(map(str, body_extra)))
        wrapper_extra = sorted({field["field"] for field in lf if field is not content and field["field"] not in {1, 2}})
        if wrapper_extra:
            unknown_fields.append("layer wrapper fields: " + ", ".join(map(str, wrapper_extra)))
        result.append(HwtLayer(
            name=name, kind=kind, group=group, layer_index=index, images=image_names,
            default_images=default_names, sign_image=sign_image,
            source=source, x=x, y=y, width=w, height=h,
            ambient_mode=_num(body, AMBIENT_FIELDS.get(content["field"], 0)) if AMBIENT_FIELDS.get(content["field"]) else 0,
            font_code=font_code, font_size=font_size, align=align, color=color, pivot_x=pivot_x, pivot_y=pivot_y,
            start_angle=start_angle, end_angle=end_angle, radius=radius, line_width=line_width,
            widget=is_widget, invalid_image_references=invalid_image_references, unknown_fields=unknown_fields,
            raw_fields={"draw_type": content["field"], "body_field": content["field"], "source": source},
        ))

    for group_index, group_entry in enumerate(_all(root, 1)):
        gf = parse_protobuf_fields(group_entry["data"])
        group_unknown = sorted({field["field"] for field in gf if field["field"] not in {1, 2, 3, 4, 5, 7, 8}})
        if group_unknown:
            unknown_layout_fields.append(f"group {group_index + 1} protobuf fields: {group_unknown}")
        label = _num(gf, 1)
        for layer_index, layer_entry in enumerate(_all(gf, 5)):
            read_layer(layer_entry["data"], label, layer_index)
        options = _all(gf, 7)
        if options:
            wanted = _num(gf, 3)
            option_index = next((i for i, opt in enumerate(options) if _num(parse_protobuf_fields(opt["data"]), 1) == wanted), 0)
            of = parse_protobuf_fields(options[option_index]["data"])
            option_unknown = sorted({field["field"] for field in of if field["field"] not in {1, 2}})
            if option_unknown:
                unknown_layout_fields.append(f"group {group_index + 1} style option protobuf fields: {option_unknown}")
            for layer_index, layer_entry in enumerate(_all(of, 2)):
                read_layer(layer_entry["data"], label, layer_index)
        for container_index, container in enumerate(_all(gf, 8)):
            cf = parse_protobuf_fields(container["data"])
            container_unknown = sorted({field["field"] for field in cf if field["field"] not in {1, 2, 5, 6, 7, 8}})
            if container_unknown:
                unknown_layout_fields.append(f"group {group_index + 1} widget {container_index + 1} protobuf fields: {container_unknown}")
            for layer_index, layer_entry in enumerate(_all(cf, 6)):
                read_layer(layer_entry["data"], label, layer_index, is_widget=True)
    return result, unknown_layout_fields


def _load_cover(payload: bytes) -> Image.Image | None:
    try:
        with Image.open(BytesIO(payload)) as source:
            # Keep phone previews bounded before converting to RGBA.
            if source.width > 8192 or source.height > 8192 or source.width * source.height > 16_000_000:
                source.thumbnail((4096, 4096), Image.Resampling.LANCZOS)
            return source.convert("RGBA")
    except Exception:
        return None


def _find_cover(entries: dict[str, bytes], inner_entries: dict[str, bytes], images: list[HwtImage],
                screen_size: tuple[int, int], layers: list[HwtLayer]) -> Image.Image | None:
    candidates = (
        "preview/cover.jpg", "preview/cover.jpeg", "preview/cover.png", "cover.jpg", "screen.jpg",
        "preview.jpg", "preview/preview.jpg", "preview/cover.webp",
    )
    combined = {**entries, **inner_entries}
    for name in candidates:
        payload = next((v for k, v in combined.items() if k.lower() == name), None)
        if payload:
            cover = _load_cover(payload)
            if cover is not None:
                return cover
    # GT3/GT4 nested packages keep the full-screen composite as A100_000.png.
    for key, payload in inner_entries.items():
        if key.lower().endswith("/a100_000.png") or key.lower() == "a100_000.png":
            im = _load_cover(payload)
            if im is not None and im.width >= screen_size[0] and im.height >= screen_size[1]:
                return im
    # If there is an actual full-screen background picture, prefer it over a phone screenshot.
    sw, sh = screen_size
    for layer in layers:
        if layer.kind == "image" and layer.group == 0 and layer.images:
            im = images[layer.images[0]].image
            if im.width >= sw * 0.85 and im.height >= sh * 0.85:
                return im.copy()
    return None


def _count_widget_containers(layout: bytes) -> int:
    """Count tap containers, excluding legacy type-6 digit-sequence elements."""
    try:
        root = parse_protobuf_fields(layout)
        count = 0
        for group in _all(root, 1):
            fields = parse_protobuf_fields(group["data"])
            if _num(fields, 1) == 6:
                continue
            count += len(_all(fields, 8))
        return count
    except Exception:
        return 0


def _count_selectable_option_groups(layout: bytes) -> int:
    """Count layout groups that contain selectable style variants."""
    try:
        root = parse_protobuf_fields(layout)
        count = 0
        for group in _all(root, 1):
            fields = parse_protobuf_fields(group["data"])
            if _all(fields, 7):
                count += 1
        return count
    except Exception:
        return 0


def open_hwt(path: str | Path) -> HuaweiFace:
    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    if source.stat().st_size > MAX_ARCHIVE_BYTES:
        raise ValueError("HWT больше допустимого размера 64 МБ.")
    entries = _safe_zip_entries(source.read_bytes(), "HWT")
    xml_data = entries.get("description.xml")
    bin_data = entries.get("com.huawei.watchface")
    if not xml_data or not bin_data:
        raise ValueError("Это не Huawei HWT: отсутствует description.xml или com.huawei.watchface.")
    try:
        xml_root = ET.fromstring(xml_data)
    except ET.ParseError as exc:
        raise ValueError(f"Повреждён description.xml: {exc}") from exc
    code = _xml_text(xml_root, "screen")
    title = _xml_text(xml_root, "title", source.stem)
    author = _xml_text(xml_root, "author") or _xml_text(xml_root, "designer")
    version = _xml_text(xml_root, "version")
    has_separate_aod = False
    has_xml_layout = False
    if bin_data.startswith(b"PK\x03\x04"):
        inner_entries = _safe_zip_entries(bin_data, "Внутренний Huawei package")
        has_separate_aod = any(name.lower().endswith("aod.bin") for name in inner_entries)
        has_xml_layout = any(name.lower().endswith("watch_face_config.xml") for name in inner_entries)
        bin_data = inner_entries.get("watchface.bin", b"")
        if not bin_data:
            if any(name.endswith("watch_face_config.xml") for name in inner_entries):
                raise ValueError("Этот Huawei HWT содержит только XML-разметку без watchface.bin; формат пока нельзя безопасно портировать.")
            raise ValueError("Во внутреннем Huawei package отсутствует watchface.bin.")
    else:
        inner_entries = {}
    archive_resources = {
        f"outer/{name}": payload for name, payload in entries.items()
        if name != "com.huawei.watchface"
    }
    if inner_entries:
        archive_resources.update({f"inner/{name}": payload for name, payload in inner_entries.items()})
    else:
        archive_resources["inner/watchface.bin"] = bin_data
    layout, preamble, images = _decode_huawei_binary(bin_data)
    layers, unknown_layout_fields = _decode_layout(layout, images)
    screen = SCREENS.get(code)
    warnings: list[str] = []
    if screen:
        width, height, shape, device_name = screen
    else:
        # Unknown screen code: use the largest image layer only as a tentative screen size.
        candidates = [images[i] for layer in layers if layer.kind == "image" for i in layer.images]
        if not candidates:
            raise ValueError(f"Неизвестный экран Huawei {code!r}, невозможно определить разрешение.")
        largest = max(candidates, key=lambda x: x.width * x.height)
        width, height = largest.width, largest.height
        shape = "round" if abs(width - height) <= 2 else "rectangular"
        device_name = f"Huawei (экран {code or 'неизвестен'}, экспериментально)"
        warnings.append("Неизвестный код экрана: разрешение определено по крупнейшему изображению, требуется проверка.")
    screen_experimental = (screen is None) or code in {"HWHD13", "HWHD14"}
    if code in {"HWHD13", "HWHD14"}:
        warnings.append("Этот код экрана Huawei помечен как экспериментальный: бинарный профиль ещё не подтверждён на реальном устройстве.")
    cover = _find_cover(entries, inner_entries, images, (width, height), layers)
    if cover is None:
        warnings.append("В HWT не найдено обложки полного циферблата; будет использован фон из бинарных ресурсов или его нужно собрать вручную.")
    return HuaweiFace(
        path=source, title=title, author=author, screen_code=code, width=width, height=height,
        shape=shape, device_name=device_name, version=version, layout=layout, preamble=preamble,
        images=images, layers=layers, cover=cover, description=_xml_text(xml_root, "description"),
        warnings=warnings, archive_names=sorted(archive_resources.keys()),
        archive_resources=archive_resources,
        selectable_option_groups=_count_selectable_option_groups(layout),
        has_xml_layout=has_xml_layout, has_separate_aod=has_separate_aod,
        widget_count=_count_widget_containers(layout), screen_experimental=screen_experimental,
        unknown_layout_fields=unknown_layout_fields,
    )


def extract_hwt(path: str | Path, destination: str | Path) -> dict:
    """Extract decoded PNG resources plus a machine-readable layer manifest."""
    face = open_hwt(path)
    target = Path(destination).expanduser().resolve()
    target.mkdir(parents=True, exist_ok=True)
    asset_dir = target / "images"
    asset_dir.mkdir(exist_ok=True)
    for image in face.images:
        image.image.save(asset_dir / f"{image.index + 1:03d}.png", optimize=True)
    if face.cover:
        face.cover.save(target / "cover.png", optimize=True)
    extras_dir = target / "extras"
    extras_dir.mkdir(exist_ok=True)
    extra_manifest = []
    for index, (source_name, payload) in enumerate(sorted(face.archive_resources.items()), 1):
        basename = Path(source_name.replace("\\", "/")).name or "resource.bin"
        safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", basename).strip("._") or "resource.bin"
        stored_name = f"{index:04d}_{safe_name}"
        (extras_dir / stored_name).write_bytes(payload)
        import hashlib
        extra_manifest.append({
            "source_name": source_name, "file": f"extras/{stored_name}",
            "size": len(payload), "sha256": hashlib.sha256(payload).hexdigest(),
        })
    manifest = {
        "source": face.path.name, "title": face.title, "author": face.author,
        "screen_code": face.screen_code, "screen": {"width": face.width, "height": face.height,
                    "shape": face.shape, "device": face.device_name,
                    "experimental": face.screen_experimental},
        "image_count": face.image_count,
        "images": [{"index": im.index, "file": f"images/{im.index + 1:03d}.png",
                    "width": im.width, "height": im.height, "format": hex(im.format)} for im in face.images],
        "layers": [{"name": layer.name, "kind": layer.kind, "group": layer.group,
                    "images": [i + 1 for i in layer.images], "source": layer.source,
                    "x": layer.x, "y": layer.y, "width": layer.width, "height": layer.height,
                    "ambient_mode": layer.ambient_mode, "font_code": layer.font_code,
                    "font_size": layer.font_size, "align": layer.align,
                    "default_images": [i + 1 for i in layer.default_images],
                    "sign_image": layer.sign_image + 1 if layer.sign_image is not None else None,
                    "invalid_image_references": list(layer.invalid_image_references),
                    "unknown_fields": list(layer.unknown_fields),
                    "widget": layer.widget} for layer in face.layers],
        "extra_resources": extra_manifest,
        "unknown_layout_fields": list(face.unknown_layout_fields),
        "warnings": face.warnings,
    }
    import json
    (target / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest
