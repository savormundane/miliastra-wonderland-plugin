"""Promote a checked dev build. Keep the artifact identity fixed across jobs."""

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from ci_plan import SHARDS

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_public_scope import check_npm_metadata
from package_release import agent_plugins_zip_name

REPO = "savormundane/miliastra-wonderland-plugin"
PACKAGE = "dsh-miliastra-wonderland"
REGISTRY = f"https://registry.npmjs.org/{PACKAGE}"
CANDIDATE_JOBS = {"Repository and workflows", "Windows and Python 3.12.10", "Build and exercise packages"}
FULL_REGRESSIONS = {f"{system} tests ({group})" for system in ("Windows", "Linux") for group in SHARDS}


def api(path):
    return json.loads(subprocess.check_output(["gh", "api", f"repos/{REPO}/actions/{path}"]))


def select(commit, recovery=""):
    """Recovery also accepts a historical Release run that built its own archive."""
    if recovery:
        if not re.fullmatch("[1-9][0-9]*", recovery):
            raise ValueError("Expected a numeric recovery run ID")
        runs = [api(f"runs/{recovery}")]
    else:
        runs = api(f"workflows/ci.yml/runs?branch=dev&head_sha={commit}")["workflow_runs"]
    for run in runs:
        if not (
            run["head_sha"] == commit
            and run["head_branch"] == "dev"
            and run["head_repository"]["full_name"] == REPO
            and run["event"] in ("push", "workflow_dispatch")
            and run["status"] == "completed"
        ):
            continue
        legacy = recovery and run["path"] == ".github/workflows/release.yml"
        if not legacy and (
            run["path"] != ".github/workflows/ci.yml" or run["conclusion"] != "success"
        ):
            continue
        run_id = run["id"]
        jobs = api(f"runs/{run_id}/jobs?per_page=100")["jobs"]
        passed = {job["name"] for job in jobs if job["conclusion"] == "success"}
        if legacy:
            if run["event"] != "workflow_dispatch" or "github-release" not in passed:
                continue
        # Native hosts use this exact artifact in Release, after candidate selection.
        elif not CANDIDATE_JOBS.issubset(passed):
            continue
        elif not recovery and not FULL_REGRESSIONS.issubset(passed):
            # Reject partial or skipped matrices even if a summary job is green.
            # npm recovery can predate the Linux matrix and only uses published ZIPs.
            continue
        for item in api(f"runs/{run_id}/artifacts?name=release-candidate")["artifacts"]:
            if item["name"] == "release-candidate" and not item["expired"]:
                return run_id, item["id"]
    raise ValueError("缺少该提交通过验收的工件。请检查 dev 的 CI 状态、工件保留期和来源。")


def verify(folder, version, commit):
    report = json.loads((folder / "release-review.json").read_bytes())
    zip_name = agent_plugins_zip_name(version)
    tgz = f"{PACKAGE}-{version}.tgz"
    if (report["version"], report["tag"], report["source_commit"], report["npm"]["filename"]) != (
        version,
        f"v{version}",
        commit,
        tgz,
    ):
        raise ValueError("Candidate identity mismatch")
    for name in (zip_name, tgz):
        digest = hashlib.sha256((folder / name).read_bytes()).hexdigest()
        if (
            report["assets"][name] != digest
            or (folder / f"{name}.sha256").read_text().strip() != f"{digest}  {name}"
        ):
            raise ValueError(f"Checksum mismatch: {name}")
        print(f"{name} {digest}")
    if (
        hashlib.sha256((folder / "release-notes.md").read_bytes()).hexdigest()
        != report["notes_sha256"]
    ):
        raise ValueError("Release notes mismatch")


def read_registry(url):
    with urlopen(Request(url, headers={"Cache-Control": "no-cache"}), timeout=45) as response:
        return response.read()


def upload(archive):
    env = os.environ.copy()
    for key in (
        "NODE_AUTH_TOKEN",
        "NPM_TOKEN",
        "GH_TOKEN",
        "NPM_PUBLIC_CONTACT_EMAIL",
    ):
        env.pop(key, None)
    subprocess.run(
        [
            "npm",
            "publish",
            f"./{archive.name}",
            "--registry=https://registry.npmjs.org/",
            "--access",
            "public",
            "--tag",
            "latest",
            "--ignore-scripts",
            "--loglevel=warn",
        ],
        cwd=archive.parent,
        check=True,
        env=env,
    )


def publish_npm(archive, version, contact):
    """A missing tarball or stale latest after upload must never trigger another upload."""
    if not contact:
        raise ValueError("Set the approved npm contact in NPM_PUBLIC_CONTACT_EMAIL")
    history = json.loads(read_registry(REGISTRY))
    if history["name"] != PACKAGE or not isinstance(history["versions"], dict):
        raise ValueError("Unexpected npm registry response")
    uploaded = version in history["versions"]
    verified = False
    tarball = f"{REGISTRY}/-/{archive.name}"
    for attempt in range(36):
        try:
            if not verified:
                try:
                    metadata = json.loads(read_registry(f"{REGISTRY}/{version}"))
                except HTTPError as error:
                    if uploaded or error.code != 404:
                        raise
                    upload(archive)
                    uploaded = True
                    continue
                if (metadata["name"], metadata["version"], metadata["dist"]["tarball"]) != (
                    PACKAGE,
                    version,
                    tarball,
                ):
                    raise ValueError("Unexpected npm version or tarball")
                check_npm_metadata(metadata, contact, archive, history=history)
                verified = True
            if read_registry(tarball) != archive.read_bytes():
                raise ValueError("Published npm bytes differ from the checked candidate")
            if json.loads(read_registry(f"{REGISTRY}/latest"))["version"] == version:
                print(f"{PACKAGE}@{version} is public and matches the tested archive.")
                return
            reason = "latest has not updated"
        except HTTPError as error:
            if error.code not in (404, 429, 500, 502, 503, 504):
                raise
            reason = f"{error.url} returned {error.code}"
        except (URLError, TimeoutError) as error:
            reason = type(error).__name__
        print(f"Waiting for npm ({attempt + 1}/36): {reason}", flush=True)
        if attempt < 35:
            time.sleep(25)
    raise TimeoutError("Check registry propagation and npm scan status before retrying.")


if __name__ == "__main__":
    command = sys.argv[1]
    version = os.environ["VERSION"]
    commit = os.environ["SOURCE_COMMIT"]
    if command == "select":
        run, artifact = select(commit, os.getenv("NPM_CANDIDATE_RUN", ""))
        print(f"Using https://github.com/{REPO}/actions/runs/{run} artifact {artifact}")
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            print(f"run_id={run}\nartifact_id={artifact}", file=output)
    elif command in ("verify", "npm"):
        candidate = Path("candidate")
        verify(candidate, version, commit)
        if command == "npm":
            publish_npm(
                candidate / f"{PACKAGE}-{version}.tgz",
                version,
                os.environ["NPM_PUBLIC_CONTACT_EMAIL"],
            )
    else:
        raise ValueError("Unknown release operation")
