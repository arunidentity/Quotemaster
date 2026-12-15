import tempfile
import unittest
from pathlib import Path

from pypdf import PdfReader
from qm import pdfdoc
from tools.phase3_samples import samples


class Pagination(unittest.TestCase):
    def test_oversized_specs_preserve_all_items_and_draft_labels(self):
        job = samples()["S2_many_lines_long_text_alternative"]
        with tempfile.TemporaryDirectory() as folder:
            path = pdfdoc.build(job, Path(folder) / "long.pdf", label="DRAFT")
            pages = [page.extract_text() for page in PdfReader(str(path)).pages]
        self.assertGreater(len(pages), 1)
        for page in pages:
            self.assertIn("DRAFT", page)
        text = " ".join(" ".join(pages).split())
        for word in ("Technical", "specification", "sentence", "certificate", "conformity"):
            self.assertEqual(text.count(word), 28, word)
        self.assertEqual(text.count("SYN-"), 19)
        self.assertIn("4,099.73", text)
