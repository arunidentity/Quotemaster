"""V2.5.0 Phase 3: quotation output rules (synthetic data). Visual comparison against the approved reference is a separate manual step."""
import re
import sys
import tempfile
import unittest
import zipfile
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from qm import newjob  # noqa: E402
from qm.docengine import build  # noqa: E402
import phase3_samples as S  # noqa: E402

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def doc_xml(job):
    out = Path(tempfile.mkdtemp()) / "q.docx"
    build(job, out, label=None)
    return zipfile.ZipFile(out).read("word/document.xml").decode("utf-8")


def text(xml):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", xml))


class Format(unittest.TestCase):
    def test_item_table_has_the_seven_approved_columns_and_no_origin_column(self):
        xml = doc_xml(S.base())
        rows = re.findall(r"<w:tr>.*?</w:tr>", xml, re.S)
        header = [r for r in rows if "DESCRIPTION / TECHNICAL DETAILS" in text(r)][0]
        cells = [text(c).strip() for c in re.findall(r"<w:tc>.*?</w:tc>", header, re.S)]
        self.assertEqual(cells, ["RFQ NO.", "UOM", "QTY", "DESCRIPTION / TECHNICAL DETAILS", "CATALOGUE REFERENCE", "UNIT PRICE (AED)", "AMOUNT (AED)"])
        self.assertFalse([c for c in cells if "ORIGIN" in c.upper()])

    def test_defaults_are_thirty_day_payment_and_configurable_validity_and_delivery(self):
        j = newjob.blank_quote()
        self.assertEqual(j["meta"]["payment"], "30 DAYS")
        job = S.base()
        job["meta"].update({"validity": "45 DAYS", "delivery": "6 WEEKS FROM CONFIRMED ORDER", "payment": "30 DAYS"})
        t = text(doc_xml(job))
        for v in ("45 DAYS", "6 WEEKS FROM CONFIRMED ORDER", "30 DAYS"):
            self.assertIn(v, t)

    def test_totals_reconcile_and_alternatives_are_excluded_from_them(self):
        job = S.samples()["S2_many_lines_long_text_alternative"]
        t = text(doc_xml(job))
        nums = lambda label: Decimal(re.search(label + r"[^0-9]*([\d,]+\.\d\d)", t).group(1).replace(",", ""))
        sub, vat, tot = nums(r"Subtotal \(AED\)"), nums(r"VAT \(5%\)"), nums(r"Total including VAT \(AED\)")
        main = sum(Decimal(i["price"]) * Decimal(i["qty"]) for i in job["items"] if i.get("offer_role") != "alternative")
        self.assertEqual(sub, main)
        self.assertEqual(vat, (main * Decimal("0.05")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
        self.assertEqual(tot, sub + vat)
        self.assertIn("ALT", t)
        self.assertIn("alternative offer is priced separately", t)

    def test_long_technical_description_is_complete_and_its_row_may_split_across_pages(self):
        job = S.samples()["S2_many_lines_long_text_alternative"]
        xml = doc_xml(job)
        t = text(xml)
        for k in range(14):
            self.assertIn("sentence %d:" % k, t)
        long_row = [r for r in re.findall(r"<w:tr>.*?</w:tr>", xml, re.S) if "Long technical item 3" in r][0]
        self.assertNotIn("<w:cantSplit/>", long_row)                 # a row taller than a page must be allowed to continue on the next page
        short_row = [r for r in re.findall(r"<w:tr>.*?</w:tr>", xml, re.S) if "Item 5 reagent" in r][0]
        self.assertIn("<w:cantSplit/>", short_row)                   # ordinary rows stay together

    def test_table_header_repeats_and_continuation_header_and_footer_exist(self):
        job = S.samples()["S2_many_lines_long_text_alternative"]
        out = Path(tempfile.mkdtemp()) / "q.docx"
        build(job, out, label=None)
        z = zipfile.ZipFile(out)
        self.assertIn("<w:tblHeader/>", z.read("word/document.xml").decode())
        names = " ".join(z.namelist())
        self.assertRegex(names, r"word/header\d\.xml")
        self.assertIn("PAGE", " ".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist() if "footer" in n))

    def test_draft_is_labelled_and_release_state_is_not(self):
        from qm import workflow as wf
        job = S.base()
        self.assertIn("DRAFT", text(doc_xml_label(job, None)))                       # not approved -> labelled
        wf.approve(job, "Test Manager", "commercial_approver", ack_all=True)
        wf.finalize(job, "Test Manager")
        self.assertNotIn("DRAFT", text(doc_xml_label(job, None)))                    # approved + unchanged -> customer-ready
        job["meta"]["footer"] = "EDITED AFTER APPROVAL"
        self.assertIn("DRAFT", text(doc_xml_label(job, None)))                       # edit after approval -> labelled again

    def test_customer_and_attention_are_shown(self):
        t = text(doc_xml(S.base()))
        self.assertIn("SYNTHETIC UNIVERSITY LAB", t)
        self.assertIn("Attn: Dr. Example Person", t)


def doc_xml_label(job, label):
    out = Path(tempfile.mkdtemp()) / "q.docx"
    build(job, out, label=label)
    return zipfile.ZipFile(out).read("word/document.xml").decode("utf-8")


if __name__ == "__main__":
    unittest.main()
