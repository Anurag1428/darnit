"""OSPS-GV-04.01 asks for a policy on reviewing collaborators, not for a CODEOWNERS file (#514).

The requirement is "the project documentation MUST have a policy that code
collaborators are reviewed prior to granting escalated permissions". A
``file_exists`` step on CODEOWNERS failed projects that document exactly that
policy in CONTRIBUTING.md or GOVERNANCE.md, and CODEOWNERS assigns reviewers
to paths rather than stating the policy.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from darnit_baseline.tools import audit_openssf_baseline

_POLICY = """# Contributing

A maintainer is granted write access only after the TSC reviews the request
and records its approval.
"""


def _repo(tmp_path: Path, files: dict[str, str]) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    for name, text in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.name=T", "-c", "user.email=t@example.com", "commit", "-qm", "init"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    return repo


def _gv_04_01(repo: Path) -> dict:
    report = json.loads(audit_openssf_baseline(local_path=str(repo), output_format="json"))
    return next(result for result in report["results"] if result["id"] == "OSPS-GV-04.01")


def test_a_documented_policy_without_codeowners_is_not_failed(tmp_path: Path) -> None:
    """The policy in CONTRIBUTING.md reaches the judgment step instead of failing on a missing file."""
    result = _gv_04_01(_repo(tmp_path, {"README.md": "# Example\n", "CONTRIBUTING.md": _POLICY}))

    assert result["status"] == "PENDING", result
    assert result["details"] == "LLM consultation required", result


def test_codeowners_alone_does_not_conclude_the_policy(tmp_path: Path) -> None:
    """Assigning reviewers to paths is not the policy, so the file alone must not pass."""
    result = _gv_04_01(_repo(tmp_path, {"README.md": "# Example\n", "CODEOWNERS": "* @example-owner\n"}))

    assert result["status"] != "PASS", result
