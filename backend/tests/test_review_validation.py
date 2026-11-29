"""Review validation must not lose a final measure whose notes were missed."""
import unittest
from koto.schemas import Score, Note
from main import review_errors

class ReviewValidationTests(unittest.TestCase):
    def score(self,count):
        return Score(title="Test",composer="",tempo=80,beats=4,beat_type=4,
                     notes=[Note(60,0,0,4,False)],measure_count=count)

    def test_declared_missing_final_measure_blocks_conversion(self):
        self.assertTrue(any("4拍分" in e for e in review_errors(self.score(2))))

    def test_existing_automatic_or_complete_count_remains_valid(self):
        self.assertEqual(review_errors(self.score(0)),[])
        self.assertEqual(review_errors(self.score(1)),[])

    def test_invalid_declared_count_is_rejected(self):
        self.assertTrue(review_errors(self.score(-1)))
