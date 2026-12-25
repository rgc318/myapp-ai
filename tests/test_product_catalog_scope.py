from unittest import TestCase

from pydantic import ValidationError

from myapp_ai.agent_guardrails import AgentRuntimeError
from myapp_ai.agent_tools import validate_tool_arguments
from myapp_ai.schemas import IntentParseCandidate


class TestProductCatalogScope(TestCase):
	def candidate(self, **changes):
		return IntentParseCandidate(**{
			"intent": "product_search", "confidence": 0.99, "product_query": None,
			"entities": [], "report_type": None, "date_preset": "all", "date_from": None,
			"date_to": None, "status": "all", "sort": "latest", "min_amount": None, "limit": 3,
			**changes,
		})

	def test_missing_scope_does_not_turn_an_unidentified_product_into_a_catalog(self):
		self.assertEqual(self.candidate().product_search_scope, "matching")
		self.assertEqual(self.candidate(product_search_scope="catalog").product_search_scope, "catalog")
		with self.assertRaises(ValidationError):
			self.candidate(product_search_scope="all-companies")

	def test_tool_old_requests_remain_matching_and_catalog_is_explicit(self):
		old = validate_tool_arguments("search_products", {"query": "cola", "match_mode": "auto", "search_fields": [], "limit": 3})
		self.assertEqual(old["query_scope"], "matching")
		catalog = validate_tool_arguments("search_products", {"query": "", "query_scope": "catalog", "match_mode": "auto", "search_fields": [], "limit": 3})
		self.assertEqual(catalog["query_scope"], "catalog")

	def test_catalog_cannot_discard_names_attributes_or_match_constraints(self):
		base = {"query": "", "query_scope": "catalog", "match_mode": "auto", "search_fields": [], "limit": 3}
		for changes in [{"query": "Missing SKU"}, {"query_variants": ["blue"]}, {"hypotheses": ["cola"]}, {"attributes": {"brand": "Brand"}}, {"match_mode": "exact"}, {"search_fields": ["barcode"]}, {"query_scope": "matching"}]:
			with self.subTest(changes=changes), self.assertRaises(AgentRuntimeError):
				validate_tool_arguments("search_products", {**base, **changes})
