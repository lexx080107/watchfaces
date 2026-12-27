"""Dialogs: new-project wizard, template library, and honest porting status."""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox,
    QSpinBox, QFormLayout, QLineEdit, QListWidget, QListWidgetItem,
    QFileDialog, QMessageBox, QDialogButtonBox, QTabWidget,
)
from glorydial_next.ui.dialogs.huawei_catalog import HuaweiCatalogWidget
from glorydial_next.core.models import Project, Element


class NewProjectDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Новый циферблат")
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        intro = QLabel("Выберите форму и точное разрешение дисплея. Эти параметры можно будет изменить позднее.")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        form = QFormLayout()
        self.name = QLineEdit("Мой циферблат")
        self.shape = QComboBox(); self.shape.addItem("Круглый", "round"); self.shape.addItem("Квадратный", "square"); self.shape.addItem("Прямоугольный", "rectangular")
        self.width = QSpinBox(); self.width.setRange(16, 4096); self.width.setValue(466)
        self.height = QSpinBox(); self.height.setRange(16, 4096); self.height.setValue(466)
        self.device = QLineEdit("Собственные размеры")
        form.addRow("Название проекта", self.name)
        form.addRow("Форма дисплея", self.shape)
        form.addRow("Ширина, px", self.width)
        form.addRow("Высота, px", self.height)
        form.addRow("Устройство / профиль", self.device)
        layout.addLayout(form)
        self.shape.currentIndexChanged.connect(self._shape_changed)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _shape_changed(self, index):
        shape = self.shape.currentData()
        presets = {"round": (466, 466), "square": (454, 454), "rectangular": (410, 502)}
        self.width.setValue(presets[shape][0]); self.height.setValue(presets[shape][1])

    def create_project(self) -> Project:
        return Project(name=self.name.text().strip() or "Мой циферблат",
                       width=self.width.value(), height=self.height.value(),
                       shape=self.shape.currentData(), target_device=self.device.text().strip() or "Собственные размеры")


class LibraryDialog(QDialog):
    template_selected = pyqtSignal(str)
    hwt_downloaded = pyqtSignal(str, object)

    TEMPLATES = [
        ("analog", "Аналоговый старт", "Круглая композиция с часовыми цифрами и центральной осью"),
        ("digital", "Цифровой минимализм", "Крупное время, дата и аккуратная подпись"),
        ("sport", "Спортивный", "Время и компактные информационные блоки"),
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Библиотека циферблатов и шаблонов")
        self.setMinimumSize(1080, 680)
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()

        template_tab = QWidget()
        template_layout = QVBoxLayout(template_tab)
        title = QLabel("СТАРТОВЫЕ ШАБЛОНЫ GLORYDIAL")
        title.setObjectName("sectionTitle")
        template_layout.addWidget(title)
        desc = QLabel(
            "Три встроенных редактируемых макета для быстрого старта. "
            "Они создаются из элементов проекта, а не являются готовыми BIN-файлами."
        )
        desc.setWordWrap(True)
        desc.setObjectName("mutedText")
        template_layout.addWidget(desc)
        self.list = QListWidget()
        for key, name, description in self.TEMPLATES:
            item = QListWidgetItem(f"{name}\n{description}")
            item.setData(Qt.ItemDataRole.UserRole, key)
            self.list.addItem(item)
        self.list.setCurrentRow(0)
        template_layout.addWidget(self.list, 1)
        apply_button = QPushButton("Добавить выбранный макет в проект")
        apply_button.setObjectName("primaryButton")
        apply_button.clicked.connect(self._accept_template)
        template_layout.addWidget(apply_button)

        self.huawei_catalog = HuaweiCatalogWidget()
        self.huawei_catalog.hwt_downloaded.connect(self.hwt_downloaded.emit)
        self.tabs.addTab(template_tab, "Стартовые шаблоны")
        self.tabs.addTab(self.huawei_catalog, "Huawei · русские HWT")
        layout.addWidget(self.tabs, 1)

        footer = QHBoxLayout()
        footer.addStretch(1)
        close_button = QPushButton("Закрыть")
        close_button.clicked.connect(self.accept)
        footer.addWidget(close_button)
        layout.addLayout(footer)

    def _accept_template(self):
        item = self.list.currentItem()
        if item:
            self.template_selected.emit(item.data(Qt.ItemDataRole.UserRole))
            self.accept()

