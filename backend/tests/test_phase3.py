"""Tests de la Fase 3: detección de errores + RAG con ChromaDB.

Usa una BD SQLite y un directorio Chroma temporales para no tocar datos reales.
"""
import os
import tempfile
import unittest
from pathlib import Path

# Aislar config antes de importar el resto de la app.
_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_tmp) / 'test.db'}"
os.environ["CHROMA_DIR"] = str(Path(_tmp) / "chroma")

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.models import ErrorEntry, Scenario, User  # noqa: E402
from app.services import error_detector  # noqa: E402
from app.rag import chroma  # noqa: E402


class BaseCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Base.metadata.create_all(bind=engine)

    def setUp(self):
        self.db = SessionLocal()
        # Limpiar tablas para aislamiento entre tests
        self.db.query(ErrorEntry).delete()
        self.db.query(Scenario).delete()
        self.db.query(User).delete()
        self.db.commit()
        self.user = User(email=f"{self._testMethodName}@test.com", password_hash="x")
        self.db.add(self.user)
        self.db.flush()
        self.scenario = Scenario(
            id="sc-test", title="Test", system_prompt="prompt", cefr_target="B1"
        )
        self.db.add(self.scenario)
        self.db.commit()

    def tearDown(self):
        self.db.rollback()
        self.db.close()


class TestErrorPersistence(BaseCase):
    def test_new_errors_created(self):
        errors = [
            {
                "category": "grammar",
                "description": "confunde since/for",
                "example_quote": "I live here since 2020",
                "correction": "I have lived here since 2020",
            }
        ]
        n = error_detector.persist_errors(self.db, self.user.id, "session-1", errors)
        self.assertEqual(n, 1)
        rows = self.db.query(ErrorEntry).filter_by(user_id=self.user.id).all()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].frequency_count, 1)
        self.assertEqual(rows[0].category.value, "grammar")

    def test_same_pattern_increments_frequency(self):
        errors = [
            {
                "category": "grammar",
                "description": "confunde since/for",
                "example_quote": "I live here since 2020",
                "correction": "I have lived here since 2020",
            }
        ]
        error_detector.persist_errors(self.db, self.user.id, "s1", errors)
        error_detector.persist_errors(self.db, self.user.id, "s2", errors)

        rows = self.db.query(ErrorEntry).filter_by(user_id=self.user.id).all()
        self.assertEqual(len(rows), 1)  # no duplica
        self.assertEqual(rows[0].frequency_count, 2)

    def test_distinct_patterns_create_separate_entries(self):
        errors = [
            {"category": "grammar", "description": "confunde since/for",
             "example_quote": "x", "correction": "y"},
            {"category": "vocabulary", "description": "usa 'big' en vez de 'large'",
             "example_quote": "x", "correction": "y"},
        ]
        error_detector.persist_errors(self.db, self.user.id, "s1", errors)
        rows = self.db.query(ErrorEntry).filter_by(user_id=self.user.id).all()
        self.assertEqual(len(rows), 2)


class TestChromaRAG(BaseCase):
    def test_upsert_and_query_by_similarity(self):
        errors = [
            {
                "category": "grammar",
                "description": "confunde since/for",
                "example_quote": "I live here since 2020",
                "correction": "I have lived here since 2020",
            },
            {
                "category": "vocabulary",
                "description": "usa 'big' en vez de 'large'",
                "example_quote": "This is a big house",
                "correction": "This is a large house",
            },
        ]
        error_detector.persist_errors(self.db, self.user.id, "s1", errors)

        hits = chroma.query_errors(self.user.id, "I have been living since last year")
        self.assertTrue(hits, "debería recuperar errores similares")
        self.assertEqual(hits[0]["category"], "grammar")

    def test_query_isolated_per_user(self):
        other = User(email="other@test.com", password_hash="x")
        self.db.add(other)
        self.db.commit()
        errors = [
            {"category": "grammar", "description": "confunde since/for",
             "example_quote": "I live here since 2020",
             "correction": "I have lived here since 2020"},
        ]
        error_detector.persist_errors(self.db, self.user.id, "s1", errors)

        hits_other = chroma.query_errors(other.id, "I live here since")
        self.assertEqual(hits_other, [])  # usuario distinto no ve errores ajenos


if __name__ == "__main__":
    unittest.main()
