"""Huawei HWT inspection, editable import and UTE BIN porting dialog."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QImage, QPixmap
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout,
    QLabel, QMessageBox, QPushButton, QSpinBox, QTextEdit, QVBoxLayout,
)

from glorydial_next.porting.converter import (
    PortingError, build_editable_project, port_huawei_semantic,
    port_huawei_snapshot,
)
from glorydial_next.porting.huawei_hwt import open_hwt, extract_hwt



def pil_to_qimage(image):
    """Copy a Pillow image into Qt-owned RGBA memory safely."""
    rgba = image.convert("RGBA")
    raw = rgba.tobytes("raw", "RGBA")
    return QImage(
        raw, rgba.width, rgba.height, rgba.width * 4,
        QImage.Format.Format_RGBA8888,
    ).copy()


class HwtPortingDialog(QDialog):
    """Opens HWT, exposes source assets, and builds target UTE BIN with a report."""

    def __init__(self, parent=None, file_path: str | None = None, source_info: dict | None = None,
                 target_size: tuple[int, int] | None = None, target_device: str | None = None):
        super().__init__(parent)
        self.setWindowTitle("Huawei HWT · импорт и портирование")
        self.setMinimumSize(780, 650)
        self.face = None
        self.file_path: str | None = None
        self.imported_project = None
        self.source_info = dict(source_info or {})
        self.target_size = target_size
        self.target_device = target_device or "Целевое устройство не выбрано"

        root = QVBoxLayout(self)
        intro = QLabel(
            "Откройте Huawei HWT. Программа извлечёт изображения и разметку, "
            "проверит переносимые функции и соберёт целевой BIN. Укажите точное разрешение "
            "экрана ваших часов: размер Huawei по умолчанию не обязательно подходит целевому устройству."
        )
        intro.setWordWrap(True)
        intro.setObjectName("mutedText")
        root.addWidget(intro)

        file_row = QHBoxLayout()
        self.path_label = QLabel("Файл HWT не выбран")
        self.path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        browse = QPushButton("Выбрать HWT…")
        browse.clicked.connect(self.browse_file)
        file_row.addWidget(self.path_label, 1)
        file_row.addWidget(browse)
        root.addLayout(file_row)

        preview_row = QHBoxLayout()
        self.preview_caption = QLabel("Исходный циферблат Huawei")
        self.preview_caption.setObjectName("sectionTitle")
        self.preview = QLabel("Предпросмотр Huawei")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(220, 220)
        self.preview.setMaximumWidth(280)
        self.preview.setStyleSheet("background:#101820;border:1px solid #405267;border-radius:8px;")
        preview_column = QVBoxLayout()
        preview_column.addWidget(self.preview_caption)
        preview_column.addWidget(self.preview, 1)
        preview_row.addLayout(preview_column)
        self.details = QTextEdit()
        self.details.setReadOnly(True)
        self.details.setPlaceholderText("Здесь появятся сведения о модели, разрешении, слоях и изображениях.")
        preview_row.addWidget(self.details, 1)
        root.addLayout(preview_row, 1)

        form = QFormLayout()
        self.width = QSpinBox(); self.width.setRange(16, 4096); self.width.setValue(466)
        self.height = QSpinBox(); self.height.setRange(16, 4096); self.height.setValue(466)
        self.version = QComboBox(); self.version.addItem("V3 · LZ4", 3); self.version.addItem("V4 · LZ4", 4)
        self.mode = QComboBox()
        self.mode.addItem("Перенос функций и элементов", "semantic")
        self.mode.addItem("Только статическая картинка", "snapshot")
        self.partial = QCheckBox("Разрешить частичный перенос, если часть функций Huawei несовместима")
        self.partial.setChecked(False)
        form.addRow("Целевая ширина, px", self.width)
        form.addRow("Целевая высота, px", self.height)
        form.addRow("Целевой BIN", self.version)
        form.addRow("Режим", self.mode)
        form.addRow("", self.partial)
        root.addLayout(form)

        self.report = QTextEdit()
        self.report.setReadOnly(True)
        self.report.setMaximumHeight(150)
        self.report.setPlaceholderText("После проверки здесь появится отчёт портирования.")
        root.addWidget(self.report)

        actions = QHBoxLayout()
        self.extract_button = QPushButton("Сохранить все ресурсы в папку…")
        self.extract_button.setEnabled(False)
        self.extract_button.clicked.connect(self.extract_all_resources)
        self.import_button = QPushButton("Импортировать превью и ресурсы")
        self.import_button.setEnabled(False)
        self.import_button.clicked.connect(self.import_to_editor)
        self.export_button = QPushButton("Портировать и сохранить BIN…")
        self.export_button.setObjectName("primaryButton")
        self.export_button.setEnabled(False)
        self.export_button.clicked.connect(self.export_bin)
        close_button = QPushButton("Закрыть")
        close_button.clicked.connect(self.reject)
        actions.addWidget(self.extract_button)
        actions.addWidget(self.import_button)
        actions.addStretch(1)
        actions.addWidget(self.export_button)
        actions.addWidget(close_button)
        root.addLayout(actions)

        self.mode.currentIndexChanged.connect(self._mode_changed)
        self.partial.stateChanged.connect(self._update_actions)
        if file_path:
            self.load_file(file_path)

    def browse_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Открыть циферблат Huawei", "",
            "Huawei Watch Face (*.hwt);;Все файлы (*.*)",
        )
        if path:
            self.load_file(path)

    def load_file(self, path: str) -> bool:
        try:
            face = open_hwt(path)
        except Exception as exc:
            self.face = None
            self.file_path = None
            self.path_label.setText("Файл не удалось открыть")
            self.details.clear()
            self.report.setPlainText(f"Ошибка чтения HWT:\n{exc}")
            self.preview.setPixmap(QPixmap())
            self.preview.setText("Ошибка HWT")
            self._update_actions()
            QMessageBox.critical(self, "Ошибка Huawei HWT", str(exc))
            return False

        self.face = face
        self.file_path = str(Path(path).resolve())
        self.path_label.setText(Path(path).name)
        if self.target_size:
            self.width.setValue(self.target_size[0] + (self.target_size[0] % 2))
            self.height.setValue(self.target_size[1])
        else:
            self.width.setValue(face.width + (face.width % 2))
            self.height.setValue(face.height)
        summary = face.summary()
        summary += f"\nАвтор: {face.author or 'не указан'}"
        language = self.source_info.get("language") or "Не подтверждён для локального файла"
        summary += f"\nЯзык: {language}"
        summary += f"\nЦелевое устройство: {self.target_device}"
        summary += f"\nКод экрана: {face.screen_code or 'не указан'} · Версия: {face.version or 'не указана'}"
        summary += f"\nПоддерживаемые слои: {sum(layer.kind in {'image','text','digit','number','hand'} for layer in face.layers)}"
        summary += f"\nТребуют проверки/особой обработки: {sum(layer.kind in {'bar','arc','unknown'} or layer.widget for layer in face.layers)}"
        summary += "\n\nРазмеры ниже — ЦЕЛЕВОЙ экран. При открытии из редактора используются размеры текущего проекта; при прямом открытии HWT — размеры исходного Huawei."
        if face.warnings:
            summary += "\n\nПредупреждения:\n" + "\n".join("• " + item for item in face.warnings)
        self.details.setPlainText(summary)
        self.report.clear()
        if face.cover:
            qimage = pil_to_qimage(face.cover)
            pixmap = QPixmap.fromImage(qimage).scaled(
                250, 250, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self.preview.setPixmap(pixmap)
            self.preview.setText("")
        else:
            self.preview.setPixmap(QPixmap())
            self.preview.setText("Нет обложки\nHWT-ресурсы прочитаны")
        self._update_actions()
        return True

    def _mode_changed(self, *_args) -> None:
        snapshot = self.mode.currentData() == "snapshot"
        self.partial.setEnabled(not snapshot)
        if snapshot:
            self.partial.setChecked(False)
        self._update_actions()

    def _update_actions(self, *_args) -> None:
        loaded = self.face is not None
        self.extract_button.setEnabled(loaded)
        self.import_button.setEnabled(loaded)
        self.export_button.setEnabled(loaded)

    def extract_all_resources(self) -> None:
        if not self.face or not self.file_path:
            return
        destination = QFileDialog.getExistingDirectory(self, "Папка для ресурсов Huawei")
        if not destination:
            return
        try:
            manifest = extract_hwt(self.file_path, destination)
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка извлечения HWT", str(exc))
            return
        QMessageBox.information(
            self, "Ресурсы извлечены",
            f"Изображений: {manifest['image_count']}\n"
            f"Дополнительных файлов: {len(manifest.get('extra_resources', []))}\n"
            f"Папка: {destination}\n"
            "Рядом с файлами сохранён manifest.json с исходными именами и SHA-256.",
        )

    def import_to_editor(self) -> None:
        if not self.face:
            return
        try:
            # Import source assets at their original Huawei dimensions; target resolution
            # is applied only by the BIN converter to avoid destructively rescaling sources.
            self.imported_project = build_editable_project(self.face, self.face.width, self.face.height)
            if self.source_info:
                self.imported_project.metadata.update({
                    "catalog_record_id": self.source_info.get("id", ""),
                    "catalog_source": self.source_info.get("source", ""),
                    "catalog_language": self.source_info.get("language", ""),
                    "source_post_url": self.source_info.get("post_url", ""),
                    "source_download_url": self.source_info.get("download_url", ""),
                    "catalog_author": self.source_info.get("author", ""),
                })
        except Exception as exc:
            QMessageBox.critical(self, "Не удалось импортировать ресурсы", str(exc))
            return
        self.accept()

    def export_bin(self) -> None:
        if not self.face:
            return
        target = self.version.currentData()
        try:
            if self.mode.currentData() == "snapshot":
                result = port_huawei_snapshot(self.face, self.width.value(), self.height.value(), target)
            else:
                result = port_huawei_semantic(
                    self.face, self.width.value(), self.height.value(), target,
                    allow_partial=self.partial.isChecked(),
                )
        except PortingError as exc:
            report = exc.report.as_text() if exc.report else str(exc)
            self.report.setPlainText(report)
            QMessageBox.warning(self, "Портирование остановлено", f"{exc}\n\nПодробный отчёт показан в окне.")
            return
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка портирования", str(exc))
            return

        qimage = pil_to_qimage(result.preview)
        preview_pixmap = QPixmap.fromImage(qimage).scaled(
            250, 250, Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.preview.setPixmap(preview_pixmap)
        self.preview.setText("")
        self.preview_caption.setText("Исходное превью Huawei · не рендер целевого BIN")
        self.report.setPlainText(result.report.as_text())

        suggested = Path(self.file_path or "watchface.hwt").with_suffix(".bin").name
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить целевой BIN", suggested, "Целевой циферблат (*.bin)")
        if not path:
            self.report.setPlainText(result.report.as_text() + "\n\nСохранение отменено; файл не записан.")
            return
        if not path.lower().endswith(".bin"):
            path += ".bin"
        destination = Path(path)
        temp = destination.with_suffix(destination.suffix + ".tmp")
        try:
            temp.write_bytes(result.bin_data)
            # Re-open and re-validate the exact bytes that are about to be committed.
            from glorydial_next.porting.ute_bin import verify_ute_bin
            verify_ute_bin(temp.read_bytes())
            temp.replace(destination)
        except Exception as exc:
            try:
                temp.unlink(missing_ok=True)
            except Exception:
                pass
            QMessageBox.critical(self, "BIN не сохранён", str(exc))
            return
        report_path = destination.with_suffix(destination.suffix + ".report.txt")
        provenance = ""
        if self.source_info:
            provenance = (
                f"\nИсточник: {self.source_info.get('post_url', '')}"
                f"\nАвтор каталога: {self.source_info.get('author', '')}"
                f"\nЯзык каталога: {self.source_info.get('language', '')}"
            )
        report_text = result.report.as_text() + provenance
        try:
            report_path.write_text(report_text, encoding="utf-8")
        except Exception as exc:
            QMessageBox.warning(self, "BIN сохранён, но отчёт не записан", f"Целевой BIN сохранён:\n{destination}\n\nНе удалось записать отчёт: {exc}")
            return
        report_text += f"\n\nФайл: {destination}\nОтчёт: {report_path}"
        self.report.setPlainText(report_text)
        QMessageBox.information(self, "Портирование завершено", report_text)

