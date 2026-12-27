"""Main application window for GloryDial Studio Next."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QAction, QKeySequence
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QLabel,
    QToolBar, QFileDialog, QMessageBox, QInputDialog, QStatusBar,
    QPushButton, QApplication, QDialog,
)

from glorydial_next.core.models import Project, Element
from glorydial_next.core.project_io import load_project, save_project
from glorydial_next.core.demo import create_demo_project
from glorydial_next.ui.canvas import WatchCanvasView
from glorydial_next.ui.panels import LayersPanel, PropertiesPanel, TimelinePanel
from glorydial_next.ui.dialogs import NewProjectDialog, LibraryDialog
from glorydial_next.ui.dialogs.hwt_porting import HwtPortingDialog


APP_QSS = r"""
QMainWindow, QWidget { background: #151B24; color: #E8EEF5; font-family: 'Segoe UI'; font-size: 10pt; }
QMenuBar { background: #1B2633; color: #E8EEF5; padding: 7px 10px; border-bottom: 1px solid #2E4052; }
QLabel { background: transparent; }
QLabel#sectionTitle { color: #77C9F4; font-size: 9pt; font-weight: 700; letter-spacing: 1.2px; padding: 3px 0 7px 0; border-bottom: 1px solid #34495C; }
QLabel#mutedText { color: #9BAABD; font-size: 9pt; }
QWidget#sidePanel { background: #1C2734; border: 1px solid #34485B; border-radius: 12px; }
QWidget#timelinePanel { background: #1C2734; border: 1px solid #34485B; border-radius: 12px; }
QGraphicsView#watchCanvas { background: #101720; border: 1px solid #2B3C4E; border-radius: 14px; }
QTreeWidget, QListWidget { background: #141E29; border: 1px solid #34495C; border-radius: 8px; padding: 7px; outline: 0; }
QTreeWidget::item, QListWidget::item { padding: 10px 8px; border-radius: 6px; margin: 2px 0; }
QTreeWidget::item:hover, QListWidget::item:hover { background: #26394B; }
QTreeWidget::item:selected, QListWidget::item:selected { background: #245477; color: #FFFFFF; }
QLineEdit, QSpinBox, QComboBox { background: #121C27; border: 1px solid #3B5065; border-radius: 7px; padding: 7px 9px; color: #F2F6FB; min-height: 24px; selection-background-color: #247EAA; }
QLineEdit:focus, QSpinBox:focus, QComboBox:focus { border: 1px solid #52B8ED; background: #172635; }
QPushButton { background: #26394B; border: 1px solid #405B73; border-radius: 8px; padding: 9px 11px; color: #EAF2F9; font-weight: 600; }
QPushButton:hover { background: #31516B; border-color: #59B8E9; }
QPushButton:pressed { background: #1C405A; }
QPushButton#primaryButton { background: #087FB5; border-color: #26A5E0; font-weight: 700; }
QPushButton#primaryButton:hover { background: #1296CF; }
QPushButton#dangerButton { color: #FFB0A8; border-color: #70464A; background: #35272D; }
QPushButton#dangerButton:hover { background: #56333A; }
QToolBar { background: #1B2633; border: none; border-bottom: 1px solid #34485B; spacing: 8px; padding: 10px 12px; }
QToolButton { background: #26394B; border: 1px solid #40566B; border-radius: 8px; padding: 8px 12px; color: #F1F6FC; }
QToolButton:hover { background: #31516B; border-color: #68B9E8; }
QToolButton:pressed { background: #213A50; }
QStatusBar { background: #1B2633; color: #A8B8C8; border-top: 1px solid #34485B; padding: 4px; }
QSplitter::handle { background: #151B24; width: 7px; }
QScrollBar:vertical { background: #141E29; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: #40566B; border-radius: 5px; min-height: 28px; }
QScrollBar::handle:vertical:hover { background: #5B88A8; }
QMenuBar::item:selected, QMenu::item:selected { background: #31465B; }
QMenu { background: #202936; border: 1px solid #3B4B5D; }
QToolBar { background: #202936; border: none; border-bottom: 1px solid #334254; spacing: 7px; padding: 8px 10px; }
QToolButton { background: #2A3746; border: 1px solid #405267; border-radius: 6px; padding: 7px 11px; color: #F1F6FC; }
QToolButton:hover { background: #354A60; border-color: #68B9E8; }
QToolButton:pressed { background: #213A50; }
QStatusBar { background: #202936; color: #9EADBC; border-top: 1px solid #334254; }
QFrame#sidePanel, QWidget#sidePanel { background: #202936; border: 1px solid #334254; border-radius: 9px; }
QWidget#timelinePanel { background: #202936; border: 1px solid #334254; border-radius: 9px; }
QLabel#sectionTitle { color: #8ECDF1; font-size: 9pt; font-weight: 700; letter-spacing: 1px; }
QLabel#mutedText { color: #92A1B1; }
QTreeWidget, QListWidget { background: #18212C; border: 1px solid #354658; border-radius: 6px; padding: 5px; outline: 0; }
QTreeWidget::item, QListWidget::item { padding: 8px 6px; border-radius: 4px; }
QTreeWidget::item:selected, QListWidget::item:selected { background: #31516B; color: white; }
QLineEdit, QSpinBox, QComboBox { background: #18212C; border: 1px solid #405267; border-radius: 5px; padding: 6px; color: #EEF4FA; min-height: 22px; }
QPushButton { background: #2D3C4D; border: 1px solid #43566B; border-radius: 6px; padding: 7px 10px; color: #EAF2F9; }
QPushButton:hover { background: #3A5067; }
QPushButton#primaryButton { background: #1676A8; border-color: #2397D2; font-weight: 600; }
QPushButton#primaryButton:hover { background: #218FC2; }
QPushButton#dangerButton { color: #FFB0A8; }
QSplitter::handle { background: #171D26; width: 5px; }
QScrollBar:vertical { background: #18212C; width: 10px; }
QScrollBar::handle:vertical { background: #43576B; border-radius: 4px; min-height: 25px; }
"""


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("GloryDial Studio Next · 0.3.2")
        self.resize(1540, 960)
        self.setMinimumSize(1120, 720)
        self.project = create_demo_project()
        self.current_path: str | None = None
        self.selected_id: str | None = None
        self._build_ui()
        self._connect_signals()
        self._refresh()

    def _build_ui(self):
        self.setStyleSheet(APP_QSS)
        root = QWidget()
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(12, 10, 12, 10)
        root_layout.setSpacing(9)
        workspace = QSplitter(Qt.Orientation.Horizontal)
        self.layers = LayersPanel()
        self.canvas = WatchCanvasView()
        self.properties = PropertiesPanel()
        workspace.addWidget(self.layers)
        workspace.addWidget(self.canvas)
        workspace.addWidget(self.properties)
        workspace.setStretchFactor(0, 0)
        workspace.setStretchFactor(1, 1)
        workspace.setStretchFactor(2, 0)
        workspace.setSizes([255, 940, 300])
        self.layers.setMinimumWidth(220); self.layers.setMaximumWidth(360)
        self.properties.setMinimumWidth(270); self.properties.setMaximumWidth(390)
        root_layout.addWidget(workspace, 1)
        self.timeline = TimelinePanel()
        self.timeline.setMinimumHeight(145); self.timeline.setMaximumHeight(190)
        root_layout.addWidget(self.timeline)
        self.setCentralWidget(root)
        # Menus are built only after the canvas and panels exist. In particular,
        # the View > Fit action binds directly to self.canvas.fit_to_view.
        self._build_menus()
        self._build_toolbar()
        self.status = QStatusBar(); self.setStatusBar(self.status)
        self.status_text = QLabel(); self.status.addPermanentWidget(self.status_text)

    def _build_menus(self):
        file_menu = self.menuBar().addMenu("Файл")
        self._action(file_menu, "Новый проект…", self.new_project, "Ctrl+N")
        self._action(file_menu, "Открыть проект…", self.open_project, "Ctrl+O")
        self._action(file_menu, "Сохранить", self.save_project, "Ctrl+S")
        self._action(file_menu, "Сохранить как…", self.save_project_as, "Ctrl+Shift+S")
        file_menu.addSeparator()
        self._action(file_menu, "Экспорт предпросмотра в PNG…", self.export_png)
        self._action(file_menu, "Открыть Huawei HWT…", self.choose_hwt_file)
        file_menu.addSeparator()
        self._action(file_menu, "Выход", self.close, "Alt+F4")
        edit_menu = self.menuBar().addMenu("Элементы")
        self._action(edit_menu, "Добавить изображение…", self.add_image)
        self._action(edit_menu, "Добавить текст…", self.add_text)
        self._action(edit_menu, "Добавить фигуру", self.add_shape)
        self._action(edit_menu, "Удалить выбранный элемент", self.delete_selected, "Delete")
        tools_menu = self.menuBar().addMenu("Инструменты")
        self._action(tools_menu, "Библиотека шаблонов…", self.open_library)
        self._action(tools_menu, "Портирование…", self.open_porting)
        view_menu = self.menuBar().addMenu("Вид")
        self._action(view_menu, "Вписать дисплей в область", self.canvas.fit_to_view, "F")
        help_menu = self.menuBar().addMenu("Справка")
        self._action(help_menu, "О программе", self.about)

    def _build_toolbar(self):
        toolbar = QToolBar("Основные действия", self)
        toolbar.setMovable(False)
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.addToolBar(toolbar)
        entries = [
            ("Новый", self.new_project), ("Открыть", self.open_project), ("Сохранить", self.save_project),
            ("Экспорт PNG", self.export_png), ("Открыть HWT", self.choose_hwt_file),
            ("Добавить изображение", self.add_image), ("Добавить текст", self.add_text),
            ("Библиотека", self.open_library), ("Портировать HWT", self.open_porting),
        ]
        for index, (label, handler) in enumerate(entries):
            if index in (3, 4, 6): toolbar.addSeparator()
            toolbar.addAction(label, handler)

    def _action(self, menu, text, handler, shortcut=None):
        action = QAction(text, self)
        action.triggered.connect(handler)
        if shortcut: action.setShortcut(QKeySequence(shortcut))
        menu.addAction(action)
        return action

    def _connect_signals(self):
        self.layers.selected.connect(self.select_element)
        self.layers.add_image.connect(self.add_image)
        self.layers.add_text.connect(self.add_text)
        self.layers.add_shape.connect(self.add_shape)
        self.layers.delete.connect(self.delete_element)
        self.layers.visibility.connect(self.set_visibility)
        self.properties.changed.connect(self.apply_properties)
        self.canvas.selection_changed.connect(self.select_element)
        self.canvas.element_moved.connect(self.move_element)

    def _refresh(self):
        self.layers.refresh(self.project, self.selected_id)
        self.canvas.load_project(self.project, self.selected_id)
        element = self.project.get_element(self.selected_id)
        self.properties.show_element(element)
        self.timeline.set_element(element)
        self.status_text.setText(f"{self.project.width} × {self.project.height} px  ·  {self.project.shape}  ·  Элементов: {len(self.project.elements)}")
        title_path = Path(self.current_path).name if self.current_path else "Без имени"
        self.setWindowTitle(f"{self.project.name} — {title_path} · GloryDial Studio Next")

    def _select_and_refresh(self, element_id: str | None):
        self.selected_id = element_id
        self.layers.refresh(self.project, element_id)
        self.properties.show_element(self.project.get_element(element_id))
        self.timeline.set_element(self.project.get_element(element_id))
        self.canvas.select_element(element_id)

    def select_element(self, element_id: str):
        self.selected_id = element_id or None
        element = self.project.get_element(self.selected_id)
        self.properties.show_element(element)
        self.timeline.set_element(element)
        if self.layers.current_id() != self.selected_id:
            self.layers.refresh(self.project, self.selected_id)
        # Avoid recursively rebuilding the canvas on simple selection changes.
        if self.selected_id and self.selected_id in self.canvas.items_by_id:
            self.canvas.select_element(self.selected_id)
        self._update_status()

    def _update_status(self):
        self.status_text.setText(f"{self.project.width} × {self.project.height} px  ·  {self.project.shape}  ·  Элементов: {len(self.project.elements)}")

    def new_project(self):
        dialog = NewProjectDialog(self)
        if dialog.exec():
            self.project = dialog.create_project()
            self.current_path = None; self.selected_id = None
            self._refresh()

    def open_project(self):
        path, _ = QFileDialog.getOpenFileName(self, "Открыть проект GloryDial", "", "Проект GloryDial (*.gdpj);;JSON (*.json)")
        if not path: return
        try:
            self.project = load_project(path)
            self.current_path = path; self.selected_id = None
            self._refresh()
        except Exception as exc:
            QMessageBox.critical(self, "Не удалось открыть проект", str(exc))

    def save_project(self):
        if not self.current_path:
            return self.save_project_as()
        try:
            save_project(self.project, self.current_path)
            self.status.showMessage("Проект сохранён", 3500)
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка сохранения", str(exc))

    def save_project_as(self):
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить проект", f"{self.project.name}.gdpj", "Проект GloryDial (*.gdpj)")
        if not path: return
        if not path.lower().endswith(".gdpj"): path += ".gdpj"
        self.current_path = path
        self.save_project()
        self._refresh()

    def export_png(self):
        path, _ = QFileDialog.getSaveFileName(self, "Экспорт предпросмотра", "watchface-preview.png", "PNG (*.png)")
        if not path: return
        try:
            self.canvas.export_png(path)
            self.status.showMessage("Предпросмотр экспортирован в PNG", 4000)
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка экспорта", str(exc))

    def add_image(self):
        path, _ = QFileDialog.getOpenFileName(self, "Добавить изображение", "", "Изображения (*.png *.jpg *.jpeg *.bmp *.webp);;Все файлы (*.*)")
        if not path: return
        from PyQt6.QtGui import QPixmap
        pix = QPixmap(path)
        if pix.isNull():
            QMessageBox.warning(self, "Изображение не прочитано", "Файл не удалось открыть как изображение.")
            return
        data = Path(path).read_bytes()
        scale = min(1.0, 320 / max(pix.width(), pix.height()))
        width = max(1, round(pix.width() * scale)); height = max(1, round(pix.height() * scale))
        element = Element.image_from_bytes(Path(path).stem, data,
                    (self.project.width-width)/2, (self.project.height-height)/2, width, height)
        self.project.add_element(element)
        self._after_element_change(element.element_id)

    def add_text(self):
        text, ok = QInputDialog.getText(self, "Добавить текст", "Текст элемента:", text="12:45")
        if not ok or not text: return
        element = Element(name="Текст", kind="text", text=text,
                          x=self.project.width*0.18, y=self.project.height*0.42,
                          width=round(self.project.width*0.64), height=74, font_size=48)
        self.project.add_element(element)
        self._after_element_change(element.element_id)

    def add_shape(self):
        element = Element(name="Декоративный круг", kind="shape", shape_type="ellipse",
                          x=self.project.width*0.4, y=self.project.height*0.4,
                          width=80, height=80, fill="#247EAA", stroke="#BDEBFF")
        self.project.add_element(element)
        self._after_element_change(element.element_id)

    def _after_element_change(self, element_id: str | None):
        self.selected_id = element_id
        self._refresh()
        self.canvas.select_element(element_id)

    def move_element(self, element_id: str, x: float, y: float):
        element = self.project.get_element(element_id)
        if element:
            element.x = x; element.y = y
            self.properties.show_element(element)
            self._update_status()

    def apply_properties(self, element_id: str, values: dict):
        element = self.project.get_element(element_id)
        if not element: return
        for key, value in values.items():
            if key in {"name", "x", "y", "width", "height", "rotation", "text", "font_size", "color"}:
                setattr(element, key, value)
        self.canvas.update_element(element)
        self._update_status()

    def set_visibility(self, element_id: str, visible: bool):
        element = self.project.get_element(element_id)
        if element:
            element.visible = visible
            self._refresh()

    def delete_selected(self):
        if self.selected_id:
            self.delete_element(self.selected_id)

    def delete_element(self, element_id: str):
        element = self.project.get_element(element_id)
        if not element: return
        answer = QMessageBox.question(self, "Удалить элемент", f"Удалить «{element.name}»?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes: return
        self.project.remove_element(element_id)
        self.selected_id = None
        self._refresh()

    def open_library(self):
        try:
            dialog = LibraryDialog(self)
            dialog.template_selected.connect(self.add_template)
            dialog.hwt_downloaded.connect(self.open_hwt_file)
            dialog.exec()
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Не удалось открыть библиотеку",
                f"Библиотека не открылась. Программа продолжит работу.\\n\\n{exc}",
            )

    def add_template(self, key: str):
        w, h = self.project.width, self.project.height
        elements: list[Element] = []
        if key == "analog":
            import math
            radius = min(w, h) * 0.34
            for hour in range(1, 13):
                angle = math.radians(hour * 30 - 90)
                tx = w/2 + math.cos(angle)*radius - 22
                ty = h/2 + math.sin(angle)*radius - 22
                elements.append(Element(name=f"Час {hour}", kind="text", text=str(hour), x=tx, y=ty, width=44, height=44, font_size=24))
            elements.append(Element(name="Центральная метка", kind="shape", x=w/2-7, y=h/2-7, width=14, height=14, fill="#EBCB80", stroke="#EBCB80"))
        elif key == "digital":
            elements.extend([
                Element(name="Время", kind="text", text="10:08", x=w*.12, y=h*.33, width=w*.76, height=90, font_size=max(36, int(w*.16))),
                Element(name="Дата", kind="text", text="ПОНЕДЕЛЬНИК · 27", x=w*.12, y=h*.52, width=w*.76, height=42, font_size=18, color="#69C6F0"),
            ])
        elif key == "sport":
            elements.extend([
                Element(name="Время", kind="text", text="10:08", x=w*.12, y=h*.25, width=w*.76, height=90, font_size=max(36, int(w*.16))),
                Element(name="Показатель 1", kind="text", text="8 642 ШАГА", x=w*.12, y=h*.53, width=w*.76, height=40, font_size=19, color="#92D5A9"),
                Element(name="Показатель 2", kind="text", text="АКТИВНОСТЬ 72%", x=w*.12, y=h*.63, width=w*.76, height=40, font_size=17, color="#F1C46D"),
            ])
        for item in elements:
            self.project.add_element(item)
        self._after_element_change(elements[-1].element_id if elements else None)
        self.status.showMessage("Шаблон добавлен. Это редактируемые элементы, а не готовый BIN.", 5000)

    def choose_hwt_file(self, _checked: bool = False):
        self.open_hwt_file()

    def open_hwt_file(self, path: str | None = None, source_info: dict | None = None):
        dialog = HwtPortingDialog(
            self, path, source_info,
            target_size=(self.project.width, self.project.height),
            target_device=self.project.target_device,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.imported_project is not None:
            self.project = dialog.imported_project
            self.current_path = None
            self.selected_id = None
            self._refresh()
            self.status.showMessage("Huawei HWT импортирован: превью и извлечённые ресурсы доступны в слоях", 7000)

    def open_porting(self):
        self.open_hwt_file()

    def about(self):
        QMessageBox.information(
            self, "О программе",
            "GloryDial Studio Next 0.3.2\n\n"
            "Визуальный редактор циферблатов с каталогом русскоязычных Huawei HWT.\n"
            "Поддерживается чтение HWT с бинарным watchface (в том числе вложенный пакет),\n"
            "извлечение графики, импорт ресурсов в проект и портирование поддерживаемых\n"
            "элементов в UTE/GloryFit BIN V3/V4 с проверкой и отчётом.\n\n"
            "Элементы Huawei, для которых не найден подтверждённый эквивалент, блокируют\n"
            "полный экспорт и перечисляются в отчёте. Доступен отдельный статический режим."
        )
