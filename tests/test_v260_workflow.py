"""Static guards on .github/workflows/windows-build.yml (a Linux test cannot run Windows, but it can stop the workflow regressing)."""
import re
import unittest
from pathlib import Path

W = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "windows-build.yml").read_text(encoding="utf-8")


class Workflow(unittest.TestCase):
    def test_nothing_is_published_automatically(self):
        self.assertEqual(len(re.findall(r"gh release create", W)), 1)
        pub = W[W.index("  publish:"):]
        self.assertIn("gh release create", pub)
        self.assertIn("github.event_name == 'workflow_dispatch' && inputs.publish", pub)
        self.assertIn("environment: release-approval", pub)
        self.assertIn("--draft", pub)
        head = W[:W.index("jobs:")]
        self.assertIn("contents: read", head)                       # the build job itself cannot write releases
        self.assertNotIn("contents: write", W[:W.index("  publish:")])

    def test_upgrade_from_2_5_0_is_really_tested(self):
        self.assertIn("ref: release/2.5.0-demo", W)
        self.assertIn('ver="2.5.0"', W)
        self.assertIn("needs: baseline-2-5-0", W)
        self.assertIn('-match "schema 9"', W)                       # the old installer must really produce schema 9
        self.assertIn('-eq "10"', W)                                # and the new one must migrate it to 10

    def test_activation_is_exercised_in_the_installed_app_with_synthetic_data_only(self):
        self.assertIn("--activate-private", W)
        self.assertIn("make_tally_synthetic.py", W)
        self.assertNotIn(".qmdata\"", W.replace("synthetic.qmdata", ""))      # no private package name is referenced

    def test_version_and_privacy_guards_remain(self):
        self.assertIn('$v -ne "2.6.0"', W)
        self.assertIn("customers_seed.json", W)


if __name__ == "__main__":
    unittest.main()


class PrivacyScanner(unittest.TestCase):
    def test_scanner_flags_private_shapes_and_stays_quiet_on_synthetic(self):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
        import privacy_scan as P
        bad = P.check_name("Recovery/MILAB-Private-Data-2.6.0.qmdata") + P.check_name("customers/Real Customer Quote.xlsx") + P.check_name("x/live.db")
        self.assertEqual(len(bad), 3)
        self.assertTrue(P.check_text("a.py", "contact buyer" + "@" + "realcustomer.ae"))
        self.assertTrue(P.check_text("a.py", "TRN " + "100" + "987654321098"))
        self.assertTrue(P.check_text("a.py", "C:" + "\\Users\\" + "jsmith" + "\\Documents"))
        self.assertTrue(P.check_text("a.py", "token ghp_" + "a" * 30))
        self.assertEqual(P.check_text("a.py", "sam@alpha.example x@example.invalid TRN 100000000000003"), [])
        self.assertEqual(P.check_name("docs/samples_2.5.0/S1/MIQS99901_SYNTHETIC.docx"), [])
