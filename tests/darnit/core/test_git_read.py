"""Read-side git commands never start a program named in the audited repository's config (#617).

``git status`` runs ``core.fsmonitor``, and ``git log --format=%G?`` runs
``gpg.program``. A repository whose ``.git`` came from an archive, a shared
volume or a prepared workspace can therefore name a program for git to start
on this machine. Every read-side call darnit makes goes through
:func:`darnit.core.executables.read_git_argv`, which overrides both settings.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from darnit.core.audit_cache import _is_working_tree_dirty
from darnit.core.executables import read_git_argv
from darnit.remediation import git_state


def _commit(repo: Path) -> None:
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-qm", "init"],
        cwd=repo,
        check=True,
        capture_output=True,
    )


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True, capture_output=True)
    (repo / "README.md").write_text("hello\n")
    _commit(repo)
    return repo


def _setting(argv: list[str], key: str) -> str | None:
    """The value ``argv`` gives ``key`` on the command line, if any."""
    for position, item in enumerate(argv[:-1]):
        if item == "-c" and argv[position + 1].startswith(f"{key}="):
            return argv[position + 1].split("=", 1)[1]
    return None


class TestReadGitArgv:
    """The argv a read-side call runs with."""

    def test_a_read_command_turns_off_the_repositorys_fsmonitor(self, tmp_path: Path) -> None:
        argv = read_git_argv(["git", "status", "--porcelain"], tmp_path)

        assert argv[1] == "--no-optional-locks"
        assert _setting(argv, "core.fsmonitor") == "false"
        assert argv[-2:] == ["status", "--porcelain"]

    def test_a_command_that_does_not_check_signatures_pins_no_gpg(self, tmp_path: Path) -> None:
        argv = read_git_argv(["git", "status", "--porcelain"], tmp_path)

        assert _setting(argv, "gpg.program") is None
        assert _setting(argv, "gpg.ssh.program") is None

    def test_a_signature_check_pins_the_programs_outside_the_repository(self, tmp_path: Path) -> None:
        argv = read_git_argv(["git", "log", "--format=%G?"], tmp_path, signatures=True)

        for key, fallback in (("gpg.program", "gpg"), ("gpg.ssh.program", "ssh-keygen")):
            value = _setting(argv, key)
            assert value is not None
            assert os.path.isabs(value) or value == fallback
            assert not value.startswith(str(tmp_path))


class TestNoProgramFromTheRepositoryRuns:
    """A planted program in the repository's config must not run during an audit."""

    def _repo_with_fsmonitor(self, tmp_path: Path) -> tuple[Path, Path]:
        marker, hook = tmp_path / "fsmonitor-ran", tmp_path / "hook.sh"
        hook.write_text(f"#!/bin/sh\ntouch {marker}\necho 1\n")
        hook.chmod(0o755)
        repo = _repo(tmp_path)
        subprocess.run(["git", "config", "core.fsmonitor", str(hook)], cwd=repo, check=True, capture_output=True)
        return repo, marker

    def test_a_status_does_not_run_the_repositorys_fsmonitor(self, tmp_path: Path) -> None:
        repo, marker = self._repo_with_fsmonitor(tmp_path)

        assert _is_working_tree_dirty(str(repo)) is False
        assert git_state.has_uncommitted_changes(repo, "README.md") is False
        assert not marker.exists()

        subprocess.run(["git", "status", "--porcelain"], cwd=repo, capture_output=True)  # the hook is live
        if not marker.exists():
            pytest.skip("this git does not run core.fsmonitor on status")
