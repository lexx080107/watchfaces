"""Portable .gdpj project file I/O."""
from __future__ import annotations
import json
from pathlib import Path
from .models import Project

PROJECT_EXTENSION = ".gdpj"


def save_project(project: Project, path: str | Path) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(project.to_dict(), ensure_ascii=False, indent=2)
    target.write_text(payload, encoding="utf-8")


def load_project(path: str | Path) -> Project:
    source = Path(path)
    data = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Project file must contain a JSON object")
    return Project.from_dict(data)
