from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "glorydial_next" / "ui"


def test_panels_are_exported_from_the_package():
    package = UI / "panels"
    assert (package / "__init__.py").is_file()
    assert (package / "widgets.py").is_file()
    assert not (UI / "panels.py").exists()
    exports = (package / "__init__.py").read_text(encoding="utf-8")
    for name in ("LayersPanel", "PropertiesPanel", "TimelinePanel"):
        assert name in exports


def test_dialogs_are_exported_from_the_package():
    package = UI / "dialogs"
    assert (package / "__init__.py").is_file()
    assert (package / "widgets.py").is_file()
    assert not (UI / "dialogs.py").exists()
    exports = (package / "__init__.py").read_text(encoding="utf-8")
    for name in ("NewProjectDialog", "LibraryDialog", "PortingDialog"):
        assert name in exports
