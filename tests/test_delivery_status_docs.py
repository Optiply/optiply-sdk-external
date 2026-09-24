from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class DeliveryStatusDocsTests(unittest.TestCase):
    def test_current_routing_is_not_described_as_pending_review(self):
        text = (ROOT / "UPDATING.md").read_text()
        self.assertIn("## Version 0.3.1 — merged production and acceptance routing", text)
        self.assertIn("b7dbfd4a015b28754305822e396587f9b959dc77", text)
        self.assertNotIn("b7c8647281999471c07d7548c5e3954ddde8bc67", text)
        self.assertIn("current `main` contains it", text)
        self.assertNotIn("This candidate requires review/merge before consumption", text)


if __name__ == "__main__":
    unittest.main()