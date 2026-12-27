import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from glorydial_next.library.huawei_catalog import (
    load_catalog, available_models, download_hwt, ALLOWED_DOWNLOAD_HOSTS,
)


class HuaweiCatalogTests(unittest.TestCase):
    def test_catalog_contains_only_explicitly_russian_hwt_entries(self):
        catalog = load_catalog()
        self.assertGreaterEqual(catalog['count'], 60)
        self.assertEqual(catalog['count'], len(catalog['items']))
        self.assertTrue(all(item['language'] == 'Русский' for item in catalog['items']))
        self.assertTrue(all(item['filename'].lower().endswith('.hwt') for item in catalog['items']))
        self.assertEqual(len({item['download_url'] for item in catalog['items']}), catalog['count'])

    def test_catalog_covers_gt_and_fit_families(self):
        catalog = load_catalog()
        models = available_models(catalog['items'])
        self.assertTrue(any('GT 4' in model for model in models))
        self.assertTrue(any('Fit 4' in model for model in models))
        self.assertTrue(any('GT 6' in model for model in models))

    def test_download_rejects_non_catalog_hosts(self):
        with tempfile.TemporaryDirectory() as directory:
            entry = {'download_url': 'https://example.com/face.hwt', 'post_url': 'https://4pda.to/thread'}
            with self.assertRaises(ValueError):
                download_hwt(entry, Path(directory) / 'face.hwt')

    def test_download_saves_and_verifies_valid_hwt_zip(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('description.xml', '<HwTheme><title>Test</title></HwTheme>')
            archive.writestr('com.huawei.watchface', b'watchface-data')
        payload = buffer.getvalue()

        class FakeResponse(io.BytesIO):
            status = 200
            def geturl(self): return "https://4pda.to/forum/dl/post/123/face.hwt"
            def __enter__(self): return self
            def __exit__(self, *args): self.close()

        class FakeOpener:
            def open(self, request, timeout): return FakeResponse(payload)

        with tempfile.TemporaryDirectory() as directory:
            entry = {
                'download_url': 'https://4pda.to/forum/dl/post/123/face.hwt',
                'post_url': 'https://4pda.to/forum/index.php?showtopic=1',
            }
            with patch('glorydial_next.library.huawei_catalog.build_opener', return_value=FakeOpener()):
                path = download_hwt(entry, Path(directory) / 'face.hwt')
            self.assertTrue(path.is_file())
            self.assertTrue(zipfile.is_zipfile(path))
            with zipfile.ZipFile(path) as archive:
                self.assertEqual(archive.testzip(), None)
                self.assertIn('com.huawei.watchface', archive.namelist())


    def test_redirect_handler_rejects_non_catalog_hosts(self):
        from email.message import Message
        from urllib.request import Request
        from glorydial_next.library.huawei_catalog import _CatalogRedirectHandler

        handler = _CatalogRedirectHandler()
        request = Request("https://4pda.to/file.hwt")
        with self.assertRaises(ValueError):
            handler.redirect_request(
                request, None, 302, "Found", Message(),
                "https://evil.example/face.hwt",
            )

    def test_download_discards_html_error_pages(self):
        class FakeResponse(io.BytesIO):
            status = 200
            def geturl(self): return "https://4pda.to/forum/dl/post/123/face.hwt"
            def __enter__(self): return self
            def __exit__(self, *args): self.close()

        class FakeOpener:
            def open(self, request, timeout): return FakeResponse(b'<html>Access denied</html>')

        with tempfile.TemporaryDirectory() as directory:
            entry = {
                'download_url': 'https://4pda.to/forum/dl/post/123/face.hwt',
                'post_url': 'https://4pda.to/forum/index.php?showtopic=1',
            }
            with patch('glorydial_next.library.huawei_catalog.build_opener', return_value=FakeOpener()):
                with self.assertRaises(ValueError):
                    download_hwt(entry, Path(directory) / 'face.hwt')
            self.assertFalse((Path(directory) / 'face.hwt').exists())


if __name__ == '__main__':
    unittest.main()
