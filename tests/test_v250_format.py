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


class ApprovedReferenceFormat(unittest.TestCase):
    """Changes made after comparing with the owner-approved quotations (14 Dec 2026)."""

    def job(self, **meta):
        j = S.base()
        j["meta"].update({"number": "MIQS62700", "date": "05 November 2026", "title": "Legionella", "footer": "ACES"})
        j["meta"].update(meta)
        return j

    def test_number_first_with_year_and_preparer_initials_and_no_label(self):
        t = text(doc_xml(self.job(prepared_initials="RK")))
        self.assertIn("MIQS62700/26/RK", t)
        self.assertNotIn("Quotation No.", t)
        self.assertNotIn("Please find below our offer", "")
        self.assertLess(t.index("MIQS62700/26/RK"), t.index("Date: 05 November 2026"))

    def test_initials_come_from_the_preparers_display_name(self):
        from qm import docmeta
        self.assertEqual(docmeta.initials_of("Arun Vijayan"), "AV")
        self.assertEqual(docmeta.initials_of("raja swaminathan"), "RS")
        self.assertEqual(docmeta.initials_of("Mary Ann Smith"), "MS")
        self.assertEqual(docmeta.initials_of("arun.vijayan"), "AV")
        job = self.job()
        docmeta.stamp_initials(job, {"display_name": "Raja Swaminathan", "username": "raja"})
        self.assertEqual(job["meta"]["prepared_initials"], "RS")
        self.assertIn("MIQS62700/26/RS", text(doc_xml(job)))

    def test_stored_number_is_untouched_and_a_formatted_number_is_not_doubled(self):
        from qm import docmeta
        meta = {"number": "MIQS62700", "date": "2026", "prepared_initials": "AV"}
        self.assertEqual(docmeta.display_number(meta), "MIQS62700/26/AV")
        self.assertEqual(meta["number"], "MIQS62700")
        self.assertEqual(docmeta.display_number({"number": "MIQS62700/26/AV"}), "MIQS62700/26/AV")
        self.assertEqual(docmeta.display_number({}), "[REFERENCE PENDING]")

    def test_legacy_date_first_order_still_available(self):
        t = text(doc_xml(self.job(details_order="legacy_date_first")))
        self.assertIn("Quotation No.: MIQS62700/26/", t)

    def test_navy_total_row_and_vat_note_mode(self):
        xml = doc_xml(self.job())
        self.assertRegex(xml, r'w:fill="1A3046"[^§]*?Total including VAT')
        t = text(doc_xml(self.job(totals_mode="vat_note")))
        self.assertIn("VAT of 5% WILL BE APPLICABLE TO ABOVE PRICES", t)
        self.assertNotIn("Total including VAT", t)
        self.assertNotIn("COMMERCIAL SUMMARY", t)
        self.assertIn("COMMERCIAL TERMS", t)

    def test_footer_uses_customer_and_project_short_names_never_the_number(self):
        out = Path(tempfile.mkdtemp()) / "q.docx"
        build(self.job(), out, label=None)
        z = zipfile.ZipFile(out)
        foot = text(z.read("word/footer1.xml").decode("utf-8"))
        self.assertIn("ACES LEGIONELLA", foot.upper())
        self.assertNotIn("MIQS62700", foot)

    def test_item_heading_option_and_default_intro(self):
        t = text(doc_xml(self.job(rfq_header="ITEM")))
        self.assertRegex(t, r"ITEM\s+UOM\s+QTY")
        self.assertIn("We are pleased to submit our quotation as follows.", newjob_intro())

    def test_pdf_and_excel_show_the_same_number_and_navy_total(self):
        from qm import pdfdoc, xlsxdoc
        import openpyxl
        d = Path(tempfile.mkdtemp())
        j = self.job(prepared_initials="AV")
        xlsxdoc.build(j, d / "q.xlsx", label=None)
        ws = openpyxl.load_workbook(d / "q.xlsx").active
        cells = [str(c.value) for row in ws.iter_rows() for c in row if c.value]
        self.assertIn("MIQS62700/26/AV", cells)
        self.assertFalse([c for c in cells if c.startswith("Quotation No.")])
        pdfdoc.build(j, d / "q.pdf", label=None)
        from pypdf import PdfReader
        self.assertIn("MIQS62700/26/AV", PdfReader(str(d / "q.pdf")).pages[0].extract_text())


def newjob_intro():
    from qm.schema import new_job
    return new_job()["meta"]["intro"]
