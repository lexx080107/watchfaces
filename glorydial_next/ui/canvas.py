"""Interactive watch-face canvas with round/square/rectangular masks."""
from __future__ import annotations

from PyQt6.QtCore import Qt, QRectF, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import (
    QFrame, QGraphicsEllipseItem, QGraphicsItem, QGraphicsPathItem, QGraphicsPixmapItem,
    QGraphicsRectItem, QGraphicsScene, QGraphicsView,
)

from glorydial_next.core.models import Element, Project


class EditablePixmapItem(QGraphicsPixmapItem):
    def __init__(self, element: Element, pixmap: QPixmap):
        super().__init__(pixmap)
        self.element_id = element.element_id
        self._locked = element.locked
        self.setPos(element.x, element.y)
        if element.kind == "shape" and element.shape_type == "hand":
            self.setTransformOriginPoint(pixmap.width() / 2, pixmap.height())
        else:
            self.setTransformOriginPoint(pixmap.width() / 2, pixmap.height() / 2)
        self.setRotation(element.rotation)
        self.setZValue(element.z + 1)
        self.setOpacity(1.0)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, not element.locked)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges, True)
        self.setAcceptedMouseButtons(Qt.MouseButton.LeftButton)

    def paint(self, painter, option, widget=None):
        super().paint(painter, option, widget)
        if self.isSelected():
            painter.save()
            pen = QPen(QColor("#65C8FF"), 2, Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(self.boundingRect())
            painter.restore()


class WatchCanvasView(QGraphicsView):
    selection_changed = pyqtSignal(str)
    element_moved = pyqtSignal(str, float, float)

    def __init__(self, parent=None):
        self.scene_ref = QGraphicsScene()
        super().__init__(self.scene_ref, parent)
        self.project: Project | None = None
        self.items_by_id: dict[str, EditablePixmapItem] = {}
        self.setObjectName("watchCanvas")
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform | QPainter.RenderHint.TextAntialiasing)
        self.setBackgroundBrush(QBrush(QColor("#141A22")))
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.scene_ref.selectionChanged.connect(self._selection_changed)

    def _render_element(self, element: Element) -> QPixmap:
        # QPixmap dimensions must be integers; model validation normally
        # guarantees this, but keep the rendering boundary defensive too.
        width = max(1, int(round(element.width)))
        height = max(1, int(round(element.height)))
        pixmap = QPixmap(width, height)
        pixmap.fill(Qt.GlobalColor.transparent)
        if element.kind == "image":
            loaded = QPixmap()
            if element.image_data:
                loaded.loadFromData(element.image_bytes())
            if not loaded.isNull():
                scaled = loaded.scaled(width, height, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                painter = QPainter(pixmap)
                painter.drawPixmap((width-scaled.width())//2, (height-scaled.height())//2, scaled)
                painter.end()
            else:
                painter = QPainter(pixmap)
                painter.setPen(QColor("#FF7777"))
                painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "Изображение\nне читается")
                painter.end()
        elif element.kind == "text":
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            font = QFont(element.font_family, max(1, element.font_size))
            font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
            painter.setFont(font)
            painter.setPen(QColor(element.color))
            painter.drawText(QRectF(2, 0, width-4, height), Qt.AlignmentFlag.AlignCenter, element.text)
            painter.end()
        elif element.kind == "shape":
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setBrush(QBrush(QColor(element.fill)))
            painter.setPen(QPen(QColor(element.stroke), 2))
            if element.shape_type == "rectangle":
                painter.drawRoundedRect(QRectF(2, 2, width-4, height-4), 8, 8)
            elif element.shape_type == "hand":
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRoundedRect(QRectF(2, 2, width-4, height-2), max(2, width//2), max(2, width//2))
            else:
                painter.drawEllipse(QRectF(2, 2, width-4, height-4))
            painter.end()
        return pixmap

    def load_project(self, project: Project, selected_id: str | None = None) -> None:
        self.project = project
        self.items_by_id.clear()
        self.scene_ref.blockSignals(True)
        self.scene_ref.clear()
        self.scene_ref.setSceneRect(0, 0, project.width, project.height)

        artboard = QRectF(0, 0, project.width, project.height)
        if project.shape == "round":
            backdrop = QGraphicsEllipseItem(artboard)
        else:
            backdrop = QGraphicsRectItem(artboard)
        backdrop.setBrush(QBrush(QColor("#202A36")))
        backdrop.setPen(QPen(QColor("#6B8095"), 1.5))
        backdrop.setZValue(-1000)
        backdrop.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.scene_ref.addItem(backdrop)

        for element in sorted(project.elements, key=lambda e: e.z):
            if not element.visible:
                continue
            item = EditablePixmapItem(element, self._render_element(element))
            item.setAcceptedMouseButtons(Qt.MouseButton.LeftButton)
            self.scene_ref.addItem(item)
            self.items_by_id[element.element_id] = item
            if selected_id == element.element_id:
                item.setSelected(True)

        if project.shape == "round":
            # Darken all pixels outside the circular display without changing project data.
            mask_path = QPainterPath()
            mask_path.setFillRule(Qt.FillRule.OddEvenFill)
            mask_path.addRect(artboard)
            mask_path.addEllipse(QRectF(1, 1, project.width-2, project.height-2))
            mask = QGraphicsPathItem(mask_path)
            mask.setBrush(QBrush(QColor(8, 12, 18, 220)))
            mask.setPen(QPen(Qt.PenStyle.NoPen))
            mask.setZValue(100000)
            mask.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            self.scene_ref.addItem(mask)
            outline = QGraphicsEllipseItem(QRectF(1, 1, project.width-2, project.height-2))
            outline.setBrush(QBrush(Qt.BrushStyle.NoBrush))
            outline.setPen(QPen(QColor("#90C9E8"), 1.5))
            outline.setZValue(100001)
            outline.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            self.scene_ref.addItem(outline)
        self.scene_ref.blockSignals(False)
        self.fit_to_view()

    def update_element(self, element: Element) -> None:
        """Update one rendered item in place for responsive property editing."""
        item = self.items_by_id.get(element.element_id)
        if item is None:
            return
        pixmap = self._render_element(element)
        item.setPixmap(pixmap)
        if element.kind == "shape" and element.shape_type == "hand":
            item.setTransformOriginPoint(pixmap.width() / 2, pixmap.height())
        else:
            item.setTransformOriginPoint(pixmap.width() / 2, pixmap.height() / 2)
        item.setPos(element.x, element.y)
        item.setRotation(element.rotation)
        item.setZValue(element.z + 1)
        item.setVisible(element.visible)
        item.update()

    def _selection_changed(self) -> None:
        selected = self.scene_ref.selectedItems()
        self.selection_changed.emit(selected[0].element_id if selected else "")

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        for item in self.scene_ref.selectedItems():
            if isinstance(item, EditablePixmapItem):
                self.element_moved.emit(item.element_id, item.pos().x(), item.pos().y())

    def select_element(self, element_id: str | None) -> None:
        current = self.scene_ref.selectedItems()
        current_id = current[0].element_id if current and isinstance(current[0], EditablePixmapItem) else None
        wanted_id = element_id if element_id in self.items_by_id else None
        if current_id == wanted_id:
            return
        self.scene_ref.blockSignals(True)
        self.scene_ref.clearSelection()
        if wanted_id and wanted_id in self.items_by_id:
            self.items_by_id[wanted_id].setSelected(True)
        self.scene_ref.blockSignals(False)
        self.selection_changed.emit(wanted_id or "")

    def fit_to_view(self) -> None:
        rect = self.scene_ref.sceneRect()
        if not rect.isEmpty():
            self.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_to_view()

    def export_png(self, path: str) -> None:
        if self.project is None:
            raise RuntimeError("Нет открытого проекта")
        image = QImage(self.project.width, self.project.height, QImage.Format.Format_ARGB32)
        image.fill(QColor("#10151C"))
        painter = QPainter(image)
        self.scene_ref.render(painter, QRectF(0, 0, self.project.width, self.project.height), self.scene_ref.sceneRect())
        painter.end()
        if not image.save(path, "PNG"):
            raise OSError(f"Не удалось сохранить PNG: {path}")
