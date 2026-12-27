from __future__ import annotations

import struct
import zlib

from PIL import Image
import pytest

from glorydial_next.porting.ute_bin import UteBlock, compile_ute_bin, verify_ute_bin


def _blocks():
    return [
        UteBlock(10, 0, 0, [Image.new("RGBA", (10, 10), (255, 255, 255, 255))], black_is_transparent=False),
        UteBlock(17, 0, 0, [Image.new("RGBA", (20, 20), (12, 24, 36, 255))], black_is_transparent=False),
    ]


@pytest.mark.parametrize("version", [3, 4])
def test_v3_v4_output_self_verifies(version):
    data = compile_ute_bin(_blocks(), 20, 20, version)
    result = verify_ute_bin(data)
    assert result["version"] == version
    assert result["crc32_ok"] is True
    assert result["block_count"] == 2
    assert {10, 17} == {item["type_id"] for item in result["blocks"]}


def test_verifier_rejects_descriptor_offset_even_if_crc_is_recomputed():
    data = bytearray(compile_ute_bin(_blocks(), 20, 20, 3))
    # First descriptor starts at byte 24; move its resource pointer into the header.
    struct.pack_into("<I", data, 28, 4)
    payload = data[24:]
    struct.pack_into("<I", data, 8, zlib.crc32(payload) & 0xFFFFFFFF)
    with pytest.raises(ValueError, match="адрес ресурсов"):
        verify_ute_bin(bytes(data))


def test_writer_rejects_more_than_255_blocks():
    blocks = [UteBlock(100 + index, 0, 0, [Image.new("RGBA", (2, 2), (0, 0, 0, 255))]) for index in range(256)]
    # Duplicate ids would normally be rejected first; 256 unique valid IDs are unavailable
    # in the current target schema, so enforce the field limit with synthetic distinct IDs.
    blocks = [UteBlock(index + 1, 0, 0, [Image.new("RGBA", (2, 2), (0, 0, 0, 255))]) for index in range(256)]
    with pytest.raises(ValueError, match="не более 255"):
        compile_ute_bin(blocks, 20, 20, 3)


@pytest.mark.parametrize("version", [3, 4])
def test_encoded_ute_frames_decode_to_expected_rgb_and_alpha(version):
    from glorydial_next.porting.ute_bin import decode_ute_bin_frames

    opaque = Image.new("RGBA", (10, 8), (137, 83, 211, 255))
    transparent = Image.new("RGBA", (12, 8), (245, 60, 110, 117))
    data = compile_ute_bin([
        UteBlock(10, 0, 0, [Image.new("RGBA", (10, 10), (255, 255, 255, 255))], black_is_transparent=False),
        UteBlock(17, 0, 0, [opaque], black_is_transparent=False),
        UteBlock(51, 0, 0, [transparent], black_is_transparent=False),
    ], 20, 20, version)
    decoded = decode_ute_bin_frames(data)
    rgb = decoded[17][0].getpixel((0, 0))
    alpha = decoded[51][0].getpixel((0, 0))
    assert all(abs(actual - expected) <= 5 for actual, expected in zip(rgb[:3], (137, 83, 211)))
    assert abs(alpha[3] - 117) <= 3
    assert all(abs(actual - expected) <= 3 for actual, expected in zip(alpha[:3], (245, 60, 110)))
