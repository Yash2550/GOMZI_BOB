"""Local OCR comparison safety and fallback checks."""
import subprocess
import unittest
from unittest.mock import patch

import numpy as np

from reconstruction_engine import label_review


class ReviewTest(unittest.TestCase):
    def setUp(self):
        self.image = np.zeros((45, 70, 3), dtype=np.uint8)
        self.block = dict(text='1.5', left=2, top=4, width=42, height=15, conf=.98)

    @patch.object(label_review.shutil, 'which', return_value='tesseract')
    @patch.object(label_review.subprocess, 'run')
    def test_disagreement_never_changes_primary(self, run, which):
        run.return_value.stdout = b'15\n'
        self.assertEqual(label_review.annotate(self.image, [self.block]), 1)
        self.assertEqual(self.block['text'], '1.5')
        self.assertEqual(self.block['second_reading'], '15')
        self.assertIn('Readers disagree on a number', self.block['review_reasons'])
        self.assertTrue(self.block['needs_review'])

    @patch.object(label_review.shutil, 'which', return_value='tesseract')
    @patch.object(label_review.subprocess, 'run', side_effect=subprocess.TimeoutExpired('tesseract', 1))
    def test_timeout_and_skipped_regions(self, run, which):
        rotated = dict(self.block, angle=45)
        self.assertEqual(label_review.annotate(self.image, [rotated, self.block]), 0)
        run.assert_called_once()
        for row in (rotated, self.block):
            self.assertEqual(row['text'], '1.5')
            self.assertTrue(row['needs_review'])
            self.assertNotIn('second_reading', row)

    def test_spacing_and_warnings(self):
        self.assertIn('Check spacing', label_review.reasons(dict(text='ColdWater')))
        self.assertIn('Verify against approved copy', label_review.reasons(dict(text='ALLERGEN')))
        self.assertEqual(label_review.reasons(dict(text='Chocolate', conf=.95)), [])

    def test_numeric_spacing_never_masks_a_value_disagreement(self):
        flags = label_review.reasons(dict(text="1 5 g", conf=.98), "15 g")
        self.assertIn("Readers disagree on a number", flags)
        self.assertNotIn("Spacing differs", flags)
        self.assertIn("Spacing differs", label_review.reasons(dict(text="15g", conf=.98), "15 g"))
