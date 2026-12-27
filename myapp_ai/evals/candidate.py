"""Inspect local core evaluation artifacts without credentials, network access or inference."""

import argparse
import json
from dataclasses import replace

from ..report_preflight import inspect_reports
from .dataset import load_dataset
from .runner import _offline_cli_settings


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("--model", action="append", required=True, help="Primary, then ordered fallbacks")
	parser.add_argument("--offline", required=True)
	parser.add_argument("--live", default="")
	args = parser.parse_args()
	settings = replace(
		_offline_cli_settings(),
		governance_offline_gate_report_path=args.offline,
		governance_live_gate_report_path=args.live,
	)
	dataset = load_dataset("core")
	result = inspect_reports(settings, args.model, dataset=dataset)
	result["dataset_sha256"] = dataset.sha256
	result["offline_cases"] = sum("offline" in case.modes for case in dataset.cases)
	result["live_cases_per_model"] = sum("live" in case.modes for case in dataset.cases)
	result["live_agent_cases_per_model"] = sum(
		"live" in case.modes and "agent" in case.tags for case in dataset.cases
	)
	print(json.dumps(result, sort_keys=True))
	return 0 if result["reports_match"] else 2


if __name__ == "__main__":
	raise SystemExit(main())
