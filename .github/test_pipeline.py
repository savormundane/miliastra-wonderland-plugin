"""Offline release checks. Tests never run npm, create tags or upload packages."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

import release


class Candidate(unittest.TestCase):
    def setUp(self):
        self.run = {
            "id": 7,
            "head_sha": "revision",
            "head_branch": "main",
            "head_repository": {"full_name": release.REPO},
            "path": ".github/workflows/ci.yml",
            "event": "push",
            "status": "completed",
            "conclusion": "success",
        }
        self.jobs = [{"name": "DSH test", "conclusion": "success"}]
        self.artifact = {"id": 9, "name": "release-candidate", "expired": False}
        mock = patch.object(release, "api", side_effect=self.api)
        mock.start()
        self.addCleanup(mock.stop)

    def api(self, path):
        if path.startswith("workflows/ci.yml/runs?"):
            return {"workflow_runs": [self.run]}
        if path == "runs/7":
            return self.run
        if path.startswith("runs/7/jobs"):
            return {"jobs": self.jobs}
        if path.startswith("runs/7/artifacts"):
            return {"artifacts": [self.artifact]}
        self.fail(path)

    def test_only_successful_main_ci_for_this_commit(self):
        self.assertEqual(release.select("revision"), (7, 9))
        for changed in (
            {"head_sha": "other"},
            {"head_branch": "feature"},
            {"event": "pull_request"},
            {"head_repository": {"full_name": "fork/project"}},
            {"conclusion": "failure"},
            {"path": ".github/workflows/unrelated.yml"},
            {"status": "in_progress"},
        ):
            with (
                self.subTest(changed=changed),
                patch.dict(self.run, changed),
                self.assertRaises(ValueError),
            ):
                release.select("revision")
        for item, key, value in (
            (self.jobs[0], "conclusion", "skipped"),
            (self.jobs[0], "name", "other"),
            (self.artifact, "expired", True),
            (self.artifact, "name", "other"),
        ):
            with patch.dict(item, {key: value}), self.assertRaises(ValueError):
                release.select("revision")

    def test_npm_recovery_checks_original_run(self):
        self.assertEqual(release.select("revision", "7"), (7, 9))
        self.run.update(
            path=".github/workflows/release.yml", event="workflow_dispatch", conclusion="failure"
        )
        with self.assertRaises(ValueError):
            release.select("revision", "7")
        self.jobs[0]["name"] = "github-release"
        self.assertEqual(release.select("revision", "7"), (7, 9))
        with self.assertRaises(ValueError):
            release.select("other", "7")

    def test_both_archives_and_notes_are_bound_to_the_commit(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            version = "1.2.3"
            tgz = f"{release.PACKAGE}-{version}.tgz"
            digest = hashlib.sha256(b"data").hexdigest()
            assets = {tgz: digest, release.agent_plugins_zip_name(version): digest}
            report = {
                "version": version,
                "tag": "v1.2.3",
                "source_commit": "revision",
                "notes_sha256": digest,
                "assets": assets,
                "npm": {"filename": tgz},
            }
            (root / "release-review.json").write_text(json.dumps(report))
            for name in assets:
                (root / f"{name}.sha256").write_text(f"{digest}  {name}\n")
                (root / name).write_bytes(b"data")
            (root / "release-notes.md").write_bytes(b"data")
            release.verify(root, version, "revision")
            with self.assertRaises(ValueError):
                release.verify(root, version, "other")
            for name in [*assets, "release-notes.md", f"{tgz}.sha256"]:
                file = root / name
                original = file.read_bytes()
                file.write_bytes(b"changed")
                with self.assertRaises(ValueError):
                    release.verify(root, version, "revision")
                file.write_bytes(original)


class Registry(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.archive = Path(folder.name) / f"{release.PACKAGE}-1.2.3.tgz"
        self.archive.write_bytes(b"checked")
        self.history = {"name": release.PACKAGE, "versions": {}}
        self.metadata = {
            "name": release.PACKAGE,
            "version": "1.2.3",
            "dist": {
                "attestations": {"provenance": True},
                "tarball": f"{release.REGISTRY}/-/{self.archive.name}",
            },
            "_npmUser": {
                "trustedPublisher": {"id": "github"},
                "email": "npm-oidc-no-reply@github.com",
            },
        }
        self.missing = HTTPError(release.REGISTRY, 404, "not ready", {}, None)
        for name, module, attr in (
            ("upload", release.subprocess, "run"),
            ("fetch", release, "read_registry"),
            ("sleep", release.time, "sleep"),
        ):
            mock = patch.object(module, attr)
            setattr(self, name, mock.start())
            self.addCleanup(mock.stop)

    def publish(self, *responses):
        self.fetch.side_effect = [json.dumps(self.history), *responses]
        release.publish_npm(self.archive, "1.2.3", "approved")

    def test_version_precedes_tarball_and_latest(self):
        self.publish(
            self.missing,
            self.missing,
            json.dumps(self.metadata),
            self.missing,
            b"checked",
            '{"version":"1.2.2"}',
            b"checked",
            '{"version":"1.2.3"}',
        )
        self.upload.assert_called_once()
        self.assertEqual(self.sleep.call_count, 3)

    def test_only_the_exact_hosted_build_path_survives_download(self):
        repo = "miliastra-wonderland-plugin"
        self.metadata["_resolved"] = (
            f"/home/runner/work/{repo}/{repo}/candidate/{self.archive.name}"
        )
        self.publish(json.dumps(self.metadata), b"checked", '{"version":"1.2.3"}')
        self.metadata["_resolved"] = f"/home/runner/work/other/other/candidate/{self.archive.name}"
        with self.assertRaisesRegex(ValueError, "source path"):
            self.publish(json.dumps(self.metadata))
        self.upload.assert_not_called()

    def test_existing_version_never_republished(self):
        self.history["versions"]["1.2.3"] = {}
        self.publish(self.missing, json.dumps(self.metadata), b"checked", '{"version":"1.2.3"}')
        self.upload.assert_not_called()

    def test_integrity_and_provenance_errors_stop_immediately(self):
        with self.assertRaisesRegex(ValueError, "bytes"):
            self.publish(json.dumps(self.metadata), b"unexpected")
        self.metadata.pop("_npmUser")
        with self.assertRaisesRegex(ValueError, "provenance"):
            self.publish(json.dumps(self.metadata))
        self.upload.assert_not_called()
        self.sleep.assert_not_called()

    def test_availability_timeout_does_not_retry_publish(self):
        with self.assertRaises(TimeoutError):
            self.publish(*([self.missing] * 36))
        self.upload.assert_called_once()
