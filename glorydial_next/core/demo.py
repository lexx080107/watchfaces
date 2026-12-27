"""Original built-in demo project used for the first launch."""
from __future__ import annotations
import math
from .models import Project, Element


def create_demo_project() -> Project:
    project = Project(name="Демонстрационный циферблат", width=466, height=466, shape="round")
    cx = cy = 233
    radius = 174
    for hour in range(1, 13):
        angle = math.radians(hour * 30 - 90)
        x = cx + math.cos(angle) * radius - 20
        y = cy + math.sin(angle) * radius - 22
        project.add_element(Element(name=f"Часовая метка {hour}", kind="text", text=str(hour),
                                    x=x, y=y, width=40, height=44, font_size=23,
                                    color="#E9F1F8"))
    project.add_element(Element(name="Часовая стрелка", kind="shape", shape_type="hand",
                                x=cx-5, y=cy-78, width=10, height=80,
                                rotation=38, fill="#E7EDF4", stroke="#E7EDF4"))
    project.add_element(Element(name="Минутная стрелка", kind="shape", shape_type="hand",
                                x=cx-3, y=cy-125, width=6, height=127,
                                rotation=130, fill="#61C4E8", stroke="#61C4E8"))
    project.add_element(Element(name="Секундная стрелка", kind="shape", shape_type="hand",
                                x=cx-2, y=cy-145, width=4, height=147,
                                rotation=205, fill="#E87D70", stroke="#E87D70"))
    project.add_element(Element(name="Центральная ось", kind="shape", shape_type="ellipse",
                                x=cx-7, y=cy-7, width=14, height=14,
                                fill="#F2C878", stroke="#FFF0C8"))
    return project
