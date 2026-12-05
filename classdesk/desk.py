"""课务台核心：班号、设备可用时间、已提交题目、本人改约。

Design rules implemented here (all facts live in the desk's own journal):

* 断点读取 — a (new) device never trusts local caches; the resume breakpoint
  is always derived from the desk journal's *confirmed* submissions.
* 课堂事实 — a submission is classroom fact only after a confirmation event
  recorded inside an open session (开始单).  A tentative answer (e.g. sent
  during a brief reconnection without classroom acknowledgement) does not
  advance the breakpoint until explicitly confirmed in-session.
* 预排 ≠ 已提交 — the lesson plan is a schedule; plan entries become
  submissions only through real submit events.
* 换机 — a normal swap moves the class to a legitimate spare (valid 验机据,
  active usage right, open window) and revokes the old device's usage right
  for that classroom; after continuation only the new device's right stands.
* 教学来源 — a device's teaching source may only be switched to 已签词材
  (covered by the signed release manifest or by a sealed update record).
  Switching sources never issues a start order; returning to the original
  material revokes the classroom's usage right of the device and issues no
  start order either.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from reviewdesk.hashing import sha256_file
from reviewdesk.probe import run_lookup
from reviewdesk.seals import verify_sealed_payload

from . import deskseal
from .journal import Journal

ROOT = Path(__file__).resolve().parents[1]


class DeskError(Exception):
    """Unknown entity or corrupted desk state."""


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts)


def _within(at: str, windows: list[list[str]]) -> bool:
    moment = _parse(at)
    return any(_parse(start) <= moment <= _parse(end) for start, end in windows)


def _norm(text: Any) -> str:
    return "".join(str(text or "").split())


class ClassDesk:
    def __init__(self, desk_dir: str | Path, *, repo_root: str | Path = ROOT):
        self.desk_dir = Path(desk_dir)
        self.repo_root = Path(repo_root)
        self.desk_dir.mkdir(parents=True, exist_ok=True)
        deskseal.ensure_keypair(self.desk_dir)
        self.journal = Journal(self.desk_dir / "journal.jsonl")
        self.state_path = self.desk_dir / "state.json"
        if self.state_path.exists():
            self.state = json.loads(self.state_path.read_text(encoding="utf-8"))
        else:
            self.state = {"classrooms": {}, "devices": {}, "classes": {}}

    # ------------------------------------------------------------------ utils
    def _save(self) -> None:
        self.state_path.write_text(
            json.dumps(self.state, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )

    def _event(self, kind: str, payload: dict[str, Any], at: str | None) -> dict[str, Any]:
        record = self.journal.append(kind, payload, at=at)
        self._save()
        return record

    def _class(self, class_id: str) -> dict[str, Any]:
        try:
            return self.state["classes"][class_id]
        except KeyError:
            raise DeskError(f"unknown class {class_id}") from None

    def _device(self, device_id: str) -> dict[str, Any]:
        try:
            return self.state["devices"][device_id]
        except KeyError:
            raise DeskError(f"unknown device {device_id}") from None

    def _device_root(self, device: dict[str, Any]) -> Path:
        root = Path(device["root"])
        return root if root.is_absolute() else self.repo_root / root

    # ------------------------------------------------------------ registration
    def register_classroom(self, classroom_id: str, display_name: str = "", *, at: str | None = None) -> dict[str, Any]:
        self.state["classrooms"][classroom_id] = {"classroom_id": classroom_id, "display_name": display_name}
        self._event("classroom_registered", {"classroom_id": classroom_id, "display_name": display_name}, at)
        return self.state["classrooms"][classroom_id]

    def register_device(
        self,
        device_id: str,
        *,
        root: str,
        role: str,
        generations: list[str],
        windows: list[list[str]],
        teaching_source: str,
        at: str | None = None,
    ) -> dict[str, Any]:
        device = {
            "device_id": device_id,
            "root": root,
            "role": role,
            "generations": generations,
            "windows": windows,
            "teaching_source": teaching_source,
            "original_source": teaching_source,
            "evidence_path": None,
            "evidence_id": None,
            "usage_rights": {},
            "occupied_by": None,
        }
        self.state["devices"][device_id] = device
        self._event(
            "device_registered",
            {k: device[k] for k in ("device_id", "root", "role", "generations", "windows", "teaching_source")},
            at,
        )
        return device

    def attach_evidence(self, device_id: str, evidence_path: str | Path, *, at: str | None = None) -> dict[str, Any]:
        device = self._device(device_id)
        sealed = json.loads(Path(evidence_path).read_text(encoding="utf-8"))
        check = deskseal.verify(self.desk_dir, sealed)
        if not check.get("ok"):
            raise DeskError(f"evidence seal invalid for {device_id}: {check}")
        if sealed.get("device_id") != device_id:
            raise DeskError(f"evidence device mismatch: {sealed.get('device_id')} != {device_id}")
        if not sealed.get("ok"):
            raise DeskError(f"evidence for {device_id} reports a non-compliant device")
        device["evidence_path"] = str(evidence_path)
        device["evidence_id"] = sealed.get("evidence_id")
        self._event(
            "evidence_attached",
            {"device_id": device_id, "evidence_id": sealed.get("evidence_id"), "evidence_path": str(evidence_path)},
            at,
        )
        return sealed

    def _evidence_valid(self, device: dict[str, Any]) -> dict[str, Any]:
        path = device.get("evidence_path")
        if not path or not Path(path).exists():
            return {"ok": False, "reason": "no_evidence"}
        sealed = json.loads(Path(path).read_text(encoding="utf-8"))
        check = deskseal.verify(self.desk_dir, sealed)
        if not check.get("ok"):
            return {"ok": False, "reason": "seal_invalid"}
        if sealed.get("device_id") != device["device_id"]:
            return {"ok": False, "reason": "device_mismatch"}
        if not sealed.get("ok"):
            return {"ok": False, "reason": "device_not_compliant"}
        return {"ok": True, "evidence": sealed}

    def grant_usage(self, device_id: str, classroom_id: str, *, at: str | None = None) -> None:
        device = self._device(device_id)
        device["usage_rights"][classroom_id] = "active"
        self._event("usage_granted", {"device_id": device_id, "classroom_id": classroom_id}, at)

    def revoke_usage(self, device_id: str, classroom_id: str, *, reason: str, at: str | None = None) -> None:
        device = self._device(device_id)
        device["usage_rights"][classroom_id] = "revoked"
        self._event("usage_revoked", {"device_id": device_id, "classroom_id": classroom_id, "reason": reason}, at)

    def register_class(
        self,
        class_id: str,
        *,
        student_id: str,
        classroom_id: str,
        plan: list[str],
        windows: list[list[str]],
        device_id: str,
        agreements: dict[str, bool] | None = None,
        at: str | None = None,
    ) -> dict[str, Any]:
        klass = {
            "class_id": class_id,
            "student_id": student_id,
            "classroom_id": classroom_id,
            "kind": "follow-reading",
            "plan": list(plan),
            "windows": [list(w) for w in windows],
            "device_id": device_id,
            "agreements": agreements
            or {"swap_continue": True, "close_in_place": True, "reschedulable": True},
            "session": None,
            "closed": False,
            "close_reason": None,
        }
        self.state["classes"][class_id] = klass
        self._event(
            "class_registered",
            {k: klass[k] for k in ("class_id", "student_id", "classroom_id", "plan", "windows", "device_id", "agreements")},
            at,
        )
        return klass

    # ------------------------------------------------------------- submissions
    def submissions(self, class_id: str) -> list[dict[str, Any]]:
        """All submission events for the class, in journal order (any state)."""
        self._class(class_id)
        subs: dict[str, dict[str, Any]] = {}
        order: list[str] = []
        for record in self.journal.records():
            payload = record["payload"]
            if payload.get("class_id") != class_id:
                continue
            if record["kind"] == "submission_recorded":
                subs[payload["submission_id"]] = dict(payload)
                order.append(payload["submission_id"])
            elif record["kind"] == "submission_confirmed" and payload["submission_id"] in subs:
                subs[payload["submission_id"]]["state"] = "confirmed"
                subs[payload["submission_id"]]["classroom_fact"] = True
                subs[payload["submission_id"]]["grading"] = payload["grading"]
                subs[payload["submission_id"]]["confirmed_by"] = payload.get("by")
                subs[payload["submission_id"]]["confirmed_at"] = record["at"]
            elif record["kind"] == "submission_discarded" and payload["submission_id"] in subs:
                subs[payload["submission_id"]]["state"] = "discarded"
                subs[payload["submission_id"]]["classroom_fact"] = False
        return [subs[sid] for sid in order]

    def breakpoint(self, class_id: str) -> dict[str, Any]:
        """断点：only confirmed submissions (课堂事实) advance the resume point."""
        klass = self._class(class_id)
        plan = klass["plan"]
        confirmed = [s["question_id"] for s in self.submissions(class_id) if s["state"] == "confirmed"]
        done = 0
        for question_id in confirmed:
            if done < len(plan) and plan[done] == question_id:
                done += 1
        next_question = plan[done] if done < len(plan) else None
        return {
            "class_id": class_id,
            "confirmed_question_ids": confirmed,
            "last_confirmed": confirmed[-1] if confirmed else None,
            "next_question": next_question,
            "remaining": plan[done:],
            "source": "desk-journal-confirmed-submissions",
        }

    def _next_submission_id(self, class_id: str) -> str:
        return f"{class_id}-SUB-{len(self.submissions(class_id)) + 1:03d}"

    def _grade(self, device: dict[str, Any], question_id: str, answer: str, source_rel: str) -> dict[str, Any]:
        """实际评阅：look the question up on the device's teaching source."""
        root = self._device_root(device)
        run = run_lookup(root, question_id, mode="old-id", wordlists=[source_rel])
        parsed = run.get("json") or {}
        expected = parsed.get("canonical")
        resolvable = parsed.get("status") == "ok"
        if not resolvable:
            verdict = "ungradable"
        else:
            verdict = "correct" if _norm(answer) == _norm(expected) else "incorrect"
        return {
            "question_id": question_id,
            "answer": answer,
            "expected_canonical": expected,
            "verdict": verdict,
            "lookup_status": parsed.get("status"),
            "device_id": device["device_id"],
            "teaching_source": source_rel,
            "source_list": parsed.get("source_list"),
            "dictionary_version": parsed.get("dictionary_version"),
        }

    # ---------------------------------------------------------------- sessions
    def open_session(self, class_id: str, device_id: str, at: str) -> dict[str, Any]:
        """开一节跟读课：all gates must pass, otherwise no 开始单 is issued."""
        klass = self._class(class_id)
        device = self._device(device_id)
        reasons: list[str] = []
        if klass["closed"]:
            reasons.append("class_closed")
        if klass["session"]:
            reasons.append("session_already_open")
        if klass.get("device_id") != device_id:
            reasons.append("class_not_assigned_to_device")
        if not _within(at, klass["windows"]):
            reasons.append("outside_class_window")
        evidence = self._evidence_valid(device)
        if not evidence["ok"]:
            reasons.append(f"device_evidence_invalid:{evidence['reason']}")
        if device["usage_rights"].get(klass["classroom_id"]) != "active":
            reasons.append("usage_right_revoked_or_missing")
        if not _within(at, device["windows"]):
            reasons.append("outside_device_window")
        if device["occupied_by"] not in (None, class_id):
            reasons.append(f"device_occupied_by:{device['occupied_by']}")
        if reasons:
            self._event(
                "start_order_refused",
                {"class_id": class_id, "device_id": device_id, "reasons": reasons},
                at,
            )
            return {"ok": False, "reasons": reasons, "start_order": None}

        bp = self.breakpoint(class_id)
        ev = evidence["evidence"]
        order = {
            "order_id": f"SO-{sum(1 for r in self.journal.records() if r['kind'] == 'start_order_issued') + 1:04d}",
            "class_id": class_id,
            "device_id": device_id,
            "opened_at": at,
            "resume_from": bp,
            "teaching_source": device["teaching_source"],
            "evidence_id": device.get("evidence_id"),
            "wordlist_versions": [
                {"list_id": f["list_id"], "version": f["version"], "path": f["path"]}
                for f in ev["current_wordlists"]["files"]
            ],
        }
        klass["session"] = {"order_id": order["order_id"], "device_id": device_id, "opened_at": at}
        device["occupied_by"] = class_id
        self._event("start_order_issued", order, at)
        return {"ok": True, "start_order": order}

    def close_session(self, class_id: str, at: str, *, reason: str = "window_end") -> dict[str, Any]:
        klass = self._class(class_id)
        session = klass["session"]
        if not session:
            raise DeskError(f"class {class_id} has no open session")
        device = self._device(session["device_id"])
        if device["occupied_by"] == class_id:
            device["occupied_by"] = None
        klass["session"] = None
        self._event(
            "session_closed",
            {"class_id": class_id, "device_id": session["device_id"], "order_id": session["order_id"], "reason": reason},
            at,
        )
        return session

    def submit_answer(
        self,
        class_id: str,
        question_id: str,
        answer: str,
        device_id: str,
        at: str,
        *,
        confirmed: bool = True,
        by: str | None = None,
    ) -> dict[str, Any]:
        klass = self._class(class_id)
        device = self._device(device_id)
        if klass["closed"]:
            return {"ok": False, "reasons": ["class_closed"]}
        if question_id not in klass["plan"]:
            return {"ok": False, "reasons": ["question_not_in_plan"]}
        bp = self.breakpoint(class_id)
        submission_id = self._next_submission_id(class_id)
        base = {
            "submission_id": submission_id,
            "class_id": class_id,
            "question_id": question_id,
            "answer": answer,
            "device_id": device_id,
            "teaching_source": device["teaching_source"],
            "submitted_at": at,
            "by": by or klass["student_id"],
        }
        if confirmed:
            session = klass["session"]
            if not session or session["device_id"] != device_id:
                self._event(
                    "submission_refused",
                    {**base, "reasons": ["no_open_session_on_device"]},
                    at,
                )
                return {"ok": False, "reasons": ["no_open_session_on_device"]}
            if question_id != bp["next_question"]:
                self._event(
                    "submission_refused",
                    {**base, "reasons": ["not_the_real_next_question"], "expected_next": bp["next_question"]},
                    at,
                )
                return {"ok": False, "reasons": ["not_the_real_next_question"], "expected_next": bp["next_question"]}
            grading = self._grade(device, question_id, answer, device["teaching_source"])
            submission = {**base, "state": "confirmed", "classroom_fact": True, "grading": grading}
            self._event("submission_recorded", submission, at)
            return {"ok": True, "submission": submission}
        # 未确认答：device-side attempt without classroom acknowledgement.
        submission = {
            **base,
            "state": "tentative",
            "classroom_fact": False,
            "grading": None,
            "note": "no start order was active; not a classroom fact unless confirmed in-session",
        }
        self._event("submission_recorded", submission, at)
        return {"ok": True, "submission": submission}

    def confirm_submission(self, class_id: str, submission_id: str, *, by: str, at: str) -> dict[str, Any]:
        """歧义确认：a tentative answer becomes 课堂事实 only inside an open session."""
        klass = self._class(class_id)
        pending = {s["submission_id"]: s for s in self.submissions(class_id)}
        submission = pending.get(submission_id)
        if submission is None:
            raise DeskError(f"unknown submission {submission_id}")
        if submission["state"] != "tentative":
            return {"ok": False, "reasons": [f"not_tentative:{submission['state']}"]}
        if not klass["session"]:
            self._event(
                "confirmation_refused",
                {"class_id": class_id, "submission_id": submission_id, "reasons": ["no_open_session"]},
                at,
            )
            return {"ok": False, "reasons": ["no_open_session"]}
        bp = self.breakpoint(class_id)
        if submission["question_id"] != bp["next_question"]:
            return {"ok": False, "reasons": ["not_the_pending_question"], "expected_next": bp["next_question"]}
        device = self._device(submission["device_id"])
        grading = self._grade(device, submission["question_id"], submission["answer"], submission["teaching_source"])
        self._event(
            "submission_confirmed",
            {
                "class_id": class_id,
                "submission_id": submission_id,
                "by": by,
                "grading": grading,
                "confirmed_in_order": klass["session"]["order_id"],
            },
            at,
        )
        return {"ok": True, "grading": grading}

    def discard_submission(self, class_id: str, submission_id: str, *, by: str, reason: str, at: str) -> dict[str, Any]:
        self._class(class_id)
        pending = {s["submission_id"]: s for s in self.submissions(class_id)}
        submission = pending.get(submission_id)
        if submission is None:
            raise DeskError(f"unknown submission {submission_id}")
        if submission["state"] != "tentative":
            return {"ok": False, "reasons": [f"not_tentative:{submission['state']}"]}
        self._event(
            "submission_discarded",
            {"class_id": class_id, "submission_id": submission_id, "by": by, "reason": reason},
            at,
        )
        return {"ok": True}

    # ------------------------------------------------------------------- swap
    def swap_device(self, class_id: str, new_device_id: str, at: str, *, strategy: str = "swap-continue") -> dict[str, Any]:
        """普通换机：move the class to a legitimate spare; old rights lapse."""
        klass = self._class(class_id)
        new_device = self._device(new_device_id)
        old_device_id = klass.get("device_id")
        reasons: list[str] = []
        if klass["closed"]:
            reasons.append("class_closed")
        if strategy == "swap-continue" and not klass["agreements"].get("swap_continue"):
            reasons.append("strategy_not_agreed")
        evidence = self._evidence_valid(new_device)
        if not evidence["ok"]:
            reasons.append(f"device_evidence_invalid:{evidence['reason']}")
        if new_device["usage_rights"].get(klass["classroom_id"]) != "active":
            reasons.append("usage_right_revoked_or_missing")
        if not _within(at, klass["windows"]):
            reasons.append("outside_class_window")
        if not _within(at, new_device["windows"]):
            reasons.append("outside_device_window")
        if new_device["occupied_by"] not in (None, class_id):
            reasons.append(f"device_occupied_by:{new_device['occupied_by']}")
        if reasons:
            self._event(
                "swap_refused",
                {"class_id": class_id, "new_device_id": new_device_id, "reasons": reasons},
                at,
            )
            return {"ok": False, "reasons": reasons}
        if klass["session"]:
            self.close_session(class_id, at, reason="superseded_by_swap")
        klass["device_id"] = new_device_id
        if old_device_id and old_device_id != new_device_id:
            # 续上后旧权限失效：the old device keeps no usage right for this classroom.
            self.revoke_usage(old_device_id, klass["classroom_id"], reason=f"superseded_by_swap_to:{new_device_id}", at=at)
        breakpoint = self.breakpoint(class_id)
        self._event(
            "device_swapped",
            {
                "class_id": class_id,
                "from_device": old_device_id,
                "to_device": new_device_id,
                "strategy": strategy,
                "breakpoint_read_from": breakpoint["source"],
                "breakpoint": breakpoint,
            },
            at,
        )
        return {"ok": True, "breakpoint": breakpoint}

    # --------------------------------------------------------- teaching source
    def _proof_ok(self, device: dict[str, Any], path: Path, rel: str, proof: dict[str, Any]) -> dict[str, Any]:
        actual = sha256_file(path)
        if proof.get("kind") == "manifest":
            evidence = self._evidence_valid(device)
            manifest_path = self._device_root(device) / "MANIFEST.json"
            if not evidence["ok"] or not manifest_path.exists():
                return {"ok": False, "reason": "no_valid_evidence_or_manifest"}
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            expected = (manifest.get("files") or {}).get(rel)
            manifest_sig_ok = bool(
                ((evidence["evidence"].get("bundle_verify") or {}).get("report_verbatim") or {}).get("manifest_signature_ok")
            )
            ok = bool(manifest_sig_ok and expected and expected == actual)
            return {"ok": ok, "kind": "manifest", "expected": expected, "actual": actual, "manifest_signature_ok": manifest_sig_ok}
        if proof.get("kind") == "sealed-update":
            record = json.loads(Path(proof["record"]).read_text(encoding="utf-8"))
            seal_check = verify_sealed_payload(record)
            ok = bool(seal_check.get("ok") and record.get("sha256") == actual)
            return {
                "ok": ok,
                "kind": "sealed-update",
                "update_id": record.get("update_id"),
                "publisher_seal_ok": seal_check.get("ok"),
                "record_sha256": record.get("sha256"),
                "actual": actual,
            }
        return {"ok": False, "reason": f"unknown_proof_kind:{proof.get('kind')}"}

    def change_teaching_source(self, device_id: str, wordlist_rel: str, *, proof: dict[str, Any], at: str) -> dict[str, Any]:
        """只改教学来源到另一份已签词材；never issues a start order."""
        device = self._device(device_id)
        root = self._device_root(device)
        path = root / wordlist_rel
        if not path.exists():
            return {"ok": False, "reasons": ["wordlist_missing_on_device"]}
        check = self._proof_ok(device, path, wordlist_rel, proof)
        if not check.get("ok"):
            self._event(
                "teaching_source_refused",
                {"device_id": device_id, "wordlist": wordlist_rel, "proof_check": check},
                at,
            )
            return {"ok": False, "reasons": ["unsigned_or_unproven_material"], "proof_check": check}
        previous = device["teaching_source"]
        device["teaching_source"] = wordlist_rel
        self._event(
            "teaching_source_changed",
            {
                "device_id": device_id,
                "from": previous,
                "to": wordlist_rel,
                "proof_check": check,
                "start_order_issued": False,
            },
            at,
        )
        return {"ok": True, "proof_check": check}

    def restore_original_source(self, device_id: str, classroom_id: str, *, at: str) -> dict[str, Any]:
        """回到原材料：仅停用该课室对该设备的使用权，不发出实际开始单。"""
        device = self._device(device_id)
        previous = device["teaching_source"]
        device["teaching_source"] = device["original_source"]
        device["usage_rights"][classroom_id] = "revoked"
        self._event(
            "teaching_source_restored",
            {
                "device_id": device_id,
                "classroom_id": classroom_id,
                "from": previous,
                "to": device["original_source"],
                "usage_right": "revoked",
                "start_order_issued": False,
            },
            at,
        )
        return {"ok": True, "teaching_source": device["original_source"], "usage_right": "revoked"}

    def compare_continuation(
        self,
        class_id: str,
        device_id: str,
        *,
        at: str | None = None,
        extra_probes: list[str] | None = None,
    ) -> dict[str, Any]:
        """比较同一班在当前教学来源下能否续题。"""
        klass = self._class(class_id)
        device = self._device(device_id)
        root = self._device_root(device)
        source = device["teaching_source"]
        bp = self.breakpoint(class_id)
        results = {}
        for question_id in bp["remaining"]:
            run = run_lookup(root, question_id, mode="old-id", wordlists=[source])
            parsed = run.get("json") or {}
            results[question_id] = {"status": parsed.get("status"), "canonical": parsed.get("canonical")}
        probes = {}
        for probe in extra_probes or []:
            run = run_lookup(root, probe, mode="old-id", wordlists=[source])
            parsed = run.get("json") or {}
            probes[probe] = {"status": parsed.get("status"), "canonical": parsed.get("canonical")}
        comparison = {
            "class_id": class_id,
            "device_id": device_id,
            "teaching_source": source,
            "remaining": bp["remaining"],
            "results": results,
            "can_continue": all(r["status"] == "ok" for r in results.values()),
            "boundary_probes": probes,
        }
        self._event("continuation_compared", comparison, at)
        return comparison

    # -------------------------------------------------------------- scheduling
    def reschedule(self, class_id: str, new_windows: list[list[str]], *, by: str, at: str) -> dict[str, Any]:
        """本人改约：only the student themselves may move their class."""
        klass = self._class(class_id)
        if by != klass["student_id"]:
            self._event(
                "reschedule_refused",
                {"class_id": class_id, "by": by, "reasons": ["only_student_may_reschedule"]},
                at,
            )
            return {"ok": False, "reasons": ["only_student_may_reschedule"]}
        if not klass["agreements"].get("reschedulable"):
            return {"ok": False, "reasons": ["not_reschedulable"]}
        old_windows = klass["windows"]
        klass["windows"] = [list(w) for w in new_windows]
        self._event(
            "rescheduled",
            {"class_id": class_id, "by": by, "old_windows": old_windows, "new_windows": klass["windows"]},
            at,
        )
        return {"ok": True, "windows": klass["windows"]}

    def choose_consistent_strategy(self, class_ids: list[str], strategy: str, *, at: str, rationale: str = "") -> dict[str, Any]:
        """选一致的换机策略：one decision event covering every waiting class."""
        key = "swap_continue" if strategy == "swap-continue" else "close_in_place"
        refused = [cid for cid in class_ids if not self._class(cid)["agreements"].get(key)]
        if refused:
            return {"ok": False, "reasons": ["strategy_not_agreed_by_all"], "refused": refused}
        self._event(
            "strategy_decided",
            {"class_ids": list(class_ids), "strategy": strategy, "consistent": True, "rationale": rationale},
            at,
        )
        return {"ok": True, "strategy": strategy, "class_ids": list(class_ids)}

    def close_class(self, class_id: str, at: str, *, reason: str) -> None:
        klass = self._class(class_id)
        if klass["session"]:
            self.close_session(class_id, at, reason="class_closing")
        klass["closed"] = True
        klass["close_reason"] = reason
        self._event("class_closed", {"class_id": class_id, "reason": reason}, at)

    # ----------------------------------------------------------------- queries
    def class_status(self, class_id: str) -> dict[str, Any]:
        klass = self._class(class_id)
        subs = self.submissions(class_id)
        return {
            "class_id": class_id,
            "student_id": klass["student_id"],
            "classroom_id": klass["classroom_id"],
            "plan": klass["plan"],
            "windows": klass["windows"],
            "device_id": klass["device_id"],
            "closed": klass["closed"],
            "close_reason": klass["close_reason"],
            "in_session": bool(klass["session"]),
            "breakpoint": self.breakpoint(class_id),
            "submissions": [
                {
                    "submission_id": s["submission_id"],
                    "question_id": s["question_id"],
                    "state": s["state"],
                    "classroom_fact": s["classroom_fact"],
                    "device_id": s["device_id"],
                    "verdict": (s.get("grading") or {}).get("verdict"),
                }
                for s in subs
            ],
            "note": "plan 是预排；只有 state=confirmed 的提交才是课堂事实。",
        }

    def device_status(self, device_id: str) -> dict[str, Any]:
        """查设备和版本：device identity, evidence-backed versions, rights, occupant."""
        device = self._device(device_id)
        evidence = self._evidence_valid(device)
        versions = []
        entrypoint = None
        bundle_ok = None
        extras: list[str] = []
        if evidence["ok"]:
            ev = evidence["evidence"]
            versions = [
                {"list_id": f["list_id"], "version": f["version"], "path": f["path"], "sha256": f["sha256"]}
                for f in ev["current_wordlists"]["files"]
            ]
            entrypoint = ev["runnable_entrypoint"]["spec"]
            bundle_ok = ev["bundle_verify"]["ok"]
            extras = (ev["bundle_verify"].get("report_verbatim") or {}).get("extra_files_not_in_manifest", [])
        return {
            "device_id": device_id,
            "role": device["role"],
            "generations": device["generations"],
            "teaching_source": device["teaching_source"],
            "original_source": device["original_source"],
            "evidence_id": device.get("evidence_id"),
            "evidence_valid": evidence["ok"],
            "bundle_verify_ok": bundle_ok,
            "installed_wordlists": versions,
            "extra_files_not_in_manifest": extras,
            "entrypoint": entrypoint,
            "usage_rights": device["usage_rights"],
            "occupied_by": device["occupied_by"],
            "windows": device["windows"],
        }

    def occupation_timeline(self) -> list[dict[str, Any]]:
        """谁占了备机：occupy/release intervals per device, from the journal."""
        intervals: list[dict[str, Any]] = []
        open_by_class: dict[str, dict[str, Any]] = {}
        for record in self.journal.records():
            payload = record["payload"]
            if record["kind"] == "start_order_issued":
                open_by_class[payload["class_id"]] = {
                    "device_id": payload["device_id"],
                    "class_id": payload["class_id"],
                    "order_id": payload["order_id"],
                    "occupied_from": record["at"],
                    "occupied_until": None,
                }
            elif record["kind"] == "session_closed":
                current = open_by_class.pop(payload["class_id"], None)
                if current:
                    current["occupied_until"] = record["at"]
                    current["close_reason"] = payload.get("reason")
                    intervals.append(current)
        for current in open_by_class.values():
            intervals.append(current)
        return sorted(intervals, key=lambda i: (i["occupied_from"], i["device_id"]))

    def verify_journal(self) -> dict[str, Any]:
        return self.journal.verify()
