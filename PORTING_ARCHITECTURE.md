# Huawei HWT → UTE/GloryFit BIN

## Pipeline

1. Validate source ZIP and `description.xml`, with archive count and uncompressed-size limits.
2. Read `com.huawei.watchface`; if it is another ZIP, locate `watchface.bin` and detect XML/AOD sidecars.
3. Parse Huawei v2 container: protobuf layout, picture table, RLE streams, BGRA/ARGB8888 and RGB565 resources.
4. Decode groups, layers, dynamic source values, image references, default/sign glyph resources, hand pivots, rectangles, ambient modes, widgets, selectable options.
5. Create editable `.gdpj` with a locked source preview and extracted, individually toggleable PNG resources. Keep source layout and per-layer metadata in the project.
6. Convert supported semantic elements to target blocks, compose static artwork/background and localize weekday/month/AM-PM text resources in Russian.
7. Reject unsupported features unless the user explicitly selects partial mode. The snapshot mode is separate and always reports loss of dynamics.
8. Compile UTE V3/V4 and verify header, dimensions, CRC, descriptors, resource offsets, LZ4 frame sizes, and target size cap. Write a sidecar report.

## Supported source HWT structures

- `.hwt` as a ZIP with `description.xml` and `com.huawei.watchface`.
- Direct Huawei binary (`u16 version=2`, layout length, picture table length, image data length).
- `com.huawei.watchface` as an inner ZIP containing `watchface.bin`, as used by some newer Huawei variants.
- Protobuf layer types: text, single image, digit images, combined number, hand, progress bar, arc, widget children.
- Picture formats `0x8888` BGRA and `0xF565` RGB565, Huawei word RLE marker `0x23456789`.

## Semantic target mapping

- Huawei image background group → UTE Background (17).
- Other static images → merged transparent Animation (51) overlay only in explicit partial mode; original interleaving with dynamic block z-order may differ, so strict export is blocked.
- Hour/minute/second hand source values 150/151/153/154 → closest target hand blocks 1/2/3. Nonstandard hand pivots, angle ranges and 24-hour semantics block strict export.
- Steps/calories/heart-rate/battery/date/time/month/week/day source codes → closest UTE digit/data block IDs where the target schema has a corresponding block.
- Text labels for weekday/month/AM-PM are regenerated using Russian glyphs (not copied from Huawei proprietary fonts).
- Preview → UTE Preview (10).

## Features intentionally not claimed as fully portable

- Progress bars/arcs without confirmed target mapping.
- Widgets, tap areas, app-launch actions.
- Huawei AOD / ambient layers and separate `aod.bin`.
- Static image layers outside the background group if their order relative to dynamic values cannot be guaranteed.
- Invalid picture references, experimental/unknown source screen profiles, unknown firmware font IDs, and hand geometry that does not match the target pivot model.
- Selectable styles (only selected variant is parsed; alternatives reported).
- XML sidecars until complete XML/BIN round-trip is available.
- Unknown protobuf fields, target-block collisions, multiple instances of one target semantic block.
- Huawei hand sweep ranges, 24-hour semantics, arbitrary horizontal hand pivots.
- Huawei `number` invalid/default/sign glyph semantics.
- Exact Huawei built-in font appearance: firmware fonts are not embedded in HWT; supported text is rasterized with a local substitute and the report warns about visual differences.
- Black-key transparency for source RGB565 assets may differ from full alpha semantics and is warned.

If any unsupported item exists, strict semantic export is blocked. Partial export is an explicit user choice and keeps a report. A separate static-snapshot export is image-only.

## Target binary checks

The V3/V4 writer emits the 24-byte UTE header, CRC32, 24-byte block descriptors, terminator, LZ4 frame metadata and packed RGB565/ARGB6666 data. Each output is read back by a strict verification pass before it can be saved. The verifier checks resource offsets and frame contiguity as well as CRC. Output must fit the target format's 1 MiB size cap; target image widths must be even.

## Validation notes

The automated HWT fixtures are synthetic and exercise documented container structures. They do not prove compatibility for every Huawei firmware or every target watch. Real HWT samples from each supported Huawei family and physical installation tests remain required before claiming model-wide compatibility.
