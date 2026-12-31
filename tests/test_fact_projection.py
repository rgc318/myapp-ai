from unittest import TestCase

from myapp_ai.fact_projection import projected_answer
from myapp_ai.schemas import ChatRequest


class TestFactProjection(TestCase):
	def request(self, scenario, context):
		return ChatRequest(scenario=scenario, context=context, user="sample", company="Demo",
			messages=[{"role": "user", "content": "对比"}])

	def test_bounds_use_all_rows_and_preserve_ties(self):
		rows = [{"item_name": code, "item_code": code, "created_at": f"2026-01-0{day} 01:02:03"}
			for code, day in [("A", 2), ("B", 1), ("C", 2)]]
		req = self.request("product_search", {"tool": "search_products", "company": "Demo",
			"fact_projection": "created_bounds", "products": rows,
			"query_resolution": {"status": "resolved", "scope": "catalog_created"}})
		self.assertIn("最早为B", projected_answer(req))
		self.assertIn("最晚为A、C", projected_answer(req))
		for changes in [{"item_name": "[跳转](https://example.org)"}, {"item_code": "B"},
			{"created_at": "invalid"}, {"created_at": None}]:
			ctx = {**req.context, "products": [{**rows[0], **changes}, *rows[1:]]}
			self.assertIsNone(projected_answer(req.model_copy(update={"context": ctx})))

	def test_totals_require_exact_period_visibility_and_model_choice(self):
		scope = {"company": "Demo", "date_from": "2026-01-01", "date_to": "2026-01-31"}
		report = {"meta": scope, "visibility": {"sales": True, "purchase": True},
			"overview": {"sales_amount_total": 0, "purchase_amount_total": 1111.25}}
		req = self.request("report_summary", {"tool": "get_business_report", "fact_projection": "order_totals",
			"dsl": {**scope, "report_type": "overview"}, "report": report})
		self.assertIn("采购订单金额 1,111.25", projected_answer(req))
		self.assertIn("销售订单金额 0.00", projected_answer(req))
		for changes in [{"company": "Other"}, {"model_alias": "fixed"}, {"scenario": "general"},
			{"context": {**req.context, "fact_projection": None}}]:
			self.assertIsNone(projected_answer(req.model_copy(update=changes)))
		for changes in [{"visibility": {"sales": True, "purchase": False}}, {"meta": {**scope, "date_to": "2026-02-01"}},
			{"overview": {"sales_amount_total": None, "purchase_amount_total": 1}}]:
			ctx = {**req.context, "report": {**report, **changes}}
			self.assertIsNone(projected_answer(req.model_copy(update={"context": ctx})))
