import sys
import unittest
from pathlib import Path

from pydantic import ValidationError

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1] / "scripts")
)

from screen_evidence_gaps import ReviewNotes


class TestReviewScreeningMethod(unittest.TestCase):

    def notes(self, method):
        return {
            "evidence_sha256": "a" * 64,
            "reviewer": "test reviewer",
            "method": method,
            "decisions": [],
        }

    def test_model_screening_is_identified_as_model(self):
        notes = ReviewNotes.model_validate(self.notes("model"))

        self.assertEqual(notes.method, "model")
        self.assertEqual(
            notes.model_dump()["method"],
            "model",
        )

    def test_existing_methods_remain_available(self):
        for method in ("human", "assisted"):
            with self.subTest(method=method):
                notes = ReviewNotes.model_validate(
                    self.notes(method)
                )
                self.assertEqual(notes.method, method)

    def test_unknown_method_is_rejected(self):
        with self.assertRaises(ValidationError):
            ReviewNotes.model_validate(
                self.notes("automatic")
            )


if __name__ == "__main__":
    unittest.main()