"""Curated Russian-language Huawei watch-face catalog and safe HWT downloader."""
from __future__ import annotations

import json
import os
import tempfile
import zipfile
from pathlib import Path
from typing import Any
from urllib.request import Request, HTTPRedirectHandler, build_opener

PACKAGE_DIR = Path(__file__).resolve().parent
CATALOG_PATH = PACKAGE_DIR / "huawei_ru_catalog.json"
ALLOWED_DOWNLOAD_HOSTS = {"4pda.to", "raw.githubusercontent.com"}

def _is_allowed_host(host: str | None) -> bool:
    return bool(host) and (host == "raw.githubusercontent.com" or host == "4pda.to" or host.endswith(".4pda.to"))

MAX_HWT_BYTES = 64 * 1024 * 1024
MAX_HWT_UNPACKED_BYTES = 128 * 1024 * 1024
MAX_HWT_ENTRIES = 4096


class _CatalogRedirectHandler(HTTPRedirectHandler):
    """Allow HTTPS redirects only to the same small set of trusted hosts."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        from urllib.parse import urlparse

        target = urlparse(newurl)
        if target.scheme != "https" or not _is_allowed_host(target.hostname):
            raise ValueError("Источник перенаправил загрузку на неразрешённый адрес.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def load_catalog(path: Path | None = None) -> dict[str, Any]:
    """Load and validate the bundled metadata. Only Russian entries are accepted."""
    source = path or CATALOG_PATH
    data = json.loads(source.read_text(encoding="utf-8"))
    if data.get("schema_version") != 1 or not isinstance(data.get("items"), list):
        raise ValueError("Неизвестная версия каталога Huawei.")
    seen: set[str] = set()
    for item in data["items"]:
        if item.get("language") != "Русский":
            raise ValueError(f"В каталоге обнаружен не русифицированный циферблат: {item.get('name')}")
        if not str(item.get("filename", "")).lower().endswith(".hwt"):
            raise ValueError(f"Неверное расширение файла в каталоге: {item.get('filename')}")
        from urllib.parse import urlparse
        url = str(item.get("download_url", ""))
        parsed = urlparse(url)
        if parsed.scheme != "https" or not _is_allowed_host(parsed.hostname):
            raise ValueError(f"Небезопасная ссылка загрузки: {url}")
        if url in seen:
            raise ValueError(f"Повторяющаяся ссылка в каталоге: {url}")
        seen.add(url)
    data["count"] = len(data["items"])
    return data


def available_models(items: list[dict[str, Any]]) -> list[str]:
    models = {model for item in items for model in item.get("models", [])}
    return sorted(models, key=str.casefold)


def download_hwt(entry: dict[str, Any], destination: str | Path, *, timeout: int = 35) -> Path:
    """Download one catalog HWT, verify it is an intact ZIP archive, then atomically save it.

    4PDA can require a valid browser session or temporarily deny direct requests. In that
    case the caller should offer the source-post link instead of treating the file as saved.
    """
    from urllib.parse import urlparse

    url = str(entry.get("download_url", ""))
    parsed = urlparse(url)
    if parsed.scheme != "https" or not _is_allowed_host(parsed.hostname):
        raise ValueError("Источник загрузки не входит в список разрешённых.")

    target = Path(destination).expanduser().resolve()
    if target.suffix.lower() != ".hwt":
        raise ValueError("Файл должен иметь расширение .hwt")
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=target.name + ".", suffix=".part", dir=target.parent)
    os.close(fd)
    temp_path = Path(temp_name)
    request = Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) GloryDialStudio/0.3.2",
        "Accept": "application/octet-stream,*/*;q=0.8",
        "Referer": str(entry.get("post_url") or "https://4pda.to/"),
    })
    total = 0
    try:
        opener = build_opener(_CatalogRedirectHandler())
        with opener.open(request, timeout=timeout) as response, temp_path.open("wb") as output:
            status = getattr(response, "status", 200)
            if status != 200:
                raise OSError(f"Источник вернул HTTP {status}.")
            final_url = response.geturl() if hasattr(response, "geturl") else url
            final = urlparse(final_url)
            if final.scheme != "https" or not _is_allowed_host(final.hostname):
                raise ValueError("Файл пришёл с неразрешённого адреса после перенаправления.")
            while True:
                chunk = response.read(64 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_HWT_BYTES:
                    raise ValueError("Размер файла превышает допустимый предел 64 МБ.")
                output.write(chunk)
        if total < 128 or not zipfile.is_zipfile(temp_path):
            raise ValueError("Скачанный файл не похож на HWT-архив. Возможно, сайт вернул страницу ошибки или запросил авторизацию.")
        with zipfile.ZipFile(temp_path) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_HWT_ENTRIES:
                raise ValueError("В HWT слишком много файлов внутри архива.")
            unpacked = sum(info.file_size for info in infos)
            if unpacked > MAX_HWT_UNPACKED_BYTES:
                raise ValueError("Распакованный объём HWT превышает 128 МБ.")
            names = set()
            for info in infos:
                normalized = info.filename.replace("\\", "/").strip("/").lower()
                if normalized.startswith("/") or ".." in Path(normalized).parts:
                    raise ValueError("В HWT обнаружен небезопасный путь внутри архива.")
                names.add(normalized)
            bad_member = archive.testzip()
            if bad_member:
                raise ValueError(f"Архив повреждён: ошибка проверки {bad_member}.")
            if not names:
                raise ValueError("HWT-архив пуст.")
            if "description.xml" not in names or "com.huawei.watchface" not in names:
                raise ValueError("ZIP не содержит обязательные файлы Huawei HWT: description.xml и com.huawei.watchface.")
        os.replace(temp_path, target)
        return target
    finally:
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            pass
