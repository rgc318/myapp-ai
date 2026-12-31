"""Small, closed set of model-selected projections over fresh ERP results."""

import math
import re
from datetime import date, datetime

from .schemas import AgentRequest, ChatRequest


def _label(value) -> bool:
	return isinstance(value, str) and bool(re.fullmatch(r"[\w .（）()/-]{1,140}", value)) and bool(value.strip())


def _bounds(context: dict) -> str | None:
	rows = context.get("products")
	resolution = context.get("query_resolution")
	if (
		context.get("tool") != "search_products" or not isinstance(resolution, dict)
		or resolution.get("status") != "resolved" or resolution.get("scope") not in ("catalog", "catalog_created")
		or not isinstance(rows, list) or not 2 <= len(rows) <= 10
	):
		return None
	values = []
	for row in rows:
		if not isinstance(row, dict) or not _label(row.get("item_name")) or not _label(row.get("item_code")):
			return None
		stamp = datetime.fromisoformat(row["created_at"])
		if stamp.tzinfo or not re.fullmatch(r"\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d(?:\.\d+)?", row["created_at"]):
			return None
		values.append((stamp, row["item_name"], row["item_code"]))
	values.sort()
	if len({code for _, _, code in values}) != len(rows):
		return None

	def describe(when):
		names = "、".join(f"{name}（{code}）" if code != name else name for stamp, name, code in values if stamp == when)
		return f"{names}，{when.isoformat(sep=' ')}"

	return f"在刚核对的 {len(rows)} 个商品中，创建时间如下。\n\n- 最早为{describe(values[0][0])}\n- 最晚为{describe(values[-1][0])}"


def _totals(context: dict, company: str) -> str | None:
	report, dsl = context["report"], context["dsl"]
	if context.get("tool") != "get_business_report" or dsl["report_type"] != "overview" or not _label(company):
		return None
	if any(dsl[key] != report["meta"][key] for key in ("company", "date_from", "date_to")) or dsl["company"] != company:
		return None
	start, end = (date.fromisoformat(dsl[key]) for key in ("date_from", "date_to"))
	if start > end or not all(report["visibility"][key] is True for key in ("sales", "purchase")):
		return None
	sales, purchase = (report["overview"][key] for key in ("sales_amount_total", "purchase_amount_total"))
	if not all(type(value) in (float, int) and math.isfinite(value) and round(value, 2) == value for value in (sales, purchase)):
		return None
	return f"{company} 经营总览（{start} 至 {end}），按订单金额统计。\n\n- 销售订单金额 {sales:,.2f}\n- 采购订单金额 {purchase:,.2f}"


def projected_answer(request: ChatRequest) -> str | None:
	if (
		isinstance(request, AgentRequest) or request.model_alias or request.attachments or not request.company
		or not request.locale.lower().startswith("zh") or request.messages[-1].role != "user"
		or any(message.attachments for message in request.messages)
	):
		return None
	context = request.context or {}
	try:
		if request.scenario == "product_search" and context.get("fact_projection") == "created_bounds" and context.get("company") == request.company:
			return _bounds(context)
		if request.scenario == "report_summary" and context.get("fact_projection") == "order_totals":
			return _totals(context, request.company)
	except (KeyError, ValueError, TypeError, OverflowError):
		# Missing or malformed evidence must never be silently substituted with zero.
		return None
	return None
