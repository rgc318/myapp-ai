from unittest import TestCase

from pydantic import ValidationError

from myapp_ai.prompts import PROMPT_REGISTRY
from myapp_ai.schemas import ProductSetupPatchCandidate


class TestProductPricingSchema(TestCase):
	def test_per_unit_prices_and_unknown_packaging_are_preserved(self):
		patch = ProductSetupPatchCandidate.model_validate({"stock_uom": "Box", "prices": [
			{"price_list": "Retail", "rate": 3.5, "uom": "Bottle", "interpretation": "inferred", "evidence": "3.5元每瓶"},
			{"price_list": "Wholesale", "rate": 30, "uom": "Box", "interpretation": "inferred"},
			{"price_list": "Standard Buying", "rate": 25, "uom": "Box"}],
			"uom_relations": [{"from_uom": "Bottle", "from_qty": None, "to_uom": "Box", "to_qty": 1}]})
		self.assertEqual(len(patch.prices), 3)
		self.assertIsNone(patch.uom_relations[0].from_qty)
		self.assertEqual(patch.model_dump()["prices"][0]["uom"], "Bottle")

	def test_invalid_rate_and_unknown_price_role_rejected(self):
		for row in ({"price_list": "Retail", "rate": float("inf")}, {"price_list": "Retail", "rate": -1}, {"price_list": "Special", "rate": 1}):
			with self.subTest(row=row), self.assertRaises(ValidationError):
				ProductSetupPatchCandidate.model_validate({"prices": [row]})

	def test_prompt_contract_and_unsupported_conditions(self):
		self.assertEqual(PROMPT_REGISTRY["product_setup_draft"].version, "product-setup-draft-v11")
		self.assertIn("pricing_unresolved", PROMPT_REGISTRY["product_setup_draft"].text)
		self.assertEqual(ProductSetupPatchCandidate(pricing_unresolved=["数量阶梯价格待处理"]).pricing_unresolved, ["数量阶梯价格待处理"])

	def test_product_setup_accepts_nickname_and_explicit_clear(self):
		patch = ProductSetupPatchCandidate(nickname="红盖", clear_fields=["nickname"])
		self.assertEqual(patch.nickname, "红盖")
		self.assertEqual(patch.clear_fields, ["nickname"])

	def test_opening_cost_is_independent_and_explicit(self):
		self.assertIsNone(ProductSetupPatchCandidate(standard_buying_rate=48).opening_valuation_rate)
		for rate in (0, 37.25):
			self.assertEqual(ProductSetupPatchCandidate(opening_valuation_rate=rate).opening_valuation_rate, rate)
		for invalid in (-1, False, float("inf")):
			with self.assertRaises(ValidationError):
				ProductSetupPatchCandidate(opening_valuation_rate=invalid)
