import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIALOGS = ROOT / "glorydial_next" / "ui" / "dialogs"


def test_library_dialog_contains_huawei_russian_catalog_tab():
    source = (DIALOGS / "widgets.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported = any(
        isinstance(node, ast.ImportFrom)
        and node.module == "glorydial_next.ui.dialogs.huawei_catalog"
        and any(alias.name == "HuaweiCatalogWidget" for alias in node.names)
        for node in tree.body
    )
    assert imported
    assert '"Huawei · русские HWT"' in source
    assert "self.huawei_catalog = HuaweiCatalogWidget()" in source


def test_huawei_catalog_ui_has_download_and_source_fallback():
    source = (DIALOGS / "huawei_catalog.py").read_text(encoding="utf-8")
    for marker in (
        "def download_selected(self)",
        "def open_source(self)",
        "def _download_failed(self, message: str)",
        "self.open_source()",
        "QThread",
    ):
        assert marker in source


def test_hwt_dialog_uses_owned_qimage_buffer_not_pillow_imageqt():
    from pathlib import Path
    source = (Path(__file__).resolve().parents[1] / "glorydial_next" / "ui" / "dialogs" / "hwt_porting.py").read_text(encoding="utf-8")
    assert "from PyQt6.QtGui import QImage, QPixmap" in source
    assert "def pil_to_qimage(" in source
    assert "rgba.width * 4" in source
    assert ").copy()" in source
    assert "ImageQt.ImageQt" not in source

def test_library_dialog_imports_qwidget_used_by_template_tab():
    source = (DIALOGS / "widgets.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported = any(
        isinstance(node, ast.ImportFrom)
        and node.module == "PyQt6.QtWidgets"
        and any(alias.name == "QWidget" for alias in node.names)
        for node in tree.body
    )
    assert imported


def test_open_library_reports_errors_without_uncaught_exception():
    source = (ROOT / "glorydial_next" / "ui" / "main_window.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    main_window = next(
        node for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "MainWindow"
    )
    method = next(
        node for node in main_window.body
        if isinstance(node, ast.FunctionDef) and node.name == "open_library"
    )
    assert any(isinstance(node, ast.Try) for node in ast.walk(method))
    assert "Не удалось открыть библиотеку" in source
