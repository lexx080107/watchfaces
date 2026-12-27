"""Searchable catalog of Russian Huawei watch faces."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt, QThread, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit,
    QComboBox, QTableWidget, QTableWidgetItem, QHeaderView,
    QAbstractItemView, QFileDialog, QMessageBox,
)

from glorydial_next.library.huawei_catalog import load_catalog, available_models, download_hwt


class _DownloadWorker(QThread):
    completed = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, entry: dict, destination: str, parent=None):
        super().__init__(parent)
        self.entry = entry
        self.destination = destination

    def run(self) -> None:
        try:
            path = download_hwt(self.entry, self.destination)
        except Exception as exc:
            self.failed.emit(str(exc))
        else:
            self.completed.emit(str(path))


class HuaweiCatalogWidget(QWidget):
    """Catalog UI with Russian-only filter, source links and verified HWT downloads."""

    hwt_downloaded = pyqtSignal(str, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.catalog = load_catalog()
        self.entries = list(self.catalog["items"])
        self.entries_by_id = {entry["id"]: entry for entry in self.entries}
        self.worker: _DownloadWorker | None = None
        self.pending_entry: dict | None = None
        self.setObjectName("sidePanel")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(9)

        intro = QLabel(
            f"{len(self.entries)} русифицированных циферблатов Huawei. "
            "В каталог включены только публикации, где язык указан как русский."
        )
        intro.setWordWrap(True)
        intro.setObjectName("mutedText")
        layout.addWidget(intro)

        filters = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск по названию, модели или автору…")
        self.model_filter = QComboBox()
        self.model_filter.addItem("Все модели", "")
        for model in available_models(self.entries):
            self.model_filter.addItem(model, model)
        self.type_filter = QComboBox()
        self.type_filter.addItem("Все типы", "")
        for face_type in sorted({item["type"] for item in self.entries}):
            self.type_filter.addItem(face_type, face_type)
        filters.addWidget(self.search, 2)
        filters.addWidget(self.model_filter, 1)
        filters.addWidget(self.type_filter, 1)
        layout.addLayout(filters)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Циферблат", "Модели Huawei", "Тип", "Экран", "Размер", "Автор"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        layout.addWidget(self.table, 1)

        self.details = QLabel("Выберите циферблат, чтобы увидеть сведения и скачать исходный HWT.")
        self.details.setWordWrap(True)
        self.details.setObjectName("mutedText")
        layout.addWidget(self.details)

        actions = QHBoxLayout()
        self.download_button = QPushButton("Скачать HWT")
        self.download_button.setObjectName("primaryButton")
        self.download_button.setEnabled(False)
        self.source_button = QPushButton("Открыть публикацию")
        self.source_button.setEnabled(False)
        self.preview_button = QPushButton("Превью")
        self.preview_button.setEnabled(False)
        actions.addWidget(self.download_button)
        actions.addWidget(self.source_button)
        actions.addWidget(self.preview_button)
        layout.addLayout(actions)

        self.status = QLabel("Файлы скачиваются непосредственно из публикаций авторов; в установщик чужие HWT не включены.")
        self.status.setWordWrap(True)
        self.status.setObjectName("mutedText")
        layout.addWidget(self.status)

        self.search.textChanged.connect(self.refresh)
        self.model_filter.currentIndexChanged.connect(self.refresh)
        self.type_filter.currentIndexChanged.connect(self.refresh)
        self.download_button.clicked.connect(self.download_selected)
        self.source_button.clicked.connect(self.open_source)
        self.preview_button.clicked.connect(self.open_preview)
        self.refresh()

    def _filtered_entries(self) -> list[dict]:
        term = self.search.text().strip().casefold()
        model = self.model_filter.currentData()
        face_type = self.type_filter.currentData()
        filtered = []
        for entry in self.entries:
            if model and model not in entry.get("models", []):
                continue
            if face_type and entry.get("type") != face_type:
                continue
            haystack = " ".join([
                entry.get("name", ""), entry.get("filename", ""),
                entry.get("author", ""), " ".join(entry.get("models", [])),
            ]).casefold()
            if term and term not in haystack:
                continue
            filtered.append(entry)
        return filtered

    def refresh(self, *_args) -> None:
        rows = self._filtered_entries()
        self.table.setRowCount(len(rows))
        for row, entry in enumerate(rows):
            values = [
                entry["name"],
                ", ".join(entry.get("models", [])),
                entry["type"],
                entry.get("screen", "—"),
                f'{entry["size_kb"]:.1f} КБ',
                entry["author"],
            ]
            for col, value in enumerate(values):
                cell = QTableWidgetItem(value)
                if col == 0:
                    cell.setData(Qt.ItemDataRole.UserRole, entry["id"])
                if col == 1:
                    cell.setToolTip(value)
                self.table.setItem(row, col, cell)
        if rows:
            self.table.selectRow(0)
        else:
            self.details.setText("По заданным фильтрам ничего не найдено.")
            self.download_button.setEnabled(False)
            self.source_button.setEnabled(False)
            self.preview_button.setEnabled(False)
        self.status.setText(f"Найдено: {len(rows)} из {len(self.entries)} русифицированных циферблатов.")

    def selected_entry(self) -> dict | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        cell = self.table.item(row, 0)
        if cell is None:
            return None
        return self.entries_by_id.get(cell.data(Qt.ItemDataRole.UserRole))

    def _selection_changed(self) -> None:
        entry = self.selected_entry()
        enabled = entry is not None
        self.download_button.setEnabled(enabled and self.worker is None)
        self.source_button.setEnabled(enabled)
        self.preview_button.setEnabled(bool(entry and entry.get("preview_url")))
        if not entry:
            return
        features = ", ".join(entry.get("features", [])) or "не указаны"
        self.details.setText(
            f'<b>{entry["name"]}</b> · {entry["language"]}<br>'
            f'Файл: {entry["filename"]}<br>'
            f'Поддерживаемые модели: {", ".join(entry.get("models", []))}<br>'
            f'Автор: {entry["author"]} · Функции: {features}<br>'
            f'{entry.get("description", "")}'
        )

    def open_source(self) -> None:
        entry = self.selected_entry()
        if entry:
            QDesktopServices.openUrl(QUrl(entry["post_url"]))

    def open_preview(self) -> None:
        entry = self.selected_entry()
        if entry and entry.get("preview_url"):
            QDesktopServices.openUrl(QUrl(entry["preview_url"]))

    def download_selected(self) -> None:
        entry = self.selected_entry()
        if not entry or self.worker is not None:
            return
        default_name = Path(entry["filename"]).name
        default_path = str(Path.home() / "Downloads" / default_name)
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить циферблат Huawei", default_path, "Huawei Watch Face (*.hwt)")
        if not path:
            return
        if not path.lower().endswith(".hwt"):
            path += ".hwt"
        self.pending_entry = dict(entry)
        self.worker = _DownloadWorker(entry, path, self)
        self.worker.completed.connect(self._download_completed)
        self.worker.failed.connect(self._download_failed)
        self.worker.finished.connect(self._worker_finished)
        self.worker.finished.connect(self.worker.deleteLater)
        self.download_button.setEnabled(False)
        self.download_button.setText("Скачивание…")
        self.status.setText("Загружаем HWT и проверяем целостность архива…")
        self.worker.start()

    def _worker_finished(self) -> None:
        self.worker = None
        self.download_button.setText("Скачать HWT")
        self.download_button.setEnabled(self.selected_entry() is not None)

    def _download_completed(self, path: str) -> None:
        self.status.setText(f"Файл скачан и проверен: {path}")
        QMessageBox.information(self, "Загрузка завершена", f"HWT сохранён и проверен как целый архив:\n{path}\n\nОткрываю окно импорта и портирования.")
        self.hwt_downloaded.emit(path, self.pending_entry or {})
        self.pending_entry = None

    def _download_failed(self, message: str) -> None:
        self.pending_entry = None
        self.status.setText("Автоматическая загрузка не удалась. Можно открыть публикацию и скачать файл в браузере.")
        QMessageBox.warning(
            self, "Не удалось скачать HWT",
            f"{message}\n\n4PDA может ограничивать прямые загрузки. Откройте публикацию и скачайте файл в браузере.",
        )
        self.open_source()

    def closeEvent(self, event) -> None:
        if self.worker is not None and self.worker.isRunning():
            self.status.setText("Загрузка ещё выполняется. Дождитесь окончания проверки HWT.")
            event.ignore()
            return
        event.accept()
