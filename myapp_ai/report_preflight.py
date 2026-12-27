"""Local chat report diagnostics only. Never discover models, call providers or publish a policy."""

import argparse
import json

from .config import Settings, get_settings
from .governance import (
	_load_gate_report,
	_report_dataset_identity,
	_report_model_aliases,
	_report_provenance_errors,
)
from .release_provenance import is_release_revision


def inspect_reports(settings: Settings, aliases: list[str], *, dataset=None) -> dict:
	issues = []
	if not is_release_revision(settings.runtime_revision):
		issues.append("runtime_not_release_grade")
	if not aliases or any(not alias.strip() for alias in aliases) or len(set(aliases)) != len(aliases):
		issues.append("invalid_model_list")
	identities = {}
	for mode, path in (
		("offline", settings.governance_offline_gate_report_path),
		("live", settings.governance_live_gate_report_path),
	):
		if not path:
			issues.append(f"{mode}_path_unconfigured")
			continue
		try:
			report, errors = _load_gate_report(path, expected_mode=mode)
			if errors or not report:
				issues.append(f"{mode}_missing_or_invalid")
				continue
			if _report_provenance_errors(report, settings):
				issues.append(f"{mode}_provenance_mismatch")
			identities[mode] = _report_dataset_identity(report)
			if dataset is not None:
				expected = {case.id: case.scenario for case in dataset.cases if mode in case.modes}
				actual = {case["id"]: case.get("scenario") for case in report["cases"]}
				if identities[mode] != (dataset.name, dataset.version, dataset.sha256) or expected != actual:
					issues.append(f"{mode}_dataset_coverage_mismatch")
			if mode == "live":
				if _report_model_aliases(report) != aliases:
					issues.append("live_model_order_mismatch")
		except (TypeError, ValueError, AttributeError, OSError, RecursionError):
			issues.append(f"{mode}_missing_or_invalid")
	if len(identities) == 2 and identities["live"] != identities["offline"]:
		issues.append("dataset_mismatch")
	return {"reports_match": not issues, "issues": issues}


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("--model", action="append", required=True, help="Primary first, then each fallback in order")
	report = inspect_reports(get_settings(), parser.parse_args().model)
	print(json.dumps(report, sort_keys=True))
	return 0 if report["reports_match"] else 2


if __name__ == "__main__":
	raise SystemExit(main())
