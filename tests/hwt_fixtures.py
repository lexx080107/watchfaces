from __future__ import annotations

from io import BytesIO
import struct
import zipfile

from PIL import Image

MARKER = 0x23456789


def varint(value: int) -> bytes:
    out = bytearray()
    while value > 0x7F:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    out.append(value)
    return bytes(out)


def vint(field: int, value: int) -> bytes:
    return varint(field << 3) + varint(value)


def blob(field: int, value: bytes) -> bytes:
    return varint((field << 3) | 2) + varint(len(value)) + value


def rle_words(raw: bytes) -> bytes:
    words = struct.unpack(f"<{len(raw)//4}I", raw)
    out = []
    i = 0
    while i < len(words):
        j = i
        while j < len(words) and words[j] == words[i]:
            j += 1
        count = j - i
        if count >= 4 or words[i] == MARKER:
            out.extend((MARKER, words[i], count))
        else:
            out.extend([words[i]] * count)
        i = j
    return struct.pack(f"<{len(out)}I", *out)


def build_hwt(path, *, include_hand=False, include_bar=False, include_text=False, include_number=False, include_background=True, off_center_hand=False, text_without_alpha=False, invalid_image_ref=False, include_overlay=False, text_font_code=33, text_align=0, screen_code="HWHD01", unknown_body_field=False, unknown_group_field=False, unknown_root_field=False):
    width = height = 16
    # Opaque dark-blue BGRA pixels in the Huawei's ARGB8888 picture payload.
    raw = bytes((0x78, 0x33, 0x11, 0xFF)) * (width * height)
    image_blobs = [struct.pack("<4H", 0x2345, 0x8888, width, height) + rle_words(raw)]
    if include_hand:
        hand_raw = bytes((0x10, 0x10, 0x10, 0xFF)) * (6 * 12)
        image_blobs.append(struct.pack("<4H", 0x2345, 0x8888, 6, 12) + rle_words(hand_raw))
    table_rows = []
    image_offset = 8
    for image_blob in image_blobs:
        table_rows.append((image_offset, len(image_blob)))
        image_offset += len(image_blob)
    table = b"".join(struct.pack("<2I", offset, size) for offset, size in table_rows)
    data = b"\x55\x55\x55\x55\x01\x00\x00\x01" + b"".join(image_blobs)

    point = vint(1, 0) + vint(2, 0)
    image_body = blob(1, b"001") + (blob(1, b"999") if invalid_image_ref else b"") + blob(2, point) + vint(5, 0)
    if unknown_body_field:
        image_body += vint(99, 123)
    image_layer = vint(1, 0) + vint(2, 1) + blob(4, image_body)
    group_layers = [image_layer] if include_background else []
    if include_text:
        text_rect = vint(1, 24) + vint(2, 32) + vint(3, 110) + vint(4, 24)
        text_color = vint(1, 245) + vint(2, 245) + vint(3, 245)
        if not text_without_alpha:
            text_color += vint(4, 255)
        text_body = blob(1, text_rect) + blob(2, text_color) + vint(3, text_font_code) + vint(4, text_align) + vint(5, 52) + vint(7, 0)
        text_layer = vint(1, 0) + vint(2, 3) + blob(3, text_body)
        group_layers.append(text_layer)
    if include_hand:
        rect = vint(1, 5) + vint(2, 5) + vint(3, 6) + vint(4, 12)
        pivot = vint(1, 1 if off_center_hand else 3) + vint(2, 10)
        hand_body = blob(1, b"002") + blob(2, rect) + blob(3, pivot) + vint(4, 0) + vint(5, 360) + vint(6, 150)
        group_layers.append(vint(1, 0) + vint(2, 5) + blob(8, hand_body))
    if include_number:
        rect = vint(1, 24) + vint(2, 30) + vint(3, 100) + vint(4, 20)
        number_body = blob(1, b"001") + blob(2, b"001") + blob(3, rect) + vint(4, 0) + vint(5, 0) + blob(6, b"001")
        group_layers.append(vint(1, 0) + vint(2, 6) + blob(6, number_body))
    if include_bar:
        rect = vint(1, 1) + vint(2, 1) + vint(3, 12) + vint(4, 3)
        bar_body = blob(1, b"001") + blob(2, rect) + vint(3, 163)
        group_layers.append(vint(1, 1) + vint(2, 6) + blob(9, bar_body))
    group = vint(1, 0) + b"".join(blob(5, item) for item in group_layers)
    if unknown_group_field:
        group += vint(99, 1)
    groups = [blob(1, group)]
    if include_overlay:
        overlay_body = blob(1, b"001") + blob(2, point) + vint(5, 0)
        overlay_layer = vint(1, 0) + vint(2, 1) + blob(4, overlay_body)
        overlay_group = vint(1, 1) + blob(5, overlay_layer)
        groups.append(blob(1, overlay_group))
    layout = b"".join(groups) + (vint(99, 1) if unknown_root_field else b"")
    binary = struct.pack("<HHIII", 2, len(layout), len(table), len(data), 0) + layout + table + data

    cover = Image.new("RGB", (64, 64), (17, 51, 120))
    b = BytesIO(); cover.save(b, format="JPEG")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("description.xml", f"""<?xml version=\"1.0\"?><HwTheme><title>Тест Huawei</title><author>Тестовый автор</author><screen>{screen_code}</screen><version>3.5.1</version></HwTheme>""")
        archive.writestr("com.huawei.watchface", binary)
        archive.writestr("preview/cover.jpg", b.getvalue())
    return path


def wrap_as_nested_package(source_path, target_path, *, include_aod=False, include_xml_layout=True):
    """Convert a direct fixture HWT into the nested Huawei package variant."""
    with zipfile.ZipFile(source_path, "r") as outer:
        description = outer.read("description.xml")
        binary = outer.read("com.huawei.watchface")
        cover = outer.read("preview/cover.jpg")
    inner_buffer = BytesIO()
    with zipfile.ZipFile(inner_buffer, "w", zipfile.ZIP_DEFLATED) as inner:
        inner.writestr("watchface.bin", binary)
        if include_xml_layout:
            inner.writestr("watch_face_config.xml", "<?xml version='1.0'?><watchface></watchface>")
        if include_aod:
            inner.writestr("aod.bin", b"AOD test sidecar")
    with zipfile.ZipFile(target_path, "w", zipfile.ZIP_DEFLATED) as outer:
        outer.writestr("description.xml", description)
        outer.writestr("com.huawei.watchface", inner_buffer.getvalue())
        outer.writestr("preview/cover.jpg", cover)
    return target_path
