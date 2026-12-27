"""Compare local AI images to the checkout without mounting source, credentials or reports."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path


def require(condition, reason):
	if not condition:
		raise ValueError(reason)


def fingerprints():
	root = Path("myapp_ai")
	groups = {"runtime": {}, "evals": {}}
	for path in sorted(root.rglob("*")):
		if not path.is_file() or "__pycache__" in path.parts or path.suffix in {".pyc", ".pyo"}:
			continue
		group = "evals" if path.parts[1] == "evals" else "runtime"
		groups[group][path.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
	return {
		key: hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest() if files else None
		for key, files in groups.items()
	}


def offline():
	from myapp_ai.evals.dataset import load_dataset
	from myapp_ai.evals.runner import main
	from myapp_ai.governance import _load_gate_report

	with tempfile.TemporaryDirectory() as directory:
		path = Path(directory) / "offline.json"
		require(main(["--mode", "offline", "--no-langfuse-scores", "--output", str(path)]) == 0, "offline_failed")
		report, errors = _load_gate_report(str(path), expected_mode="offline")
		require(report and not errors, "offline_invalid")
		dataset = load_dataset("core")
		expected = {case.id: case.scenario for case in dataset.cases if "offline" in case.modes}
		require(report["dataset"]["sha256"] == dataset.sha256 and
			{case["id"]: case["scenario"] for case in report["cases"]} == expected, "coverage_mismatch")
		sys.stdout.buffer.write(path.read_bytes())


def inside():
	from importlib.util import find_spec

	from myapp_ai.runtime_contract import runtime_contract_manifest

	revision = os.environ["MYAPP_AI_RUNTIME_REVISION"]
	release = os.environ["MYAPP_AI_RELEASE_ID"]
	print(json.dumps({
		"files": fingerprints(),
		"has_evals": find_spec("myapp_ai.evals") is not None,
		"manifest": runtime_contract_manifest(runtime_revision=revision, release_id=release),
	}))


def run(*args, data=None):
	return subprocess.run(args, input=data, capture_output=True, check=True, timeout=180).stdout


def container(image, *args, data=None):
	return run("docker", "run", "--rm", "-i", "--network", "none", "--read-only",
		"--tmpfs", "/tmp:rw,noexec,nosuid,size=64m", "--entrypoint", "python", image, *args, data=data)


def inspect_image(tag, revision, sources, test):
	info = json.loads(run("docker", "image", "inspect", "--", tag))[0]
	labels = info["Config"].get("Labels") or {}
	require(labels.get("org.opencontainers.image.revision") == revision, "image_revision_mismatch")
	image = info["Id"]
	probe = json.loads(container(image, "-", data=Path(__file__).read_bytes()))
	require(probe["has_evals"] == test, "unexpected_eval_package")
	expected = sources if test else {**sources, "evals": None}
	require(probe["files"] == expected, "source_mismatch")
	manifest = probe["manifest"]
	require(manifest["runtime_revision"] == revision, "runtime_revision_mismatch")
	return image, manifest


def verify(args):
	revision = args.revision or "unversioned"
	if args.revision is not None:
		require(re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", args.revision), "invalid_revision")
		require(args.revision == run("git", "rev-parse", "--verify", "HEAD").decode().strip(), "head_mismatch")
		require(not run("git", "status", "--porcelain", "--untracked-files=all"), "dirty_checkout")
		# Git status omits ignored files that Docker can still copy.
		for name in run("git", "ls-files", "--others", "-z", "myapp_ai").split(b"\0"):
			path = Path(os.fsdecode(name))
			if name and "__pycache__" not in path.parts and path.suffix not in {".pyc", ".pyo"}:
				raise ValueError("untracked_package_file")
	sources = fingerprints()
	require(all(sources.values()), "missing_source")
	test, manifest = inspect_image(args.test, revision, sources, True)
	runtime, other = inspect_image(args.runtime, revision, sources, False)
	require(manifest == other, "contract_mismatch")
	require(manifest["release_id"] not in {"", "unversioned"} or args.development, "missing_release_id")
	result = {"revision": revision, "test": test, "runtime": runtime, "files": sources,
		"release_id": manifest["release_id"], "development": args.development}
	if args.output:
		require(not args.output.exists(), "output_exists")
		raw = container(test, "-", "offline", data=Path(__file__).read_bytes())
		report = json.loads(raw)
		provenance = report["provenance"]
		require(provenance["runtime_revision"] == revision, "report_revision_mismatch")
		for name in ("prompt_manifest", "tool_manifest"):
			require(provenance[name]["sha256"] == manifest[name + "_sha256"], "report_manifest_mismatch")
		require(report["content_included"] is False and report["mode"] == "offline", "unexpected_report")
		require(report["summary"]["passed"] and report["summary"]["release_gate_eligible"], "offline_failed")
		# Publish only a complete file and never replace an existing report.
		with tempfile.TemporaryDirectory(dir=args.output.parent) as directory:
			path = Path(directory) / "offline.json"
			path.write_bytes(raw)
			os.link(path, args.output)
		result.update(offline_cases=report["dataset"]["case_count"], report_sha256=hashlib.sha256(raw).hexdigest())
	return result


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	mode = parser.add_mutually_exclusive_group(required=True)
	mode.add_argument("--development", action="store_true")
	mode.add_argument("--revision")
	parser.add_argument("--test", required=True)
	parser.add_argument("--runtime", required=True)
	parser.add_argument("--output", type=Path, help="Optionally run offline evaluation and save a new report")
	args = parser.parse_args()
	try:
		print(json.dumps(verify(args), sort_keys=True))
	except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError) as error:
		reason = str(error) if type(error) is ValueError else type(error).__name__
		print(json.dumps({"issue": reason}), file=sys.stderr)
		return 2
	return 0


if __name__ == "__main__":
	if sys.argv[0] == "-":
		offline() if sys.argv[1:] == ["offline"] else inside()
	else:
		raise SystemExit(main())
