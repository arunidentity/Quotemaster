import unittest
from qm.rfq_extract import parse_fields


class SpacedModels(unittest.TestCase):
    def test_model_keeps_alternative_and_quantity(self):
        row = parse_fields("Stirrer, IKA C-MAG HS 10 or equivalent, Qty 3 Nos")
        self.assertEqual(row["catalog"], "C-MAG HS 10")
        self.assertIn("or equivalent", row["description"])
        self.assertEqual(row["qty"], "3")

    def test_capacity_is_not_part_of_model(self):
        row = parse_fields("Stirrer, IKA C-MAG HS 10 L, Qty 3 Nos")
        self.assertNotEqual(row["catalog"], "C-MAG HS 10")
