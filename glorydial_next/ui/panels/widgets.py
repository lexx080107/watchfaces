"""Reusable UI panels for the new editor."""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QListWidget, QAbstractItemView,
    QListWidgetItem, QTreeWidget, QTreeWidgetItem, QHeaderView, QFormLayout,
    QSpinBox, QLineEdit, QComboBox, QCheckBox, QFrame, QSlider,
)
from glorydial_next.core.models import Project, Element


class SectionTitle(QLabel):
    def __init__(self, text: str):
        super().__init__(text)
        self.setObjectName("sectionTitle")


class LayersPanel(QWidget):
    selected = pyqtSignal(str)
    add_image = pyqtSignal()
    add_text = pyqtSignal()
    add_shape = pyqtSignal()
    delete = pyqtSignal(str)
    visibility = pyqtSignal(str, bool)
    duplicate = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("sidePanel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)
        layout.addWidget(SectionTitle("СЛОИ И ЭЛЕМЕНТЫ"))
        intro = QLabel("Состав вашего циферблата")
        intro.setObjectName("mutedText")
        layout.addWidget(intro)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setRootIsDecorated(False)
        self.tree.setIndentation(0)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.itemSelectionChanged.connect(self._on_select)
        self.tree.itemChanged.connect(self._on_item_changed)
        layout.addWidget(self.tree, 1)
        add_row = QHBoxLayout()
        for label, signal in [("＋ Изображение", self.add_image), ("＋ Текст", self.add_text)]:
            btn = QPushButton(label)
            btn.clicked.connect(signal.emit)
            add_row.addWidget(btn)
        layout.addLayout(add_row)
        extra_row = QHBoxLayout()
        shape_btn = QPushButton("＋ Фигура")
        shape_btn.clicked.connect(self.add_shape.emit)
        del_btn = QPushButton("Удалить")
        del_btn.setObjectName("dangerButton")
        del_btn.clicked.connect(self._delete_current)
        extra_row.addWidget(shape_btn)
        extra_row.addWidget(del_btn)
        layout.addLayout(extra_row)
        self._refreshing = False

    def refresh(self, project: Project, selected_id: str | None = None) -> None:
        self._refreshing = True
        self.tree.clear()
        for element in sorted(project.elements, key=lambda e: e.z, reverse=True):
            prefix = {"text": "T", "image": "▧", "shape": "◇"}.get(element.kind, "•")
            item = QTreeWidgetItem([f"{prefix}   {element.name}"])
            item.setData(0, Qt.ItemDataRole.UserRole, element.element_id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            item.setCheckState(0, Qt.CheckState.Checked if element.visible else Qt.CheckState.Unchecked)
            if element.locked:
                item.setForeground(0, QColor("#8996A5"))
            self.tree.addTopLevelItem(item)
            if element.element_id == selected_id:
                item.setSelected(True)
        self._refreshing = False

    def current_id(self) -> str | None:
        items = self.tree.selectedItems()
        return items[0].data(0, Qt.ItemDataRole.UserRole) if items else None

    def _on_select(self):
        if not self._refreshing:
            self.selected.emit(self.current_id() or "")

    def _on_item_changed(self, item, column):
        if self._refreshing:
            return
        element_id = item.data(0, Qt.ItemDataRole.UserRole)
        self.visibility.emit(element_id, item.checkState(0) == Qt.CheckState.Checked)

    def _delete_current(self):
        element_id = self.current_id()
        if element_id:
            self.delete.emit(element_id)


class PropertiesPanel(QWidget):
    changed = pyqtSignal(str, dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("sidePanel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(13)
        layout.addWidget(SectionTitle("СВОЙСТВА ЭЛЕМЕНТА"))
        self.empty = QLabel("Выберите элемент на холсте или в списке слоёв. Его параметры появятся здесь.")
        self.empty.setObjectName("mutedText")
        self.empty.setWordWrap(True)
        layout.addWidget(self.empty)
        self.form_widget = QWidget()
        form = QFormLayout(self.form_widget)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(11)
        self.name = QLineEdit()
        self.x = QSpinBox(); self.x.setRange(-4096, 4096); self.x.setSuffix(" px")
        self.y = QSpinBox(); self.y.setRange(-4096, 4096); self.y.setSuffix(" px")
        self.width = QSpinBox(); self.width.setRange(1, 4096); self.width.setSuffix(" px")
        self.height = QSpinBox(); self.height.setRange(1, 4096); self.height.setSuffix(" px")
        self.rotation = QSpinBox(); self.rotation.setRange(-360, 360); self.rotation.setSuffix("°")
        self.text = QLineEdit()
        self.font_size = QSpinBox(); self.font_size.setRange(6, 256); self.font_size.setSuffix(" px")
        self.color = QLineEdit()
        self.color.setPlaceholderText("#FFFFFF")
        for widget in (self.name, self.x, self.y, self.width, self.height, self.text, self.font_size, self.color, self.rotation):
            widget.setObjectName("propertyInput")
        form.addRow("Название", self.name)
        form.addRow("Координата X", self.x)
        form.addRow("Координата Y", self.y)
        form.addRow("Ширина", self.width)
        form.addRow("Высота", self.height)
        form.addRow("Поворот", self.rotation)
        form.addRow("Текст", self.text)
        form.addRow("Размер шрифта", self.font_size)
        form.addRow("Цвет текста", self.color)
        layout.addWidget(self.form_widget)
        self.hint = QLabel("Предпросмотр обновляется сразу при изменении параметров.")
        self.hint.setObjectName("mutedText")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        layout.addStretch(1)
        self._element_id: str | None = None
        self._kind = ""
        self._controls = (self.name, self.x, self.y, self.width, self.height,
                          self.rotation, self.text, self.font_size, self.color)
        self.name.textEdited.connect(self._emit_change)
        self.text.textEdited.connect(self._emit_change)
        self.color.textEdited.connect(self._emit_change)
        for control in (self.x, self.y, self.width, self.height, self.rotation, self.font_size):
            control.valueChanged.connect(self._emit_change)

    def show_element(self, element: Element | None):
        self._element_id = element.element_id if element else None
        self.empty.setVisible(element is None)
        self.form_widget.setVisible(element is not None)
        self.hint.setVisible(element is not None)
        if not element:
            return
        self._kind = element.kind
        values = (
            (self.name, element.name), (self.x, round(element.x)),
            (self.y, round(element.y)), (self.width, element.width),
            (self.height, element.height), (self.rotation, round(element.rotation)),
            (self.text, element.text), (self.font_size, element.font_size),
            (self.color, element.color),
        )
        for control, value in values:
            control.blockSignals(True)
            if isinstance(control, QLineEdit):
                control.setText(str(value))
            else:
                control.setValue(int(value))
            control.blockSignals(False)
        is_text = element.kind == "text"
        self.text.setEnabled(is_text)
        self.font_size.setEnabled(is_text)
        self.color.setEnabled(is_text)

    def _emit_change(self, *_args):
        if not self._element_id:
            return
        values = {
            "name": self.name.text().strip() or "Элемент",
            "x": self.x.value(), "y": self.y.value(),
            "width": self.width.value(), "height": self.height.value(),
            "rotation": self.rotation.value(),
        }
        if self._kind == "text":
            values.update(
                text=self.text.text(),
                font_size=self.font_size.value(),
                color=self.color.text().strip() or "#FFFFFF",
            )
        self.changed.emit(self._element_id, values)


class TimelinePanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("timelinePanel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 12)
        head = QHBoxLayout()
        head.addWidget(SectionTitle("ВРЕМЕННАЯ ШКАЛА"))
        head.addStretch(1)
        self.frame_label = QLabel("Статический кадр · 00:00")
        self.frame_label.setObjectName("mutedText")
        head.addWidget(self.frame_label)
        layout.addLayout(head)
        row = QHBoxLayout()
        self.track = QListWidget()
        self.track.setFlow(QListWidget.Flow.LeftToRight)
        self.track.setWrapping(False)
        self.track.setMaximumHeight(58)
        self.track.addItem(QListWidgetItem("Кадр 1 · Основное состояние"))
        row.addWidget(self.track, 1)
        layout.addLayout(row)
        note = QLabel("В этой сборке редактируется статичное состояние. Система кадров и анимаций будет подключена к проверенному BIN-движку отдельно.")
        note.setObjectName("mutedText")
        note.setWordWrap(True)
        layout.addWidget(note)

    def set_element(self, element: Element | None):
        self.frame_label.setText(f"Выбран: {element.name}" if element else "Нет выбранного элемента")
