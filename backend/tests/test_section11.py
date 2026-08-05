"""Tests de la sección 11 de SPEC: material propio (RAG) y nivel CEFR."""
import io
import os
import tempfile
import unittest
from pathlib import Path

# Aislar config antes de importar la app.
_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_tmp) / 'test.db'}"
os.environ["CHROMA_DIR"] = str(Path(_tmp) / "chroma")

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.ingestion.extract import extract_text, _chunk_text  # noqa: E402
from app.models import Material, Scenario, User  # noqa: E402
from app.rag import chroma  # noqa: E402
from app.services import level_estimator  # noqa: E402


def make_pptx_bytes() -> bytes:
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Work Vocabulary"
    slide.placeholders[1].text = "resume cover letter interview salary negotiate"
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


class TestExtraction(unittest.TestCase):
    def test_pptx_extraction(self):
        text, chunks = extract_text("vocab.pptx", make_pptx_bytes())
        self.assertIn("resume", text)
        self.assertIn("negotiate", text)
        self.assertTrue(chunks)

    def test_unsupported_format(self):
        with self.assertRaises(ValueError):
            extract_text("photo.jpg", b"data")

    def test_chunking_splits_large_text(self):
        text = " ".join(["word{}".format(i) for i in range(100)])
        chunks = _chunk_text(text, size=200)
        self.assertTrue(all(len(c) <= 200 for c in chunks))
        self.assertGreater(len(chunks), 1)


class TestMaterialRAG(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Base.metadata.create_all(bind=engine)

    def setUp(self):
        self.db = SessionLocal()
        self.db.query(Material).delete()
        self.db.query(Scenario).delete()
        self.db.query(User).delete()
        self.db.commit()
        self.user = User(email="mat@test.com", password_hash="x")
        self.db.add(self.user)
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def test_upsert_and_query_material(self):
        text, chunks = extract_text("vocab.pptx", make_pptx_bytes())
        material = Material(user_id=self.user.id, filename="vocab.pptx",
                            file_type="pptx", content_hash="abc123")
        self.db.add(material)
        self.db.commit()

        chroma.upsert_material_chunks(material.id, self.user.id, chunks)
        hits = chroma.query_materials(self.user.id, "I need to talk about salary in the interview")
        self.assertTrue(hits, "debería recuperar chunks del material")

    def test_material_isolated_per_user(self):
        other = User(email="other2@test.com", password_hash="x")
        self.db.add(other)
        self.db.commit()

        _, chunks = extract_text("vocab.pptx", make_pptx_bytes())
        chroma.upsert_material_chunks("m-1", self.user.id, chunks)
        self.assertEqual(chroma.query_materials(other.id, "salary interview resume"), [])

    def test_delete_material_removes_vectors(self):
        _, chunks = extract_text("vocab.pptx", make_pptx_bytes())
        chroma.upsert_material_chunks("m-2", self.user.id, chunks)
        self.assertTrue(chroma.query_materials(self.user.id, "salary resume"))
        chroma.delete_material("m-2")
        self.assertEqual(chroma.query_materials(self.user.id, "salary resume"), [])


class TestLevelEstimator(unittest.TestCase):
    def test_valid_levels_match_enum(self):
        from app.models import CEFRLevel

        for value in ["A1", "A2", "B1", "B2", "C1", "C2"]:
            self.assertEqual(CEFRLevel(value).value, value)


if __name__ == "__main__":
    unittest.main()
