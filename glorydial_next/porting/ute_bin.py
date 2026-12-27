"""Writer and self-checker for the target GloryFit/UTE BIN layout (compression V3/V4).

The 24-byte descriptor/header layout and pixel codecs are based on the
open-source GloryDial Studio engine. V3 is used by default because it is
widely supported by the target format and its frame container is verified.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import struct
import zlib

from lz4.block import compress as lz4_compress, decompress as lz4_decompress
from PIL import Image
import numpy as np

HEADER_SIZE = 24
DESCRIPTOR_SIZE = 24
TERMINATOR = b"\x00\x00"
METHOD_RGB565 = 2
METHOD_ARGB6666 = 3
MAX_FILE_SIZE = 1024 * 1024
MAX_DIMENSION = 4096


@dataclass
class UteBlock:
    type_id: int
    x: int
    y: int
    frames: list[Image.Image]
    animation_speed: int = 0
    black_is_transparent: bool = True
    arrow_full_length: int = 0
    arrow_length_to_center: int = 0
    arrow_width: int = 0

    @property
    def width(self) -> int:
        return self.frames[0].width if self.frames else 0

    @property
    def height(self) -> int:
        return self.frames[0].height if self.frames else 0


def _pack_rgb565(image: Image.Image) -> bytes:
    rgb = np.asarray(image.convert("RGB"), dtype=np.uint32)
    r = (rgb[..., 0] * 31 + 127) // 255
    g = (rgb[..., 1] * 63 + 127) // 255
    b = (rgb[..., 2] * 31 + 127) // 255
    value = (r << 11) | (g << 5) | b
    return value.astype("<u2").tobytes()


def _pack_argb6666(image: Image.Image) -> bytes:
    rgba = np.asarray(image.convert("RGBA"), dtype=np.uint32)
    a = (rgba[..., 3] * 63 + 127) // 255
    r = (rgba[..., 0] * 63 + 127) // 255
    g = (rgba[..., 1] * 63 + 127) // 255
    b = (rgba[..., 2] * 63 + 127) // 255
    packed = (a << 18) | (r << 12) | (g << 6) | b
    out = np.empty((*packed.shape, 3), dtype=np.uint8)
    out[..., 0] = packed & 0xFF
    out[..., 1] = (packed >> 8) & 0xFF
    out[..., 2] = (packed >> 16) & 0xFF
    return out.tobytes()


def _frame_bytes(image: Image.Image, offset: int, version: int) -> bytes:
    rgba = image.convert("RGBA")
    alpha = np.asarray(rgba.getchannel("A"))
    if np.any(alpha < 255):
        method = METHOD_ARGB6666
        raw = _pack_argb6666(rgba)
        flag = 1
    else:
        method = METHOD_RGB565
        raw = _pack_rgb565(rgba)
        flag = 0
    compressed = bytes(lz4_compress(raw, mode="fast", store_size=False))
    header = bytearray(20)
    struct.pack_into("<IHH", header, 0, offset, rgba.width, rgba.height)
    header[8] = flag
    header[9] = method
    struct.pack_into("<I", header, 12, len(compressed))
    header[16:18] = b"\x02\x01"
    header[18:20] = b"\x00\x00" if version == 4 else b"\xCC\xCC"
    return bytes(header) + compressed


def _descriptor(block: UteBlock, start_address: int) -> bytes:
    if not (1 <= len(block.frames) <= 255):
        raise ValueError(f"Блок {block.type_id}: число кадров должно быть от 1 до 255.")
    for frame in block.frames:
        if frame.size != (block.width, block.height):
            raise ValueError(f"Блок {block.type_id}: все кадры должны иметь одинаковый размер.")
    for label, value in (("ArrowFullLength", block.arrow_full_length),
                          ("ArrowLengthToCenter", block.arrow_length_to_center),
                          ("ArrowWidth", block.arrow_width)):
        if not 0 <= int(value) <= 255:
            raise ValueError(f"{label}={value}: допустим диапазон 0-255.")
    if not (0 <= block.type_id <= 0xFFFF and 1 <= block.width <= MAX_DIMENSION and 1 <= block.height <= MAX_DIMENSION):
        raise ValueError(f"Блок {block.type_id}: тип или размер не помещается в поля BIN.")
    if not (0 <= block.x <= 0xFFFF and 0 <= block.y <= 0xFFFF):
        raise ValueError(f"Блок {block.type_id}: координаты X/Y должны быть в диапазоне 0–65535.")
    if not (0 <= block.animation_speed <= 0xFFFF):
        raise ValueError(f"Блок {block.type_id}: скорость анимации вне диапазона BIN.")
    result = bytearray(DESCRIPTOR_SIZE)
    struct.pack_into("<HHIHHHH", result, 0, block.type_id, block.width, start_address,
                     block.height, block.x, block.y, block.animation_speed)
    result[16] = len(block.frames)
    result[17] = 0 if block.black_is_transparent else 1
    result[21] = block.arrow_full_length & 0xFF
    result[22] = block.arrow_length_to_center & 0xFF
    result[23] = block.arrow_width & 0xFF
    return bytes(result)


def compile_ute_bin(blocks: list[UteBlock], width: int, height: int, version: int = 3) -> bytes:
    """Compile a valid V3/V4 UTE/GloryFit BIN from semantic image blocks."""
    if version not in (3, 4):
        raise ValueError("Экспорт портирования поддерживает версии BIN V3 и V4.")
    if not (16 <= width <= MAX_DIMENSION and 16 <= height <= MAX_DIMENSION):
        raise ValueError(f"Разрешение экрана должно быть в диапазоне 16–{MAX_DIMENSION} px.")
    if width % 2:
        raise ValueError("Для целевого BIN V3/V4 ширина экрана должна быть чётной.")
    ids = [block.type_id for block in blocks]
    if len(blocks) > 255:
        raise ValueError("Целевой BIN поддерживает не более 255 блоков.")
    if any(type_id == 0 for type_id in ids):
        raise ValueError("Тип блока 0 зарезервирован как признак конца списка.")
    if len(ids) != len(set(ids)):
        raise ValueError("В BIN нельзя записать два независимых блока с одинаковым типом.")
    ordered = sorted(blocks, key=lambda item: item.type_id)
    if not ordered or not any(item.type_id == 17 for item in ordered):
        raise ValueError("Для циферблата необходим блок Background (тип 17).")
    descriptors: list[bytes] = []
    resources = bytearray()
    cursor = HEADER_SIZE + len(ordered) * DESCRIPTOR_SIZE + len(TERMINATOR)
    for block in ordered:
        if block.width % 2:
            raise ValueError(f"Блок {block.type_id}: V3/V4 требует чётную ширину изображения (получено {block.width}).")
        descriptors.append(_descriptor(block, cursor))
        for frame in block.frames:
            chunk = _frame_bytes(frame, cursor, version)
            resources.extend(chunk)
            cursor += len(chunk)
    payload = b"".join(descriptors) + TERMINATOR + bytes(resources)
    header = bytearray(HEADER_SIZE)
    header[:4] = b".BIN"
    struct.pack_into("<I", header, 4, len(payload))
    struct.pack_into("<I", header, 8, zlib.crc32(payload) & 0xFFFFFFFF)
    struct.pack_into("<HH", header, 12, width, height)
    header[16:20] = bytes((0, 1, 0xFF, version))
    header[20] = len(ordered) & 0xFF
    header[21:24] = b"\xFF\xFF\xFF"
    result = bytes(header) + payload
    if len(result) > MAX_FILE_SIZE:
        raise ValueError(f"Получился BIN размером {len(result) / 1024:.1f} КБ — лимит формата 1024 КБ.")
    verify_ute_bin(result)
    return result


def verify_ute_bin(data: bytes) -> dict:
    """Strictly verify header, CRC, descriptors and every V3/V4 image frame."""
    if len(data) < HEADER_SIZE:
        raise ValueError("BIN слишком короткий.")
    if len(data) > MAX_FILE_SIZE:
        raise ValueError("BIN превышает допустимый размер 1024 КБ.")
    if data[:4] != b".BIN":
        raise ValueError("Неверная сигнатура целевого BIN.")
    width, height = struct.unpack_from("<HH", data, 12)
    if not (16 <= width <= MAX_DIMENSION and 16 <= height <= MAX_DIMENSION) or width % 2:
        raise ValueError("Разрешение экрана в заголовке BIN недопустимо.")
    version = data[19]
    if version not in (3, 4):
        raise ValueError("Неизвестная версия целевого BIN.")
    if data[16:19] != bytes((0, 1, 0xFF)) or data[21:24] != b"\xFF\xFF\xFF":
        raise ValueError("В заголовке BIN неверные служебные байты.")
    payload = data[HEADER_SIZE:]
    declared_size, expected_crc = struct.unpack_from("<II", data, 4)
    if declared_size != len(payload):
        raise ValueError("Размер BIN в заголовке не совпадает с фактическим.")
    if (zlib.crc32(payload) & 0xFFFFFFFF) != expected_crc:
        raise ValueError("CRC32 целевого BIN не совпадает.")

    block_count = data[20]
    if not (1 <= block_count <= 255):
        raise ValueError("В заголовке BIN указано недопустимое количество блоков.")
    descriptor_start = HEADER_SIZE
    data_start = descriptor_start + block_count * DESCRIPTOR_SIZE + len(TERMINATOR)
    if data_start > len(data) or data[data_start - 2:data_start] != TERMINATOR:
        raise ValueError("Список блоков BIN повреждён или не имеет терминатора.")

    descriptors = []
    seen_ids: set[int] = set()
    offset = descriptor_start
    for _ in range(block_count):
        type_id, image_width, start, image_height, x, y, speed = struct.unpack_from(
            "<HHIHHHH", data, offset
        )
        count = data[offset + 16]
        if type_id == 0 or type_id in seen_ids:
            raise ValueError(f"В BIN обнаружен нулевой или повторяющийся тип блока {type_id}.")
        seen_ids.add(type_id)
        if count == 0:
            raise ValueError(f"Блок {type_id} не содержит кадров.")
        if not (1 <= image_width <= MAX_DIMENSION and image_width % 2 == 0
                and 1 <= image_height <= MAX_DIMENSION):
            raise ValueError(f"Блок {type_id}: недопустимые размеры кадров.")
        if start < data_start or start >= len(data):
            raise ValueError(f"Блок {type_id}: адрес ресурсов находится вне области изображений.")
        descriptors.append({"type_id": type_id, "width": image_width, "height": image_height,
                            "start": start, "x": x, "y": y, "count": count,
                            "black_is_transparent": data[offset + 17] == 0,
                            "arrow": tuple(data[offset + 21:offset + 24])})
        offset += DESCRIPTOR_SIZE

    if 17 not in seen_ids:
        raise ValueError("В BIN отсутствует обязательный фоновый блок Background (17).")

    # This writer emits a contiguous, non-deduplicated resource stream. Check exact
    # descriptor/frame ordering so an internally consistent CRC cannot hide bad offsets.
    cursor = data_start
    for descriptor in descriptors:
        if descriptor["start"] != cursor:
            raise ValueError(f"Блок {descriptor['type_id']}: адрес кадров не совпадает с последовательностью ресурсов BIN.")
        pos = cursor
        for _ in range(descriptor["count"]):
            if pos + 20 > len(data):
                raise ValueError("Обрезан заголовок кадра BIN.")
            frame_start = struct.unpack_from("<I", data, pos)[0]
            frame_w, frame_h = struct.unpack_from("<HH", data, pos + 4)
            flag = data[pos + 8]
            method = data[pos + 9]
            if method not in (METHOD_RGB565, METHOD_ARGB6666):
                raise ValueError(f"Блок {descriptor['type_id']}: неизвестный метод изображения {method}.")
            compressed_size = struct.unpack_from("<I", data, pos + 12)[0]
            end = pos + 20 + compressed_size
            if frame_start != pos or flag != (1 if method == METHOD_ARGB6666 else 0):
                raise ValueError("Заголовок кадра BIN повреждён или несовместим с форматом пикселей.")
            if not (1 <= frame_w <= MAX_DIMENSION and frame_w % 2 == 0
                    and 1 <= frame_h <= MAX_DIMENSION):
                raise ValueError("Размер кадра BIN недопустим.")
            if end > len(data) or frame_w != descriptor["width"] or frame_h != descriptor["height"]:
                raise ValueError("Размер кадра или длина ресурса BIN повреждены.")
            expected = frame_w * frame_h * (3 if method == METHOD_ARGB6666 else 2)
            if data[pos + 16:pos + 18] != b"\x02\x01":
                raise ValueError("В кадре BIN повреждён завершающий маркер.")
            expected_tail = b"\x00\x00" if version == 4 else b"\xCC\xCC"
            if data[pos + 18:pos + 20] != expected_tail:
                raise ValueError("В кадре BIN неверный маркер версии V3/V4.")
            raw = lz4_decompress(data[pos + 20:end], uncompressed_size=expected)
            if len(raw) != expected:
                raise ValueError("После LZ4 кадр BIN имеет неверный размер.")
            pos = end
        cursor = pos
    if cursor != len(data):
        raise ValueError("После последнего кадра в BIN обнаружены лишние или неучтённые данные.")
    return {"width": width, "height": height, "version": version,
            "block_count": len(descriptors), "blocks": descriptors,
            "size": len(data), "crc32_ok": True}


def decode_ute_bin_frames(data: bytes) -> dict[int, list[Image.Image]]:
    """Decode every verified V3/V4 frame back to RGBA for round-trip QA.

    This is also used after compilation so a BIN is not accepted merely because
    its CRC and compressed frame lengths look plausible.
    """
    summary = verify_ute_bin(data)
    frames_by_block: dict[int, list[Image.Image]] = {}
    for block in summary["blocks"]:
        position = block["start"]
        decoded: list[Image.Image] = []
        for _ in range(block["count"]):
            width, height = struct.unpack_from("<HH", data, position + 4)
            method = data[position + 9]
            compressed_size = struct.unpack_from("<I", data, position + 12)[0]
            end = position + 20 + compressed_size
            expected = width * height * (3 if method == METHOD_ARGB6666 else 2)
            raw = lz4_decompress(data[position + 20:end], uncompressed_size=expected)
            if method == METHOD_RGB565:
                pixels = np.frombuffer(raw, dtype="<u2").reshape((height, width)).astype(np.uint32)
                rgba = np.empty((height, width, 4), dtype=np.uint8)
                r = (pixels >> 11) & 0x1F
                g = (pixels >> 5) & 0x3F
                b = pixels & 0x1F
                rgba[..., 0] = (r * 255 // 31).astype(np.uint8)
                rgba[..., 1] = (g * 255 // 63).astype(np.uint8)
                rgba[..., 2] = (b * 255 // 31).astype(np.uint8)
                rgba[..., 3] = 255
            else:
                packed = np.frombuffer(raw, dtype=np.uint8).reshape((height, width, 3)).astype(np.uint32)
                value = packed[..., 0] | (packed[..., 1] << 8) | (packed[..., 2] << 16)
                rgba = np.empty((height, width, 4), dtype=np.uint8)
                rgba[..., 0] = (((value >> 12) & 0x3F) * 255 // 63).astype(np.uint8)
                rgba[..., 1] = (((value >> 6) & 0x3F) * 255 // 63).astype(np.uint8)
                rgba[..., 2] = ((value & 0x3F) * 255 // 63).astype(np.uint8)
                rgba[..., 3] = (((value >> 18) & 0x3F) * 255 // 63).astype(np.uint8)
            decoded.append(Image.fromarray(rgba, "RGBA"))
            position = end
        frames_by_block[block["type_id"]] = decoded
    return frames_by_block
