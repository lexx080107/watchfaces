"""Semantic and snapshot conversion from Huawei HWT to GloryFit/UTE BIN."""
from __future__ import annotations

from dataclasses import dataclass, field
import base64
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from glorydial_next.core.models import Project, Element
from glorydial_next.porting.huawei_hwt import HuaweiFace, HwtLayer, RGB565, open_hwt
from glorydial_next.porting.ute_bin import UteBlock, compile_ute_bin, verify_ute_bin

# Huawei dynamic value IDs to the closest native target block types.
NUMBER_BLOCKS = {
    0: 25, 1: 30, 2: 19, 9: 33, 12: 4, 13: 5, 17: 13, 51: 11, 52: 15,
    59: 57, 60: 58, 61: 59, 62: 60, 63: 61, 64: 62, 70: 65, 71: 66,
    231: 15, 232: 12, 233: 16, 50: 16,
}
DIGIT_BLOCKS = {
    0: 32, 1: 29, 2: 18, 9: 8, 12: 4, 13: 5, 17: 13, 51: 11, 52: 15,
    59: 57, 60: 58, 61: 59, 62: 60, 63: 61, 64: 62, 70: 65, 71: 66,
}
HAND_BLOCKS = {150: 1, 151: 1, 153: 2, 154: 3}
TEXT_BLOCKS = NUMBER_BLOCKS

PLACES = {0: 5, 1: 4, 2: 3, 9: 3, 12: 2, 13: 2, 17: 2, 51: 2}
VALUE_LIMITS = {59: 3, 60: 10, 61: 6, 62: 10, 63: 6, 64: 10, 70: 4, 71: 10}
WEEKDAYS_RU = ["ПН", "ВТ", "СР", "ЧТ", "ПТ", "СБ", "ВС"]
MONTHS_RU = ["ЯНВ", "ФЕВ", "МАР", "АПР", "МАЙ", "ИЮН", "ИЮЛ", "АВГ", "СЕН", "ОКТ", "НОЯ", "ДЕК"]
FONT_CODES = {
    # Huawei firmware font IDs are rendered into target glyph bitmaps. These
    # styles are local substitutes, not copies of Huawei's proprietary fonts.
    **{code: (size, "sans") for code, size in {
        33: 18, 34: 20, 35: 22, 36: 24, 37: 26, 38: 32, 39: 36, 40: 42,
        49: 24, 50: 22, 51: 26, 52: 22, 53: 22, 54: 24, 55: 26, 56: 22,
        127: 20, 128: 23, 129: 26, 130: 28, 131: 30, 132: 38, 133: 48,
        143: 32, 144: 22, 145: 38, 146: 20, 147: 22, 148: 23, 149: 26,
        169: 30, 172: 36, 173: 38,
    }.items()},
    **{code: (size, "condensed") for code, size in {
        41: 18, 42: 20, 43: 22, 44: 24, 45: 26, 46: 32, 47: 36, 48: 42,
        134: 20, 135: 23, 136: 26, 137: 28, 138: 30, 139: 38, 140: 48,
        174: 36, 160: 20, 161: 26, 162: 30,
    }.items()},
    **{code: (size, "bold") for code, size in {
        157: 30, 158: 34, 159: 68, 163: 22, 164: 30,
    }.items()},
    **{code: (size, "display") for code, size in {
        141: 28, 142: 16, 153: 13, 154: 15, 155: 18, 156: 22,
        165: 18, 166: 24, 167: 34, 168: 34,
    }.items()},
    57: (22, "italic"),
    150: (34, "sans"), 151: (60, "sans"), 152: (82, "sans"),
}


@dataclass
class PortingReport:
    source_title: str
    source_device: str
    source_size: tuple[int, int]
    target_size: tuple[int, int]
    supported: list[str] = field(default_factory=list)
    converted: list[str] = field(default_factory=list)
    unsupported: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    mode: str = "semantic"
    output_size: int = 0

    @property
    def is_lossless_semantic(self) -> bool:
        return self.mode == "semantic" and not self.unsupported and not self.warnings

    def as_text(self) -> str:
        lines = [f"Источник: {self.source_title}", f"Устройство Huawei: {self.source_device}",
                 f"Исходный экран: {self.source_size[0]}×{self.source_size[1]}",
                 f"Целевой экран: {self.target_size[0]}×{self.target_size[1]}",
                 f"Режим: {'Семантический перенос' if self.mode == 'semantic' else 'Статический снимок'}",
                 f"Перенесено объектов: {len(self.converted)}"]
        if self.unsupported:
            lines.append("Статус: частичный перенос — есть неподдерживаемые функции.")
        elif self.warnings:
            lines.append("Статус: перенос с предупреждениями — проверьте отчёт и результат на часах.")
        elif self.mode == "semantic":
            lines.append("Статус: неподдерживаемых элементов не обнаружено; проверьте файл на целевых часах.")
        else:
            lines.append("Статус: статический снимок, динамические функции отсутствуют.")
        if self.converted:
            lines.append("\nПреобразовано:")
            lines.extend(f"• {item}" for item in self.converted)
        if self.unsupported:
            lines.append("\nНе перенесено:")
            lines.extend(f"• {item}" for item in self.unsupported)
        if self.warnings:
            lines.append("\nПредупреждения:")
            lines.extend(f"• {item}" for item in self.warnings)
        if self.output_size:
            lines.append(f"\nРазмер BIN: {self.output_size / 1024:.1f} КБ")
        return "\n".join(lines)


@dataclass
class PortingResult:
    bin_data: bytes
    preview: Image.Image
    report: PortingReport
    blocks: list[UteBlock]


class PortingError(ValueError):
    def __init__(self, message: str, report: PortingReport | None = None):
        super().__init__(message)
        self.report = report


def _scaled_image(image: Image.Image, width: int, height: int) -> Image.Image:
    return image.convert("RGBA").resize((max(1, width), max(1, height)), Image.Resampling.LANCZOS)


def _even_width(image: Image.Image) -> Image.Image:
    if image.width % 2 == 0:
        return image
    out = Image.new("RGBA", (image.width + 1, image.height), (0, 0, 0, 0))
    out.alpha_composite(image.convert("RGBA"), (0, 0))
    return out


def _font_path(style: str = "sans") -> str | None:
    import os
    candidates: list[str] = []
    windir = os.environ.get("WINDIR", r"C:\Windows")
    fonts = Path(windir) / "Fonts"
    if style == "condensed":
        candidates += [str(fonts / "arialn.ttf"), str(fonts / "arialnb.ttf"),
                       str(fonts / "segoeui.ttf")]
    elif style == "bold":
        candidates += [str(fonts / "arialbd.ttf"), str(fonts / "segoeuib.ttf")]
    elif style == "italic":
        candidates += [str(fonts / "ariali.ttf"), str(fonts / "segoeuii.ttf")]
    elif style == "display":
        candidates += [str(fonts / "arialbd.ttf"), str(fonts / "segoeuib.ttf")]
    else:
        candidates += [str(fonts / "segoeui.ttf"), str(fonts / "arial.ttf")]
    candidates += [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    ]
    return next((p for p in candidates if Path(p).is_file()), None)


def _fit_text_frame(text: str, width: int, height: int, font_size: int,
                    color: tuple[int, int, int, int], font_style: str = "sans",
                    alignment: int = 1) -> Image.Image:
    width, height = max(4, width), max(8, height)
    font_size = max(6, min(font_size, height - 2, width * 2))
    font_file = _font_path(font_style)
    def load_font(size: int):
        if font_file:
            return ImageFont.truetype(font_file, size)
        try:
            return ImageFont.load_default(size=size)
        except TypeError:  # Pillow versions before scalable default fonts.
            return ImageFont.load_default()
    font = load_font(font_size)
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    while font_size > 6:
        bbox = draw.textbbox((0, 0), text, font=font)
        if bbox[2] - bbox[0] <= width - 4 and bbox[3] - bbox[1] <= height - 2:
            break
        font_size -= 1
        font = load_font(font_size)
    bbox = draw.textbbox((0, 0), text, font=font)
    text_width = bbox[2] - bbox[0]
    if alignment == 0:
        tx = 2 - bbox[0]
    elif alignment == 2:
        tx = width - 2 - bbox[2]
    else:
        tx = (width - text_width) // 2 - bbox[0]
    ty = (height - (bbox[3] - bbox[1])) // 2 - bbox[1]
    draw.text((tx, ty), text, font=font, fill=color)
    return image


def _text_glyphs(layer: HwtLayer, sx: float, sy: float) -> tuple[int, list[Image.Image], int, int] | None:
    source = layer.source
    if source not in TEXT_BLOCKS:
        return None
    block_id = TEXT_BLOCKS[source]
    default_size, style = FONT_CODES.get(layer.font_code or -1, (max(12, layer.height // 2), "sans"))
    font_size = layer.font_size or default_size
    font_size = max(8, round(font_size * min(sx, sy)))
    height = max(12, round((layer.height or font_size * 1.5) * sy))
    width_total = max(8, round((layer.width or font_size * 2) * sx))
    places = PLACES.get(source, 1)
    if source in (231, 232, 233, 50):
        places = 1
    cell_width = max(6, width_total // places)
    color = layer.color or (245, 245, 245, 255)
    if source in (52, 231):
        labels = WEEKDAYS_RU
    elif source in (232,):
        labels = MONTHS_RU
    elif source in (50, 233):
        labels = ["ДП", "ПП"]
    else:
        labels = [str(i) for i in range(10)]
        if source in VALUE_LIMITS:
            labels = [str(i) for i in range(VALUE_LIMITS[source])]
    glyph_width = cell_width if places > 1 else width_total
    glyph_alignment = 1 if places > 1 else layer.align
    frames = [_fit_text_frame(label, glyph_width, height, font_size, color, style,
                              glyph_alignment) for label in labels]
    return block_id, frames, cell_width if places > 1 else width_total, height


def _source_to_block(layer: HwtLayer) -> int | None:
    if layer.kind == "hand":
        return HAND_BLOCKS.get(layer.source)
    if layer.kind == "digit":
        return DIGIT_BLOCKS.get(layer.source)
    if layer.kind == "number":
        return NUMBER_BLOCKS.get(layer.source)
    return None


def _normalize_frames(images: list[Image.Image], sx: float, sy: float) -> list[Image.Image]:
    if not images:
        return []
    first_w = max(1, round(images[0].width * sx))
    first_h = max(1, round(images[0].height * sy))
    first_w += first_w % 2
    normalized = []
    for image in images:
        converted = _scaled_image(image, first_w, first_h)
        normalized.append(_even_width(converted))
    return normalized


def _alpha_composite_clipped(destination: Image.Image, source: Image.Image, x: int, y: int) -> None:
    """Composite even when a source layer extends beyond the target display."""
    left, top = max(0, x), max(0, y)
    right, bottom = min(destination.width, x + source.width), min(destination.height, y + source.height)
    if left >= right or top >= bottom:
        return
    crop = source.crop((left - x, top - y, right - x, bottom - y))
    destination.alpha_composite(crop, (left, top))


def _compose_static_layers(face: HuaweiFace, target_w: int, target_h: int,
                           sx: float, sy: float) -> tuple[Image.Image, Image.Image, list[str]]:
    background = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 255))
    overlay = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    warnings: list[str] = []
    for layer in face.layers:
        if layer.kind != "image" or not layer.images or layer.ambient_mode:
            continue
        source = face.images[layer.images[0]].image
        im = _scaled_image(source, max(1, round(source.width * sx)), max(1, round(source.height * sy)))
        x, y = round(layer.x * sx), round(layer.y * sy)
        if layer.group == 0:
            _alpha_composite_clipped(background, im, x, y)
        else:
            _alpha_composite_clipped(overlay, im, x, y)
    return _even_width(background), _even_width(overlay), warnings


def _preview_from_layers(background: Image.Image, overlay: Image.Image) -> Image.Image:
    preview = background.convert("RGBA").copy()
    preview.alpha_composite(overlay.convert("RGBA"))
    return preview


def _resize_cover(cover: Image.Image, width: int, height: int) -> Image.Image:
    # Most Huawei preview covers preserve the display's aspect ratio. Center-crop only
    # if phone artwork added borders; never stretch a non-matching preview silently.
    source = cover.convert("RGBA")
    scale = max(width / source.width, height / source.height)
    size = (max(width, round(source.width * scale)), max(height, round(source.height * scale)))
    source = source.resize(size, Image.Resampling.LANCZOS)
    left = (source.width - width) // 2
    top = (source.height - height) // 2
    return source.crop((left, top, left + width, top + height))


def build_editable_project(face: HuaweiFace, width: int | None = None, height: int | None = None) -> Project:
    """Create a self-contained editable project with reference preview and extracted assets.

    The full-face Huawei preview is kept as a locked, visible reference layer. Every
    HWT picture becomes a hidden, editable image layer with source provenance.
    """
    width = width or face.width
    height = height or face.height
    if width % 2:
        width += 1
    project = Project(name=face.title or face.path.stem, width=width, height=height,
                      shape=face.shape, target_device=f"Huawei source: {face.device_name}")
    project.metadata = {
        "source_format": "Huawei HWT", "source_file": face.path.name,
        "source_title": face.title, "source_author": face.author,
        "source_screen_code": face.screen_code, "source_width": face.width,
        "source_height": face.height, "source_version": face.version,
        "language": "Не проверен (локальный HWT) — используйте только русскоязычные исходники",
        "hwt_layer_count": len(face.layers), "hwt_image_count": len(face.images),
        "hwt_selectable_option_groups": face.selectable_option_groups,
        "hwt_has_separate_aod": face.has_separate_aod,
        "hwt_has_xml_layout": face.has_xml_layout,
        "hwt_widget_count": face.widget_count,
        "hwt_screen_experimental": face.screen_experimental,
        "hwt_unknown_layout_fields": list(face.unknown_layout_fields),
        "hwt_layout_base64": base64.b64encode(face.layout).decode("ascii"),
        "hwt_preamble_base64": base64.b64encode(face.preamble).decode("ascii"),
        "hwt_archive_resources": [{"name": name, "size": len(payload)} for name, payload in sorted(face.archive_resources.items())],
        "hwt_layers": [{
            "name": layer.name, "kind": layer.kind, "group": layer.group,
            "index": layer.layer_index, "images": list(layer.images),
            "default_images": list(layer.default_images), "source": layer.source,
            "x": layer.x, "y": layer.y, "width": layer.width, "height": layer.height,
            "ambient_mode": layer.ambient_mode, "font_code": layer.font_code,
            "font_size": layer.font_size, "sign_image": layer.sign_image,
            "align": layer.align,
            "color": list(layer.color) if layer.color else None,
            "pivot_x": layer.pivot_x, "pivot_y": layer.pivot_y,
            "start_angle": layer.start_angle, "end_angle": layer.end_angle,
            "radius": layer.radius, "line_width": layer.line_width,
            "widget": layer.widget,
            "invalid_image_references": list(layer.invalid_image_references),
            "unknown_fields": list(layer.unknown_fields),
        } for layer in face.layers],
        "conversion_mode": "editable_assets_with_reference_preview",
        "target_resolution_note": "Разрешение проекта выставлено по исходному HWT; перед экспортом в другие часы задайте точное разрешение целевого дисплея.",
    }
    sx, sy = width / face.width, height / face.height
    if face.cover:
        cover = _resize_cover(face.cover, width, height)
        data = _image_bytes(cover)
        item = Element.image_from_bytes("Превью оригинального Huawei циферблата", data, 0, 0, width, height)
        item.locked = True
        item.source_metadata = {"kind": "reference_preview", "source_format": "HWT"}
        project.add_element(item)
    else:
        background, overlay, _ = _compose_static_layers(face, width, height, sx, sy)
        preview = _preview_from_layers(background, overlay)
        item = Element.image_from_bytes("Собранный фон Huawei (предпросмотр)", _image_bytes(preview), 0, 0, width, height)
        item.locked = True
        item.source_metadata = {"kind": "generated_reference", "source_format": "HWT"}
        project.add_element(item)
    used: dict[int, list[HwtLayer]] = {}
    for layer in face.layers:
        for image_index in [*layer.images, *layer.default_images]:
            used.setdefault(image_index, []).append(layer)
    for image in face.images:
        layers = used.get(image.index, [])
        primary = layers[0] if layers else None
        x = round((primary.x if primary else 0) * sx)
        y = round((primary.y if primary else 0) * sy)
        w = max(1, round(image.width * sx))
        h = max(1, round(image.height * sy))
        data = _image_bytes(_scaled_image(image.image, w, h))
        name = f"Ресурс HWT {image.index + 1:03d}"
        if layers:
            layer_names = list(dict.fromkeys(layer.name for layer in layers))
            name += " · " + ", ".join(layer_names[:3])
            if len(layer_names) > 3:
                name += f" (+{len(layer_names) - 3})"
        item = Element.image_from_bytes(name, data, x, y, w, h)
        item.visible = False
        item.locked = False
        item.source_metadata = {
            "kind": "hwt_asset", "image_index": image.index + 1,
            "layer_refs": [{"name": layer.name, "kind": layer.kind,
                            "group": layer.group, "index": layer.layer_index}
                           for layer in layers],
            "source_file": face.path.name,
        }
        project.add_element(item)
    return project


def _image_bytes(image: Image.Image) -> bytes:
    from io import BytesIO
    buffer = BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def port_huawei_semantic(face: HuaweiFace, target_width: int | None = None,
                         target_height: int | None = None, version: int = 3,
                         allow_partial: bool = False) -> PortingResult:
    """Convert HWT layers into UTE blocks. Unsupported features are never silently dropped.

    Fully supported layers become semantic UTE blocks (clock hands, digits, day/month,
    battery, pulse and static artwork). Progress arcs/bars, tap actions, selectable themes
    and unknown Huawei fields are reported. Export is refused unless allow_partial=True.
    """
    target_width = target_width or face.width
    target_height = target_height or face.height
    width_was_rounded = bool(target_width % 2)
    if width_was_rounded:
        target_width += 1
    report = PortingReport(face.title, face.device_name, (face.width, face.height),
                           (target_width, target_height), mode="semantic")
    if width_was_rounded:
        report.warnings.append("Целевая ширина была нечётной и округлена вверх до чётного значения: формат UTE BIN V3/V4 требует чётную ширину.")
    if face.screen_experimental:
        report.unsupported.append("Профиль экрана Huawei экспериментальный или неизвестный; строгий экспорт требует подтверждения геометрии.")
    if face.unknown_layout_fields:
        report.warnings.append(
            "Сохранены неизвестные поля protobuf Huawei (они не используются при переносе известных слоёв): "
            + "; ".join(face.unknown_layout_fields)
        )
    sx, sy = target_width / face.width, target_height / face.height
    background, overlay, static_warnings = _compose_static_layers(face, target_width, target_height, sx, sy)
    report.warnings.extend(static_warnings)
    if abs(sx - sy) > 0.01:
        report.warnings.append("Соотношение сторон целевого дисплея отличается от Huawei: содержимое растянуто по осям X/Y отдельно.")
    blocks: dict[int, UteBlock] = {}

    has_background = any(layer.kind == "image" and layer.group == 0 and layer.images and not layer.ambient_mode for layer in face.layers)
    if not has_background:
        report.unsupported.append("В Huawei HWT не найден отдельный фоновый слой. Нельзя автоматически подменять его обложкой телефона: это может запечь часы и показатели в фон.")
    if face.selectable_option_groups:
        report.unsupported.append(f"В исходном Huawei есть {face.selectable_option_groups} группы переключаемых стилей. Переносится только выбранный вариант; остальные варианты не сохраняются.")
    if face.widget_count:
        report.warnings.append(f"В Huawei есть {face.widget_count} интерактивных контейнеров. Отображаемые значения можно перенести, но зоны нажатия и запуск приложений не поддерживаются.")
    if face.has_separate_aod:
        report.unsupported.append("Отдельный aod.bin сохранён в исходных ресурсах, но самостоятельный режим AOD в целевом BIN не реализован.")
    if face.has_xml_layout:
        report.unsupported.append("В пакете есть watch_face_config.xml; исходный XML сохранён, но его соответствие watchface.bin пока не подтверждено.")
    if any(layer.ambient_mode for layer in face.layers):
        report.warnings.append("Найдены AOD/ambient-дубликаты слоёв. Они не добавляются повторно в основной экран BIN.")
    if any(layer.kind == "image" and layer.group != 0 and layer.images and not layer.ambient_mode for layer in face.layers):
        report.unsupported.append("Статические изображения вне фоновой группы сведены в Animation (51); точный порядок наложения относительно динамических блоков не подтверждён.")

    blocks[17] = UteBlock(17, 0, 0, [background], black_is_transparent=False)
    if overlay.getbbox():
        blocks[51] = UteBlock(51, 0, 0, [overlay], black_is_transparent=False)
        report.converted.append("Статические изображения и декоративные слои → Animation (51)")

    for layer in face.layers:
        # Ambient variants duplicate the active face layers. UTE has no separate
        # AOD state in this conversion path, so don't emit duplicate block IDs.
        if layer.ambient_mode:
            continue
        if layer.unknown_fields:
            report.warnings.append(
                f"{layer.name}: неизвестные protobuf-поля сохранены в проекте, "
                "но не влияют на извлечённые изображения и известные динамические поля."
            )
        if layer.invalid_image_references:
            refs = ", ".join(layer.invalid_image_references)
            report.unsupported.append(f"{layer.name}: ссылки на отсутствующие или неверно названные изображения ({refs}); слой не переносится.")
            continue
        if layer.kind == "image":
            if len(layer.images) > 1:
                report.unsupported.append(f"{layer.name}: содержит несколько ссылок на изображения; безопасное значение и порядок ресурсов не определены.")
            if layer.ambient_mode:
                continue
            if layer.group == 0:
                report.converted.append(f"Фон: {layer.name}")
            elif layer.images:
                report.converted.append(f"Декор: {layer.name}")
            continue
        if layer.widget and layer.kind not in ("number", "digit"):
            report.unsupported.append(f"{layer.name}: интерактивный контейнер Huawei без распознанного отображаемого значения; действие и содержимое не переносятся.")
            continue
        if layer.widget and layer.kind in ("number", "digit"):
            report.warnings.append(f"{layer.name}: числовое значение переносится как динамический блок; нажатие/действие Huawei не переносится.")
        if layer.kind in ("bar", "arc"):
            report.unsupported.append(f"{layer.name}: динамический индикатор/дуга Huawei (тип {layer.kind}); нет подтверждённого эквивалента в UTE BIN.")
            continue
        if layer.kind == "unknown":
            report.unsupported.append(f"{layer.name}: неизвестный тип слоя Huawei.")
            continue

        type_id = _source_to_block(layer)
        frames: list[Image.Image] = []
        arrow = (0, 0, 0)
        x, y = round(layer.x * sx), round(layer.y * sy)
        black_transparent = False
        source_formats = {face.images[index].format for index in layer.images if 0 <= index < len(face.images)}
        if len(source_formats) > 1:
            report.warnings.append(f"{layer.name}: кадры используют разные форматы пикселей; выбран режим прозрачности по формату первого кадра.")
        black_transparent = source_formats == {RGB565}
        if black_transparent:
            report.warnings.append(f"{layer.name}: RGB565 не содержит альфа-канал; чёрный цвет используется как прозрачный и может потерять чёрные детали.")
        if layer.kind == "hand":
            if type_id is None or not layer.images:
                report.unsupported.append(f"{layer.name}: код стрелки {layer.source} или изображение не поддерживаются.")
                continue
            image = face.images[layer.images[0]].image
            frames = _normalize_frames([image], sx, sy)
            # Huawei's pivot coordinates are expressed in the decoded hand bitmap,
            # while rotate_rect is a larger screen-space rotation viewport. UTE stores
            # the pivot as the block X/Y anchor and the actual bitmap dimensions in
            # ArrowInfo; comparing pivot_x with rotate_rect.width was incorrect.
            px, py = round(layer.pivot_x * sx), round(layer.pivot_y * sy)
            x = round(layer.x * sx) + px
            y = round(layer.y * sy) + py
            full_length = min(255, round(image.height * sy))
            to_center = min(255, py)
            width = min(255, round(image.width * sx))
            arrow = (full_length, to_center, width)
            if abs(layer.pivot_x - image.width / 2) > 1:
                report.unsupported.append(f"{layer.name}: точка вращения X={layer.pivot_x} не совпадает с центром исходного изображения шириной {image.width}; UTE не хранит горизонтальное смещение pivot.")
            if layer.height and image.height * sy > 255:
                report.warnings.append(f"{layer.name}: длина изображения стрелки ограничена 255 px полем ArrowInfo UTE.")
            if layer.width and image.width * sx > 255:
                report.warnings.append(f"{layer.name}: ширина изображения стрелки ограничена 255 px полем ArrowInfo UTE.")
            if layer.start_angle or layer.end_angle not in (0, 360):
                report.unsupported.append(f"{layer.name}: диапазон углов Huawei {layer.start_angle}–{layer.end_angle}° не хранится в UTE ArrowInfo; перенести его без потерь нельзя.")
            if layer.source == 151:
                report.unsupported.append(f"{layer.name}: 24-часовой режим Huawei не имеет подтверждённого эквивалента в стандартном часовом блоке UTE; в частичном режиме используется ближайший вариант.")
            report.converted.append(f"{layer.name} → блок {type_id} (стрелка)")
        elif layer.kind in ("digit", "number"):
            if type_id is None or not layer.images:
                report.unsupported.append(f"{layer.name}: не удалось сопоставить код значения {layer.source} с блоком UTE.")
                continue
            frames = _normalize_frames([face.images[index].image for index in layer.images], sx, sy)
            if layer.kind == "number" and layer.align not in (0, 1):
                report.unsupported.append(f"{layer.name}: выравнивание числа Huawei ({layer.align}) не имеет подтверждённого эквивалента в UTE; точная позиция может отличаться.")
            if layer.kind == "number" and layer.default_images:
                report.unsupported.append(f"{layer.name}: резервные invalid/default glyphs Huawei не поддерживаются целевым блоком UTE.")
            if layer.kind == "number" and layer.sign_image is not None:
                report.unsupported.append(f"{layer.name}: отдельный знак числа Huawei (ресурс {layer.sign_image + 1}) не поддерживается целевым блоком UTE.")
            report.converted.append(f"{layer.name} → блок {type_id} ({len(frames)} кадров/глифов)")
        elif layer.kind == "text":
            if layer.font_code not in FONT_CODES:
                report.unsupported.append(f"{layer.name}: шрифт Huawei с кодом {layer.font_code!r} не сопоставлен с подтверждённым шрифтом. В частичном режиме будет использован заменяющий шрифт.")
            text_data = _text_glyphs(layer, sx, sy)
            if text_data is None:
                report.unsupported.append(f"{layer.name}: текстовое значение Huawei {layer.source} пока не сопоставлено с блоком UTE.")
                continue
            type_id, frames, _, _ = text_data
            frames = [_even_width(frame) for frame in frames]
            if layer.align not in (0, 1, 2):
                report.unsupported.append(f"{layer.name}: неизвестное выравнивание Huawei ({layer.align}); используется центрирование только в частичном режиме.")
            report.warnings.append(
                f"{layer.name}: встроенный шрифт Huawei (код {layer.font_code}) не вложен в HWT; "
                "глифы перерисованы локальным шрифтом-заменой. Содержание сохраняется, "
                "но начертание может визуально отличаться от оригинала."
            )
            report.converted.append(f"{layer.name} → блок {type_id} (созданы русские/цифровые глифы)")
        else:
            report.unsupported.append(f"{layer.name}: тип {layer.kind} не поддерживается.")
            continue

        if not frames:
            report.unsupported.append(f"{layer.name}: после декодирования не осталось кадров.")
            continue
        if not (0 <= x <= 0xFFFF and 0 <= y <= 0xFFFF):
            report.unsupported.append(f"{layer.name}: координаты X={x}, Y={y} не помещаются в целевой BIN; элемент пропущен.")
            continue
        if type_id in blocks:
            report.unsupported.append(f"{layer.name}: конфликт — в целевом BIN уже есть блок {type_id}; два независимых элемента объединить нельзя.")
            continue
        if len({frame.size for frame in frames}) != 1:
            report.unsupported.append(f"{layer.name}: размеры кадров различаются; целевой BIN требует одинаковый размер.")
            continue
        block = UteBlock(type_id, x, y, frames, black_is_transparent=black_transparent,
                         arrow_full_length=arrow[0], arrow_length_to_center=arrow[1], arrow_width=arrow[2])
        blocks[type_id] = block

    if report.unsupported and not allow_partial:
        raise PortingError("Портирование остановлено: некоторые функции Huawei не имеют подтверждённого эквивалента в UTE BIN. Включите режим частичного переноса или выберите статический снимок.", report)

    # Include phone preview as the gallery thumbnail. It is not the active screen background.
    source_preview = face.cover or _preview_from_layers(background, overlay)
    thumb_scale = min(250 / target_width, 250 / target_height, 1.0)
    preview_w = max(2, round(target_width * thumb_scale))
    preview_h = max(1, round(target_height * thumb_scale))
    preview_w += preview_w % 2
    thumb = source_preview.convert("RGBA").resize((preview_w, preview_h), Image.Resampling.LANCZOS)
    blocks[10] = UteBlock(10, 0, 0, [thumb], black_is_transparent=False)

    try:
        bin_data = compile_ute_bin(list(blocks.values()), target_width, target_height, version)
        parsed = verify_ute_bin(bin_data)
    except Exception as exc:
        report.unsupported.append(f"Сборка BIN: {exc}")
        raise PortingError(f"Не удалось собрать целевой BIN: {exc}", report) from exc
    report.output_size = len(bin_data)
    if report.unsupported and allow_partial:
        report.warnings.append("Экспортирован частичный перенос: несовместимые функции перечислены в отчёте и не будут работать на целевых часах.")
    # Keep the actual phone preview for visual comparison. It is not claimed to be
    # a render of the converted UTE binary (the target runtime is device-specific).
    preview = face.cover.copy() if face.cover else _preview_from_layers(background, overlay)
    return PortingResult(bin_data, preview, report, list(blocks.values()))


def port_huawei_snapshot(face: HuaweiFace, target_width: int | None = None,
                         target_height: int | None = None, version: int = 3) -> PortingResult:
    """Create a strictly static UTE dial from the Huawei full-face cover image."""
    target_width = target_width or face.width
    target_height = target_height or face.height
    width_was_rounded = bool(target_width % 2)
    if width_was_rounded:
        target_width += 1
    if face.cover is None:
        raise PortingError("В HWT нет полного превью циферблата. Статический снимок создать нельзя.")
    report = PortingReport(face.title, face.device_name, (face.width, face.height),
                           (target_width, target_height), mode="snapshot")
    if width_was_rounded:
        report.warnings.append("Целевая ширина округлена вверх до чётного значения, требуемого BIN.")
    if face.screen_experimental:
        report.warnings.append("Исходный профиль экрана Huawei экспериментальный или неизвестный; снимок требует ручной проверки размера и кадрирования.")
    source_ratio = face.cover.width / face.cover.height
    target_ratio = target_width / target_height
    if abs(source_ratio - target_ratio) > 0.01:
        report.warnings.append("Превью имеет другое соотношение сторон и центрировано обрезано до целевого экрана.")
    image = _resize_cover(face.cover, target_width, target_height)
    image = image.convert("RGB").convert("RGBA")
    image = _even_width(image)
    thumb_size = min(250, target_width, target_height)
    thumb = image.resize((thumb_size, max(1, round(thumb_size * target_height / target_width))), Image.Resampling.LANCZOS)
    thumb = _even_width(thumb)
    blocks = [UteBlock(10, 0, 0, [thumb], black_is_transparent=False),
              UteBlock(17, 0, 0, [image], black_is_transparent=False)]
    try:
        bin_data = compile_ute_bin(blocks, target_width, target_height, version)
        verify_ute_bin(bin_data)
    except Exception as exc:
        report.unsupported.append(f"Сборка BIN: {exc}")
        raise PortingError(f"Не удалось собрать статический BIN: {exc}", report) from exc
    report.converted.append("Полный скриншот Huawei → Background (17)")
    report.warnings.append("Это статический снимок из обложки HWT: время, дата, показатели, AOD, переключение стилей и интерактивные зоны не обновляются на часах. Обложка может быть уменьшенным превью или содержать декоративную рамку — проверьте изображение до установки.")
    if face.cover.width < face.width or face.cover.height < face.height:
        report.warnings.append("Исходная обложка меньше разрешения циферблата Huawei; увеличение может снизить чёткость.")
    report.output_size = len(bin_data)
    return PortingResult(bin_data, image, report, blocks)


def convert_hwt_file(path: str | Path, mode: str = "semantic", target_width: int | None = None,
                     target_height: int | None = None, allow_partial: bool = False,
                     version: int = 3) -> PortingResult:
    face = open_hwt(path)
    if mode == "snapshot":
        return port_huawei_snapshot(face, target_width, target_height, version)
    if mode != "semantic":
        raise ValueError(f"Неизвестный режим портирования: {mode}")
    return port_huawei_semantic(face, target_width, target_height, version, allow_partial)
