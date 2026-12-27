import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from scripts import verify_build as build


class BuildVerificationTests(TestCase):
	def setUp(self):
		self.sha = "a" * 40
		self.args = SimpleNamespace(revision=self.sha, development=False, test="test", runtime="prod", output=None)
		self.sources = {"evals": "fixtures", "runtime": "src"}
		self.manifest = {"runtime_revision": self.sha, "release_id": self.sha}
		self.git = self.enterContext(patch.object(build, "run", side_effect=[self.sha.encode(), b"", b""]))
		self.enterContext(patch.object(build, "fingerprints", return_value=self.sources))

	def test_revision_and_checkout(self):
		with patch.object(build, "inspect_image", return_value=("image", self.manifest)):
			self.assertEqual(build.verify(self.args)["revision"], self.sha)
		for response, issue in (
			([b"other"], "head_mismatch"), ([self.sha.encode(), b" M file"], "dirty_checkout"),
			([self.sha.encode(), b"", b"myapp_ai/ignored.py"], "untracked_package_file"),
		):
			self.git.side_effect = response
			with self.assertRaisesRegex(ValueError, issue):
				build.verify(self.args)

	def test_release_id_must_match_across_images(self):
		with patch.object(build, "inspect_image", side_effect=[
			("test", self.manifest), ("runtime", dict(self.manifest, release_id="other")),
		]), self.assertRaisesRegex(ValueError, "contract_mismatch"):
			build.verify(self.args)

	def test_matching_label_cannot_hide_wrong_source_or_runtime(self):
		info = {"Id": "immutable", "Config": {"Labels": {"org.opencontainers.image.revision": self.sha}}}
		self.git.side_effect = None
		self.git.return_value = json.dumps([info])
		probe = {"files": self.sources, "has_evals": True, "manifest": self.manifest}
		for change, issue in (
			({"files": {}}, "source_mismatch"), ({"has_evals": False}, "unexpected_eval_package"),
			({"manifest": {"runtime_revision": "other"}}, "runtime_revision_mismatch"),
		):
			with patch.object(build, "container", return_value=json.dumps({**probe, **change})) as run:
				with self.assertRaisesRegex(ValueError, issue):
					build.inspect_image("tag", self.sha, self.sources, True)
				self.assertEqual(run.call_args.args[0], "immutable")
