"""Project data model. This module deliberately has no Qt dependency."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
import base64
import uuid


VALID_SHAPES = {"round", "square", "rectangular"}
VALID_KINDS = {"text", "image", "shape"}


def new_id() -> str:
    return uuid.uuid4().hex[:12]


@dataclass
class Element:
    name: str
    kind: str = "text"
    x: float = 80
    y: float = 80
    width: int = 180
    height: int = 64
    visible: bool = True
    locked: bool = False
    z: int = 0
    rotation: float = 0.0
    element_id: str = field(default_factory=new_id)
    text: str = ""
    font_family: str = "Segoe UI"
    font_size: int = 42
    color: str = "#F4F6FA"
    image_data: str = ""  # base64-encoded image bytes; keeps projects self-contained
    shape_type: str = "ellipse"
    fill: str = "#2D83C7"
    stroke: str = "#EAF3FF"
    source_metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.kind not in VALID_KINDS:
            raise ValueError(f"Unsupported element kind: {self.kind}")
        try:
            self.width = int(round(self.width))
            self.height = int(round(self.height))
            self.font_size = int(round(self.font_size))
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("Размеры элемента и размер шрифта должны быть числами.") from exc
        if self.width < 1 or self.height < 1:
            raise ValueError("Element width and height must be positive")
        if self.font_size < 1:
            raise ValueError("Font size must be positive")

    @classmethod
    def image_from_bytes(cls, name: str, data: bytes, x: float, y: float,
                         width: int, height: int) -> "Element":
        return cls(name=name, kind="image", x=x, y=y, width=width, height=height,
                   image_data=base64.b64encode(data).decode("ascii"))

    def image_bytes(self) -> bytes:
        if not self.image_data:
            return b""
        return base64.b64decode(self.image_data)

    def to_dict(self) -> dict[str, Any]:
        return {
            "element_id": self.element_id, "name": self.name, "kind": self.kind,
            "x": self.x, "y": self.y, "width": self.width, "height": self.height,
            "visible": self.visible, "locked": self.locked, "z": self.z, "rotation": self.rotation,
            "text": self.text, "font_family": self.font_family,
            "font_size": self.font_size, "color": self.color,
            "image_data": self.image_data, "shape_type": self.shape_type,
            "fill": self.fill, "stroke": self.stroke,
            "source_metadata": self.source_metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Element":
        allowed = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**allowed)


@dataclass
class Project:
    name: str = "Новый циферблат"
    width: int = 466
    height: int = 466
    shape: str = "round"
    target_device: str = "Собственные размеры"
    elements: list[Element] = field(default_factory=list)
    schema_version: int = 1
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.shape not in VALID_SHAPES:
            raise ValueError(f"Unsupported screen shape: {self.shape}")
        if self.width < 16 or self.height < 16 or self.width > 4096 or self.height > 4096:
            raise ValueError("Screen dimensions must be between 16 and 4096 pixels")

    def add_element(self, element: Element) -> None:
        element.z = max((item.z for item in self.elements), default=-1) + 1
        self.elements.append(element)

    def get_element(self, element_id: str | None) -> Element | None:
        return next((e for e in self.elements if e.element_id == element_id), None)

    def remove_element(self, element_id: str) -> None:
        self.elements = [e for e in self.elements if e.element_id != element_id]
        for index, element in enumerate(sorted(self.elements, key=lambda e: e.z)):
            element.z = index

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "name": self.name,
            "width": self.width,
            "height": self.height,
            "shape": self.shape,
            "target_device": self.target_device,
            "elements": [e.to_dict() for e in sorted(self.elements, key=lambda x: x.z)],
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Project":
        version = int(data.get("schema_version", 1))
        if version != 1:
            raise ValueError(f"Unsupported project schema version: {version}")
        return cls(
            name=str(data.get("name", "Новый циферблат")),
            width=int(data.get("width", 466)), height=int(data.get("height", 466)),
            shape=str(data.get("shape", "round")),
            target_device=str(data.get("target_device", "Собственные размеры")),
            elements=[Element.from_dict(item) for item in data.get("elements", [])],
            schema_version=version, metadata=dict(data.get("metadata", {})),
        )
