"""Writes SYNTHETIC datasets used by the tests. Every code below is invented (prefix SYN-); nothing here is real
stock, cost, customer or price information."""
import csv, json
from pathlib import Path
D = Path(__file__).resolve().parent.parent / "data" / "synthetic"
D.mkdir(parents=True, exist_ok=True)
H = ["SKU", "Make", "Description", "UOM", "Pack Size", "On Hand", "Reserved", "Available", "Warehouse", "Batch", "Expiry", "Landed Cost", "Cost Currency", "Cost Date"]
stock = [
    ["SYN-1001", "SYNTHETIC MAKER A", "SYNTHETIC sterile tip rack 200 uL", "PK", "10", "120", "20", "", "WH1", "B01", "2027-12-31", "40.00", "AED", "2026-11-01"],
    ["SYN-1002", "SYNTHETIC MAKER A", "SYNTHETIC tube 15 mL", "PK", "50", "10", "8", "", "WH1", "B02", "2027-06-30", "12.50", "AED", "2026-11-01"],
    ["SYN-1003", "SYNTHETIC MAKER B", "SYNTHETIC bottle 500 mL", "EA", "1", "200", "", "", "WH1", "", "", "", "", ""],
    ["SYN-1004", "SYNTHETIC MAKER B", "SYNTHETIC filter 0.22 um", "BX", "100", "30", "0", "", "WH2", "B09", "2026-12-31", "90.00", "USD", "2026-10-15"],
    ["SYN 2001", "SYNTHETIC MAKER C", "SYNTHETIC formatted-differently code", "EA", "1", "5", "0", "", "WH1", "", "", "15.00", "AED", "2026-11-01"],
    ["SYN-3001", "SYNTHETIC MAKER D", "SYNTHETIC equivalent target", "PK", "10", "60", "10", "", "WH1", "B77", "2028-01-31", "55.00", "AED", "2026-11-01"],
]
with open(D / "SYNTHETIC_stock_2026-11-19.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(H); w.writerows(stock)
# messy file: duplicates, bad numbers, bad dates, missing key, negative qty, conflicting duplicate
messy = [H,
    ["SYN-5001", "M", "ok row", "EA", "1", "10", "0", "", "WH1", "", "", "1.00", "AED", "2026-11-01"],
    ["SYN-5001", "M", "ok row", "EA", "1", "10", "0", "", "WH1", "", "", "1.00", "AED", "2026-11-01"],
    ["SYN-5001", "M", "same key, different qty", "EA", "1", "99", "0", "", "WH1", "", "", "1.00", "AED", "2026-11-01"],
    ["", "M", "missing sku", "EA", "1", "10", "0", "", "WH1", "", "", "", "", ""],
    ["SYN-5002", "M", "negative stock", "EA", "1", "-4", "0", "", "WH1", "", "", "", "", ""],
    ["SYN-5003", "M", "bad date", "EA", "1", "4", "0", "", "WH1", "", "31/31/2026", "", "", ""],
    ["SYN-5004", "M", "text qty", "EA", "1", "ten", "0", "", "WH1", "", "", "", "", ""],
    ["SYN-5005", "M", "fractional pack", "EA", "2.5", "4", "0", "", "WH1", "", "", "", "", ""],
    ["SYN-5006", "M", "good row after errors", "EA", "1", "7", "1", "", "WH1", "", "", "2,500.00", "AED", "01/11/2026"]]
with open(D / "SYNTHETIC_stock_messy.csv", "w", newline="", encoding="utf-8") as f:
    csv.writer(f).writerows(messy)
Q = ["Quote No", "Quote Date", "Customer", "Line", "Requested Code", "Offered Code", "Brand", "Qty", "UOM", "Unit Price", "Currency", "Status", "Approval"]
quotes = [["SYNQ-001", "2026-03-10", "SYNTHETIC CUSTOMER ONE", "1", "", "SYN-1001", "A", "10", "PK", "55.00", "AED", "quoted", "approved"],
          ["SYNQ-002", "2026-05-02", "SYNTHETIC CUSTOMER TWO", "1", "", "SYN-1001", "A", "5", "PK", "58.00", "AED", "quoted", "approved"],
          ["SYNQ-003", "2025-01-02", "SYNTHETIC CUSTOMER ONE", "1", "", "SYN-1002", "A", "5", "PK", "22.00", "AED", "quoted", "approved"]]
with open(D / "SYNTHETIC_quotes.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(Q); w.writerows(quotes)
I = ["Invoice No", "Invoice Date", "Customer", "Line", "Code", "Product", "Qty", "UOM", "Unit Price", "Currency", "Tax", "Credit Note", "Void"]
inv = [["SYNI-001", "2026-04-01", "SYNTHETIC CUSTOMER ONE", "1", "SYN-1001", "tips", "8", "PK", "52.00", "AED", "5%", "", ""],
       ["SYNI-002", "2026-06-15", "SYNTHETIC CUSTOMER THREE", "1", "SYN-1001", "tips", "20", "PK", "49.00", "AED", "5%", "", ""],
       ["SYNI-003", "2026-06-20", "SYNTHETIC CUSTOMER THREE", "1", "SYN-1001", "tips", "2", "PK", "-49.00", "AED", "5%", "yes", ""],
       ["SYNI-004", "2026-02-01", "SYNTHETIC CUSTOMER ONE", "1", "SYN-1001", "tips", "1", "PK", "10.00", "AED", "5%", "", "yes"]]
with open(D / "SYNTHETIC_invoices.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(I); w.writerows(inv)
golden = {"version": "SYNTHETIC-1", "note": "SYNTHETIC labelled cases for the learning-loop regression suite. expected_code=null means: NO verified, sufficient stocked candidate should be proposed.",
          "suite": [{"id": "S1", "rfq_code": "SYN-1001", "qty": 10, "uom": "PK", "expected_code": "SYN-1001"},
                    {"id": "S2", "rfq_code": "SYN-9999", "qty": 5, "uom": "PK", "expected_code": None},
                    {"id": "S3", "rfq_code": "SYN-1002", "qty": 50, "uom": "PK", "expected_code": None},
                    {"id": "S4", "rfq_code": "SYN-3001", "qty": 5, "uom": "PK", "expected_code": "SYN-3001"}],
          "holdout": [{"id": "H1", "rfq_code": "SYN-1003", "qty": 100, "uom": "EA", "expected_code": None},
                      {"id": "H2", "rfq_code": "OLD-7777", "qty": 5, "uom": "PK", "expected_code": "SYN-3001"},
                      {"id": "H3", "rfq_code": "SYN-8888", "qty": 1, "uom": "PK", "expected_code": None}]}
(D / "SYNTHETIC_golden_matching.json").write_text(json.dumps(golden, indent=1))
print("synthetic data written")
