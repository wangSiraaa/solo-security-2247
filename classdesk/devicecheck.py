"""验机据：用一棵 Git 工作树保留的旧命令核同一台合规设备样件。

A dedicated Git worktree (``.worktrees/legacy-commands``) pins the commit
that introduced the shipped reviewer commands (``bundle-assets/verify.py``
and ``bundle-assets/ww``).  A device check then proves, for one and the same
compliant device sample:

1. 发布包签认 — the device's own ``verify.py`` is byte-identical to the
   preserved old command, and its raw report (manifest signature, file
   hashes, endorsement seals, extra files) is kept verbatim so the original
   meaning of the release-package verification is preserved;
2. 现行词材 — the word lists actually present after any post-install update,
   with ``list_id``/``version``/sha256;
3. 真正能运行的入口 — the entrypoint named by ``classroom.json`` is hashed
   and exercised with real offline lookups (运行据).

The resulting attestation is sealed with the desk's own key and stored under
``<desk_dir>/evidence/``.  The desk's start orders (开始单) require a valid
evidence file.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from reviewdesk.gitutil import git
from reviewdesk.hashing import sha256_file
from reviewdesk.probe import inspect_entrypoint, run_lookup
from reviewdesk.seals import verify_sealed_payload

from . import deskseal
from .journal import utc_now

ROOT = Path(__file__).resolve().parents[1]
LEGACY_WORKTREE = ROOT / ".worktrees" / "legacy-commands"
OLD_COMMANDS = ["bundle-assets/verify.py", "bundle-assets/ww"]
# Device-side copies that must match the preserved old commands byte-for-byte.
DEVICE_COMMANDS = {"bundle-assets/verify.py": "verify.py", "bundle-assets/ww": "ww"}


def legacy_commands_commit(repo_root: str | Path = ROOT) -> str:
    """The commit that first shipped the reviewer commands (usually the root commit)."""
    repo_root = Path(repo_root)
    commits = git("log", "--diff-filter=A", "--format=%H", "--", "bundle-assets/verify.py", cwd=repo_root).splitlines()
    if not commits:
        raise RuntimeError("no commit introduced bundle-assets/verify.py")
    return commits[-1].strip()


def ensure_legacy_worktree(repo_root: str | Path = ROOT, ref: str | None = None) -> Path:
    """Create (or reuse) the worktree that preserves the old verify/lookup commands."""
    repo_root = Path(repo_root)
    commit = ref or legacy_commands_commit(repo_root)
    worktree = repo_root / ".worktrees" / "legacy-commands"
    if worktree.exists():
        head = git("rev-parse", "HEAD", cwd=worktree)
        if head == commit and (worktree / "bundle-assets/verify.py").exists():
            return worktree
        git("worktree", "remove", "--force", str(worktree), cwd=repo_root)
    git("worktree", "prune", cwd=repo_root)
    worktree.parent.mkdir(parents=True, exist_ok=True)
    git("worktree", "add", "--detach", str(worktree), commit, cwd=repo_root)
    return worktree


def _run(cmd: list[str], *, cwd: Path, env_extra: dict[str, str] | None = None) -> dict[str, Any]:
    env = dict(os.environ)
    if env_extra:
        env.update(env_extra)
    proc = subprocess.run(cmd, cwd=cwd, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return {"command": cmd, "returncode": proc.returncode, "stdout": proc.stdout.strip(), "stderr": proc.stderr.strip()}


def _wordlist_files(device_root: Path, classroom: dict[str, Any]) -> list[dict[str, Any]]:
    patterns = classroom.get("wordlist_globs") or ["wordlists/*.json"]
    files: list[dict[str, Any]] = []
    seen: set[str] = set()
    for pattern in patterns:
        for path in sorted(device_root.glob(pattern)):
            rel = path.relative_to(device_root).as_posix()
            if rel in seen or not path.is_file():
                continue
            seen.add(rel)
            payload = json.loads(path.read_text(encoding="utf-8"))
            files.append(
                {
                    "path": rel,
                    "sha256": sha256_file(path),
                    "list_id": payload.get("list_id"),
                    "version": str(payload.get("version")),
                    "format": payload.get("format"),
                }
            )
    return files


def verify_device(
    device_id: str,
    device_root: str | Path,
    desk_dir: str | Path,
    *,
    repo_root: str | Path = ROOT,
    probes: list[str] | None = None,
    expected: dict[str, str] | None = None,
    delivery_receipt: str | Path | None = None,
    release_archive: str | Path | None = None,
    checked_at: str | None = None,
) -> dict[str, Any]:
    """Produce a sealed 验机据 for one compliant device sample."""
    repo_root = Path(repo_root)
    device_root = Path(device_root).resolve()
    desk_dir = Path(desk_dir)
    probes = probes or ["1001", "1002", "1003"]
    expected = expected or {}
    worktree = ensure_legacy_worktree(repo_root)

    # 1) The device's verify/lookup commands must be the preserved old commands.
    command_checks = []
    for old_rel in OLD_COMMANDS:
        old_path = worktree / old_rel
        device_path = device_root / DEVICE_COMMANDS[old_rel]
        old_hash = sha256_file(old_path)
        device_hash = sha256_file(device_path) if device_path.exists() else None
        command_checks.append(
            {
                "preserved_command": old_rel,
                "worktree_sha256": old_hash,
                "device_command": DEVICE_COMMANDS[old_rel],
                "device_sha256": device_hash,
                "byte_identical": device_hash == old_hash,
            }
        )
    commands_match = all(c["byte_identical"] for c in command_checks)

    # 2) 发布包签认：run the device's own (== preserved old) verify.py and keep
    #    its report verbatim, extras included, so the original semantics of the
    #    release-package verification survive (extras do not fail provenance).
    verify_run = _run([sys.executable, "verify.py"], cwd=device_root)
    try:
        verify_report = json.loads(verify_run["stdout"])
    except json.JSONDecodeError:
        verify_report = None
    bundle_verify = {
        "command": "python3 verify.py  (device copy proven byte-identical to the preserved old command)",
        "returncode": verify_run["returncode"],
        "ok": bool(verify_report and verify_report.get("ok")) and verify_run["returncode"] == 0,
        "report_verbatim": verify_report,
        "raw_stdout": verify_run["stdout"],
        "semantics_preserved": "清单签名+文件哈希+背书签名决定 ok；清单外文件（如安装后更新的词表）只列入 extra_files_not_in_manifest，不影响来源校验。",
    }

    # 3) 现行词材：what the device actually loads now.
    wordlists_run = _run(
        [sys.executable, "-m", "mojiao.cli", "--bundle-root", str(device_root), "wordlists"],
        cwd=device_root,
        env_extra={"PYTHONPATH": str(device_root) + os.pathsep + os.environ.get("PYTHONPATH", "")},
    )
    classroom = json.loads((device_root / "classroom.json").read_text(encoding="utf-8"))
    current_wordlists = {
        "command": "./ww wordlists",
        "raw_stdout": wordlists_run["stdout"],
        "returncode": wordlists_run["returncode"],
        "files": _wordlist_files(device_root, classroom),
    }

    # 4) 真正能运行的入口：hash the called module and run real offline lookups.
    entrypoint_spec = classroom.get("entrypoint")
    inspection = inspect_entrypoint(device_root, entrypoint_spec)
    probe_results = []
    for word_id in probes:
        run = run_lookup(device_root, word_id, mode="old-id")
        parsed = run.get("json") or {}
        probe_results.append(
            {
                "word_id": word_id,
                "returncode": run["returncode"],
                "status": parsed.get("status"),
                "canonical": parsed.get("canonical"),
                "dictionary_version": parsed.get("dictionary_version"),
                "source_list": parsed.get("source_list"),
                "expected_canonical": expected.get(word_id),
                "pass": run["returncode"] == 0
                and parsed.get("status") == "ok"
                and (word_id not in expected or parsed.get("canonical") == expected[word_id]),
            }
        )
    runnable_entrypoint = {
        "spec": entrypoint_spec,
        "inspection": inspection,
        "probes": probe_results,
    }

    # 5) Optional provenance cross-check: installed copy ↔ release archive ↔
    #    the sealed delivery receipt (publisher domain, verify-only).
    provenance: dict[str, Any] = {}
    if release_archive is not None:
        archive = Path(release_archive)
        provenance["release_archive"] = {"path": str(archive), "sha256": sha256_file(archive)} if archive.exists() else {"path": str(archive), "missing": True}
    if delivery_receipt is not None:
        receipt = json.loads(Path(delivery_receipt).read_text(encoding="utf-8"))
        seal_check = verify_sealed_payload(receipt)
        provenance["delivery_receipt"] = {
            "path": str(delivery_receipt),
            "receipt_id": receipt.get("receipt_id"),
            "publisher_seal_ok": seal_check.get("ok"),
            "receipt_archive_sha256": receipt.get("archive_sha256"),
            "archive_matches_receipt": bool(provenance.get("release_archive"))
            and provenance["release_archive"].get("sha256") == receipt.get("archive_sha256"),
        }

    ok = (
        commands_match
        and bundle_verify["ok"]
        and bool(inspection.get("ok"))
        and all(p["pass"] for p in probe_results)
        and all(p.get("status") == "ok" for p in probe_results)
    )
    stamp = re.sub(r"[^0-9A-Za-z]+", "", checked_at or utc_now())
    evidence = {
        "evidence_id": f"DEVCHK-{device_id}-{stamp}",
        "kind": "class-desk-device-evidence",
        "device_id": device_id,
        "device_root": str(device_root),
        "checked_at": checked_at or utc_now(),
        "legacy_commands": {
            "worktree": str(worktree),
            "commit": git("rev-parse", "HEAD", cwd=worktree),
            "note": "该工作树保留旧的验包及查词命令；设备内命令须与其逐字节一致。",
            "commands": command_checks,
        },
        "bundle_verify": bundle_verify,
        "current_wordlists": current_wordlists,
        "runnable_entrypoint": runnable_entrypoint,
        "provenance": provenance,
        "ok": ok,
    }
    sealed = deskseal.seal(desk_dir, evidence)
    evidence_dir = desk_dir / "evidence"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    path = evidence_dir / f"{device_id}.json"
    path.write_text(json.dumps(sealed, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return sealed
