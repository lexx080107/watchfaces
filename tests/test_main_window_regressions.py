"""Static regression checks for bugs that can prevent the main window starting."""
import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MAIN_WINDOW = ROOT / "glorydial_next" / "ui" / "main_window.py"


def _main_window_methods():
    tree = ast.parse(MAIN_WINDOW.read_text(encoding="utf-8"))
    main_class = next(
        node for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "MainWindow"
    )
    return {
        node.name: node
        for node in main_class.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def test_canvas_is_created_before_menus_bind_canvas_actions():
    methods = _main_window_methods()
    build_ui = methods["_build_ui"]

    canvas_assignment_line = next(
        node.lineno
        for node in ast.walk(build_ui)
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Attribute)
            and isinstance(target.value, ast.Name)
            and target.value.id == "self"
            and target.attr == "canvas"
            for target in node.targets
        )
    )
    menu_call_line = next(
        node.lineno
        for node in ast.walk(build_ui)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "self"
        and node.func.attr == "_build_menus"
    )

    assert canvas_assignment_line < menu_call_line, (
        "The canvas must exist before _build_menus() binds self.canvas.fit_to_view"
    )


def test_all_panels_exist_before_menus_are_built():
    build_ui = _main_window_methods()["_build_ui"]
    assignments = {}
    for node in ast.walk(build_ui):
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if (
                isinstance(target, ast.Attribute)
                and isinstance(target.value, ast.Name)
                and target.value.id == "self"
            ):
                assignments[target.attr] = node.lineno

    menu_call_line = next(
        node.lineno
        for node in ast.walk(build_ui)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "self"
        and node.func.attr == "_build_menus"
    )

    for widget_name in ("layers", "canvas", "properties", "timeline"):
        assert widget_name in assignments
        assert assignments[widget_name] < menu_call_line, (
            f"self.{widget_name} must be initialized before _build_menus()"
        )


def test_property_panel_emits_live_changes_without_apply_button():
    panel = (ROOT / "glorydial_next" / "ui" / "panels" / "widgets.py").read_text(encoding="utf-8")
    main = MAIN_WINDOW.read_text(encoding="utf-8")
    canvas = (ROOT / "glorydial_next" / "ui" / "canvas.py").read_text(encoding="utf-8")
    assert "changed = pyqtSignal(str, dict)" in panel
    assert "control.valueChanged.connect(self._emit_change)" in panel
    assert "self.name.textEdited.connect(self._emit_change)" in panel
    assert "self.properties.changed.connect(self.apply_properties)" in main
    assert "self.canvas.update_element(element)" in main
    assert "def update_element(self, element: Element)" in canvas
    assert "Применить изменения" not in panel
