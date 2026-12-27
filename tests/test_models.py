import tempfile
import unittest
from pathlib import Path

from glorydial_next.core.models import Project, Element
from glorydial_next.core.project_io import save_project, load_project


class ProjectModelTests(unittest.TestCase):
    def test_roundtrip_project_and_embedded_image(self):
        project = Project(name="Тест", width=466, height=466, shape="round")
        image = Element.image_from_bytes("asset", b"fake-image-data", 1, 2, 30, 40)
        project.add_element(image)
        project.add_element(Element(name="Время", kind="text", text="12:45"))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.gdpj"
            save_project(project, path)
            restored = load_project(path)
        self.assertEqual(restored.name, project.name)
        self.assertEqual(restored.shape, "round")
        self.assertEqual(len(restored.elements), 2)
        self.assertEqual(restored.elements[0].image_bytes(), b"fake-image-data")

    def test_fractional_element_dimensions_are_normalized_for_qt(self):
        element = Element(
            name="Время", kind="text",
            x=55.92, y=153.78, width=466 * 0.76, height=90.0,
        )
        self.assertEqual(element.width, 354)
        self.assertEqual(element.height, 90)
        self.assertIsInstance(element.width, int)
        self.assertIsInstance(element.height, int)

    def test_invalid_element_dimensions_are_rejected(self):
        with self.assertRaises(ValueError):
            Element(name="Пустой", width=0.2, height=10)

    def test_invalid_shape_rejected(self):
        with self.assertRaises(ValueError):
            Project(shape="oval")

    def test_delete_element(self):
        project = Project()
        element = Element(name="Text", text="A")
        project.add_element(element)
        project.remove_element(element.element_id)
        self.assertEqual(project.elements, [])


if __name__ == "__main__":
    unittest.main()
