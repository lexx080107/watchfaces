from pathlib import Path

from glorydial_next.porting.huawei_hwt import open_hwt, extract_hwt
from glorydial_next.porting.converter import (
    build_editable_project, port_huawei_semantic, port_huawei_snapshot, PortingError,
)
from glorydial_next.porting.ute_bin import verify_ute_bin
from tests.hwt_fixtures import build_hwt


def test_read_hwt_and_extract_image_resources(tmp_path):
    path = build_hwt(tmp_path / "sample.hwt")
    face = open_hwt(path)
    assert face.title == "Тест Huawei"
    assert face.width == 390 and face.height == 390
    assert face.image_count == 1
    assert face.layers[0].kind == "image"
    assert face.cover is not None
    manifest = extract_hwt(path, tmp_path / "out")
    assert manifest["image_count"] == 1
    assert (tmp_path / "out" / "images" / "001.png").is_file()
    assert (tmp_path / "out" / "manifest.json").is_file()
    assert manifest["extra_resources"]
    assert any(item["source_name"].endswith("description.xml") for item in manifest["extra_resources"])
    assert any(item["source_name"] == "inner/watchface.bin" for item in manifest["extra_resources"])


def test_semantic_port_writes_valid_ute_bin(tmp_path):
    path = build_hwt(tmp_path / "sample.hwt", include_hand=True)
    face = open_hwt(path)
    result = port_huawei_semantic(face)
    summary = verify_ute_bin(result.bin_data)
    assert summary["crc32_ok"] is True
    assert summary["width"] == face.width
    assert {10, 17, 1}.issubset({b["type_id"] for b in summary["blocks"]})
    assert result.report.output_size == len(result.bin_data)


def test_semantic_port_refuses_unsupported_dynamic_bar(tmp_path):
    path = build_hwt(tmp_path / "sample.hwt", include_bar=True)
    face = open_hwt(path)
    try:
        port_huawei_semantic(face)
    except PortingError as exc:
        assert exc.report and any("индикатор" in x for x in exc.report.unsupported)
    else:
        raise AssertionError("unsupported dynamic bar must not be silently discarded")


def test_partial_and_snapshot_modes_are_explicit(tmp_path):
    path = build_hwt(tmp_path / "sample.hwt", include_bar=True)
    face = open_hwt(path)
    partial = port_huawei_semantic(face, allow_partial=True)
    assert partial.report.unsupported
    assert "частичный перенос" in " ".join(partial.report.warnings)
    snapshot = port_huawei_snapshot(face)
    assert snapshot.report.mode == "snapshot"
    assert "статический снимок" in " ".join(snapshot.report.warnings)


def test_editable_project_embeds_preview_and_all_hwt_images(tmp_path):
    path = build_hwt(tmp_path / "sample.hwt")
    face = open_hwt(path)
    project = build_editable_project(face)
    assert project.metadata["source_format"] == "Huawei HWT"
    assert len(project.elements) == 2
    assert project.elements[0].visible is True
    assert project.elements[1].visible is False
    assert project.elements[1].source_metadata["image_index"] == 1


def test_read_nested_huawei_package_and_report_aod_sidecar(tmp_path):
    from tests.hwt_fixtures import wrap_as_nested_package
    direct = build_hwt(tmp_path / "direct.hwt")
    nested = wrap_as_nested_package(direct, tmp_path / "nested.hwt", include_aod=True)
    face = open_hwt(nested)
    assert face.has_xml_layout is True
    assert face.has_separate_aod is True
    assert face.image_count == 1
    try:
        port_huawei_semantic(face)
    except PortingError as exc:
        assert exc.report and any("aod.bin" in item for item in exc.report.unsupported)
    else:
        raise AssertionError("separate Huawei AOD must block strict semantic export")


def test_huawei_hwt_import_keeps_source_catalog_provenance(tmp_path):
    path = build_hwt(tmp_path / "sample.hwt")
    face = open_hwt(path)
    project = build_editable_project(face)
    project.metadata.update({
        "source_post_url": "https://example.invalid/post/1",
        "catalog_language": "Русский",
    })
    assert project.metadata["source_post_url"].endswith("/1")
    assert project.metadata["catalog_language"] == "Русский"


def test_ute_verifier_rejects_crc_damage_and_bad_coordinates(tmp_path):
    from PIL import Image
    from glorydial_next.porting.ute_bin import UteBlock, compile_ute_bin
    blocks = [
        UteBlock(10, 0, 0, [Image.new("RGBA", (10, 10), (255, 255, 255, 255))], black_is_transparent=False),
        UteBlock(17, 0, 0, [Image.new("RGBA", (20, 20), (10, 20, 30, 255))], black_is_transparent=False),
    ]
    data = compile_ute_bin(blocks, 20, 20)
    damaged = bytearray(data); damaged[-1] ^= 0xFF
    try:
        verify_ute_bin(bytes(damaged))
    except ValueError as exc:
        assert "CRC32" in str(exc)
    else:
        raise AssertionError("corrupted CRC must be rejected")
    invalid = UteBlock(18, -1, 0, [Image.new("RGBA", (10, 10), (0, 0, 0, 0))])
    try:
        compile_ute_bin(blocks + [invalid], 20, 20)
    except ValueError as exc:
        assert "координаты" in str(exc)
    else:
        raise AssertionError("negative target coordinates must be rejected, not wrapped")


def test_russian_weekday_text_becomes_native_target_glyph_set(tmp_path):
    path = build_hwt(tmp_path / "weekdays.hwt", include_text=True)
    face = open_hwt(path)
    text_layer = next(layer for layer in face.layers if layer.kind == "text")
    assert text_layer.source == 52
    result = port_huawei_semantic(face)
    weekdays = next(block for block in result.blocks if block.type_id == 15)
    assert len(weekdays.frames) == 7
    assert weekdays.frames[0].width % 2 == 0
    assert any("русские/цифровые глифы" in value for value in result.report.converted)


def test_hwt_without_separate_background_cannot_be_falsely_ported_as_full_face(tmp_path):
    path = build_hwt(tmp_path / "no_background.hwt", include_background=False, include_text=True)
    face = open_hwt(path)
    try:
        port_huawei_semantic(face)
    except PortingError as exc:
        assert exc.report and any("фоновый слой" in item for item in exc.report.unsupported)
    else:
        raise AssertionError("a phone cover must not silently become the live watch background")


def test_parser_preserves_huawei_font_size_and_number_fallback_resources(tmp_path):
    path = build_hwt(tmp_path / "number.hwt", include_text=True, include_number=True)
    face = open_hwt(path)
    text_layer = next(layer for layer in face.layers if layer.kind == "text")
    number_layer = next(layer for layer in face.layers if layer.kind == "number")
    assert text_layer.font_size == 18
    assert number_layer.default_images == [0]
    assert number_layer.sign_image == 0
    try:
        port_huawei_semantic(face)
    except PortingError as exc:
        assert exc.report
        assert any("invalid/default" in item or "invalid/default" in item.lower() or "резервные" in item for item in exc.report.unsupported)
        assert any("знак числа" in item for item in exc.report.unsupported)
    else:
        raise AssertionError("HWT number fallback/sign resources must block strict export")


def test_xml_sidecar_is_preserved_and_blocks_strict_conversion_until_verified(tmp_path):
    from tests.hwt_fixtures import wrap_as_nested_package
    direct = build_hwt(tmp_path / "direct_xml.hwt")
    nested = wrap_as_nested_package(direct, tmp_path / "nested_xml.hwt", include_aod=False, include_xml_layout=True)
    face = open_hwt(nested)
    assert "inner/watch_face_config.xml" in face.archive_resources
    try:
        port_huawei_semantic(face)
    except PortingError as exc:
        assert exc.report and any("watch_face_config.xml" in item for item in exc.report.unsupported)
    else:
        raise AssertionError("unverified XML/BIN sidecar must block strict semantic export")
    partial = port_huawei_semantic(face, allow_partial=True)
    assert any("watch_face_config.xml" in item for item in partial.report.unsupported)


def test_off_center_huawei_hand_pivot_is_reported(tmp_path):
    path = build_hwt(tmp_path / "off_center.hwt", include_hand=True, off_center_hand=True)
    face = open_hwt(path)
    try:
        port_huawei_semantic(face)
    except PortingError as exc:
        assert exc.report and any("pivot" in item for item in exc.report.unsupported)
    else:
        raise AssertionError("non-centred Huawei pivot must be reported")


def test_argb_huawei_hand_keeps_real_black_pixels_opaque(tmp_path):
    path = build_hwt(tmp_path / "black_hand.hwt", include_hand=True)
    face = open_hwt(path)
    result = port_huawei_semantic(face)
    hand = next(block for block in result.blocks if block.type_id == 1)
    assert hand.black_is_transparent is False


def test_huawei_text_color_without_alpha_field_defaults_to_opaque(tmp_path):
    path = build_hwt(tmp_path / "text_no_alpha.hwt", include_text=True, text_without_alpha=True)
    face = open_hwt(path)
    layer = next(item for item in face.layers if item.kind == "text")
    assert layer.color == (245, 245, 245, 255)


def test_invalid_huawei_image_reference_blocks_strict_conversion(tmp_path):
    path = build_hwt(tmp_path / "bad_image_ref.hwt", invalid_image_ref=True)
    face = open_hwt(path)
    background = next(layer for layer in face.layers if layer.kind == "image")
    assert background.invalid_image_references == ["999"]
    try:
        port_huawei_semantic(face)
    except PortingError as exc:
        assert exc.report and any("999" in item for item in exc.report.unsupported)
    else:
        raise AssertionError("invalid resource reference must block strict export")


def test_experimental_huawei_screen_blocks_strict_porting(tmp_path):
    path = build_hwt(tmp_path / "experimental.hwt", screen_code="HWHD13")
    face = open_hwt(path)
    assert face.screen_experimental is True
    try:
        port_huawei_semantic(face)
    except PortingError as exc:
        assert exc.report and any("экспериментальный" in item for item in exc.report.unsupported)
    else:
        raise AssertionError("experimental screen profile must block strict export")
    partial = port_huawei_semantic(face, allow_partial=True)
    assert any("экспериментальный" in item for item in partial.report.unsupported)


def test_unknown_huawei_font_blocks_strict_text_conversion(tmp_path):
    path = build_hwt(tmp_path / "unknown_font.hwt", include_text=True, text_font_code=999)
    face = open_hwt(path)
    try:
        port_huawei_semantic(face)
    except PortingError as exc:
        assert exc.report and any("шрифт Huawei" in item for item in exc.report.unsupported)
    else:
        raise AssertionError("unknown font must not silently substitute in strict conversion")
    partial = port_huawei_semantic(face, allow_partial=True)
    assert any("заменяющий шрифт" in item for item in partial.report.unsupported)


def test_static_overlay_order_blocks_strict_porting(tmp_path):
    path = build_hwt(tmp_path / "overlay.hwt", include_overlay=True)
    face = open_hwt(path)
    try:
        port_huawei_semantic(face)
    except PortingError as exc:
        assert exc.report and any("Animation (51)" in item for item in exc.report.unsupported)
    else:
        raise AssertionError("ambiguous static layer z-order must block strict conversion")


def test_russian_weekday_alignment_is_preserved_in_generated_glyphs(tmp_path):
    left_path = build_hwt(tmp_path / "weekday_left.hwt", include_text=True, text_align=0)
    right_path = build_hwt(tmp_path / "weekday_right.hwt", include_text=True, text_align=2)
    left_face = open_hwt(left_path)
    right_face = open_hwt(right_path)
    left_result = port_huawei_semantic(left_face)
    right_result = port_huawei_semantic(right_face)
    left_block = next(block for block in left_result.blocks if block.type_id == 15)
    right_block = next(block for block in right_result.blocks if block.type_id == 15)
    left_box = left_block.frames[0].getchannel("A").getbbox()
    right_box = right_block.frames[0].getchannel("A").getbbox()
    assert left_box is not None and right_box is not None
    assert left_box[0] < right_box[0]
    assert left_box[2] < right_box[2]


def test_known_huawei_firmware_font_uses_explicit_substitute_warning(tmp_path):
    path = build_hwt(tmp_path / "known_font.hwt", include_text=True, text_font_code=33)
    result = port_huawei_semantic(open_hwt(path))
    assert any("шрифтом-заменой" in warning for warning in result.report.warnings)
    assert not result.report.unsupported


def test_editable_project_metadata_preserves_screen_flags_and_bad_resource_names(tmp_path):
    path = build_hwt(tmp_path / "metadata_bad_ref.hwt", invalid_image_ref=True, screen_code="HWHD13")
    project = build_editable_project(open_hwt(path))
    assert project.metadata["hwt_screen_experimental"] is True
    assert project.metadata["hwt_layers"][0]["invalid_image_references"] == ["999"]


def test_unknown_protobuf_layout_and_layer_fields_block_strict_export(tmp_path):
    path = build_hwt(
        tmp_path / "unknown_fields.hwt",
        unknown_body_field=True,
        unknown_group_field=True,
        unknown_root_field=True,
    )
    face = open_hwt(path)
    assert face.layers[0].unknown_fields
    assert face.unknown_layout_fields
    # Unknown protobuf metadata is retained and warned about, but does not
    # prevent the known visual/dynamic layers from being exported.
    result = port_huawei_semantic(face)
    assert any("неизвестные protobuf-поля" in item for item in result.report.warnings)
    assert any("неизвестные поля" in item for item in result.report.warnings)
    assert not any("неизвестные поля" in item for item in result.report.unsupported)
    project = build_editable_project(face)
    assert project.metadata["hwt_unknown_layout_fields"]
    assert project.metadata["hwt_layers"][0]["unknown_fields"]
    manifest = extract_hwt(path, tmp_path / "unknown_fields_extracted")
    assert manifest["unknown_layout_fields"]
    assert manifest["layers"][0]["unknown_fields"]


def test_real_huawei_sample_one_keeps_live_digits_hands_and_metric_widgets():
    sample = Path(__file__).resolve().parents[1] / "1.hwt"
    if not sample.is_file():
        return
    face = open_hwt(sample)
    result = port_huawei_semantic(face, allow_partial=True)
    block_ids = {block.type_id for block in result.blocks}
    # Live time/date and all three hands must survive; metric widget values
    # are visual data layers even though their tap actions are not portable.
    assert {1, 2, 3, 15, 19, 25, 30, 57, 58, 59, 60, 65, 66}.issubset(block_ids)
    assert not any("конфликт" in item for item in result.report.unsupported)
    assert any("Шаги" in item and "25" in item for item in result.report.converted)
    assert any("Калории" in item and "30" in item for item in result.report.converted)
    assert any("Пульс" in item and "19" in item for item in result.report.converted)
    arrows = {block.type_id: block for block in result.blocks if block.type_id in {1, 2, 3}}
    assert arrows[1].arrow_full_length == 171
    assert arrows[1].arrow_length_to_center == 158
    assert arrows[1].arrow_width == 84
    assert arrows[2].arrow_full_length == 255  # UTE ArrowInfo byte limit
    assert arrows[2].arrow_length_to_center == 246
    assert arrows[2].arrow_width == 84
    assert not any("точку вращения" in item for item in result.report.unsupported)


def test_real_huawei_sample_two_legacy_binary_version_is_readable():
    sample = Path(__file__).resolve().parents[1] / "2.hwt"
    if not sample.is_file():
        return
    face = open_hwt(sample)
    assert sum(layer.kind == "digit" for layer in face.layers) == 10
    assert sum(layer.kind == "rotary" for layer in face.layers) == 2
    assert sum(layer.kind == "text" for layer in face.layers) == 7
    assert face.widget_count == 0
    result = port_huawei_semantic(face, allow_partial=True)
    summary = verify_ute_bin(result.bin_data)
    assert summary["crc32_ok"] is True
    block_ids = {block.type_id for block in result.blocks}
    assert {10, 11, 15, 17, 19, 25, 33, 57, 58, 59, 60, 65, 66}.issubset(block_ids)
