import unittest
from pathlib import Path

from optiply.spec import load_spec


class OrderMomentSkipTest(unittest.TestCase):
    def test_skip_warning_survives_short_body_description(self):
        spec = load_spec(Path(__file__).resolve().parents[1] / "api_swagger.json")
        op = spec.get("OrderMomentService_update")
        assert op is not None
        fields = spec.body_fields(op.body_ref)
        text = next(field["description"] for group in fields.values()
                    for field in group if field["name"] == "planFromDate")
        for warning in ("Not a one-off move", "Manual: ignored for planning",
                        "resets all unused moments", "exact date", "YYYY-MM-DD"):
            self.assertIn(warning, text)
