"""跟读课换机续课演练：借来的备机、两次短暂接入与最后一答的歧义。

故事线（全部为虚构、离线运行）：

* 原机 ``original-01``（``dist/qianzi-school-1.0.0``）只能跑旧语料；
  借来的备机 ``spare-01``（``classrooms/xian-ge-room-01``）包签仍能验、
  安装后独立更新过词表（2.2.0），能进两代环境。
* 设备上午有两次可能的短暂接入：第一场（08:00–08:10）学生在原机交了
  一题并得到课堂确认；08:12–08:14 原机又短暂在线，换机前后可能又交了
  一份不一定收到课堂确认的新答（歧义答）。
* 第二场（08:35–08:50）给合法备机跑普通换机：断点从课务台账本读取，
  歧义答在课内确认后才成为课堂事实，同场安排真的下一题并实际评阅。
* 同场（09:00–09:20）两个等待的班按一致策略换机续进度。
* 随后只做教学来源实验：把备机来源改到另一份已签词材（2.2.0 独立更新，
  有签封记录）比较同一班能否续题；回到原材料仅停用该课室对备机的使用权，
  不发出实际开始单。学生本人改约剩余题目。
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from . import devicecheck
from .desk import ClassDesk

ROOT = Path(__file__).resolve().parents[1]
DESK_DIR = ROOT / "class-desk"
CLASSROOM_ID = "XIAN-GE-ROOM-01"
LEGACY_SOURCE = "wordlists/school-promised-legacy-1.4.0.json"
MODERN_SOURCE = "wordlists/school-promised-modern-2.2.0.json"
UPDATE_RECORD = ROOT / "review-desk" / "reports" / "wordlist-update-220.json"
DELIVERY_RECEIPT = ROOT / "review-desk" / "reports" / "school-delivery-receipt.json"
RELEASE_ARCHIVE = ROOT / "dist" / "qianzi-school-1.0.0.tar.gz"

# 时间线（虚构，UTC+8 上午）
W1 = ["2026-12-05T08:00:00+08:00", "2026-12-05T08:10:00+08:00"]   # 第一场
W1B = ["2026-12-05T08:12:00+08:00", "2026-12-05T08:14:00+08:00"]  # 第二次短暂接入
W2 = ["2026-12-05T08:35:00+08:00", "2026-12-05T08:50:00+08:00"]   # 换机场
W3 = ["2026-12-05T09:00:00+08:00", "2026-12-05T09:20:00+08:00"]   # 同场续课
YESTERDAY_A = ["2026-12-04T08:00:00+08:00", "2026-12-04T08:10:00+08:00"]
YESTERDAY_B = ["2026-12-04T08:20:00+08:00", "2026-12-04T08:30:00+08:00"]
TOMORROW = ["2026-12-06T08:00:00+08:00", "2026-12-06T08:10:00+08:00"]


def _reset(desk_dir: Path) -> None:
    if desk_dir.exists():
        shutil.rmtree(desk_dir)
    desk_dir.mkdir(parents=True)


def run_demo(desk_dir: str | Path = DESK_DIR, *, repo_root: str | Path = ROOT) -> dict[str, Any]:
    repo_root = Path(repo_root)
    desk_dir = Path(desk_dir)
    _reset(desk_dir)
    checks: dict[str, bool] = {}

    # ---------------------------------------------------------------- 验机
    # 用一棵 Git 工作树保留旧的验包及查词命令，取同一个合规设备样件核三项。
    evidence = {}
    evidence["original-01"] = devicecheck.verify_device(
        "original-01",
        repo_root / "dist" / "qianzi-school-1.0.0",
        desk_dir,
        repo_root=repo_root,
        probes=["1001", "1002", "1003"],
        expected={"1001": "安装", "1002": "图像", "1003": "订正"},
        release_archive=RELEASE_ARCHIVE,
        checked_at="2026-12-05T07:50:00+08:00",
    )
    evidence["spare-01"] = devicecheck.verify_device(
        "spare-01",
        repo_root / "classrooms" / "xian-ge-room-01",
        desk_dir,
        repo_root=repo_root,
        probes=["1001", "1002", "1003", "1004"],
        expected={"1001": "安装", "1002": "图像", "1003": "订正", "1004": "预演"},
        delivery_receipt=DELIVERY_RECEIPT,
        release_archive=RELEASE_ARCHIVE,
        checked_at="2026-12-05T07:52:00+08:00",
    )
    checks["evidence_original_ok"] = evidence["original-01"]["ok"]
    checks["evidence_spare_ok"] = evidence["spare-01"]["ok"]
    spare_verify = evidence["spare-01"]["bundle_verify"]["report_verbatim"]
    # 保存发布包验签原意：清单外的新词表只记为 extra，不影响来源校验结论。
    checks["spare_bundle_verify_ok_with_extra_220"] = bool(
        spare_verify
        and spare_verify.get("ok") is True
        and spare_verify.get("extra_files_not_in_manifest") == [MODERN_SOURCE]
    )
    checks["commands_byte_identical"] = all(
        c["byte_identical"]
        for ev in evidence.values()
        for c in ev["legacy_commands"]["commands"]
    )
    checks["spare_archive_matches_delivery_receipt"] = bool(
        evidence["spare-01"]["provenance"].get("delivery_receipt", {}).get("archive_matches_receipt")
    )

    # ---------------------------------------------------------------- 建档
    desk = ClassDesk(desk_dir, repo_root=repo_root)
    desk.register_classroom(CLASSROOM_ID, "虚构·弦歌小学一号机房", at="2026-12-05T07:55:00+08:00")
    desk.register_device(
        "original-01",
        root="dist/qianzi-school-1.0.0",
        role="original",
        generations=["legacy-wordtable-1.4.0"],
        windows=[YESTERDAY_A, YESTERDAY_B, W1, W1B],
        teaching_source=LEGACY_SOURCE,
        at="2026-12-05T07:56:00+08:00",
    )
    desk.register_device(
        "spare-01",
        root="classrooms/xian-ge-room-01",
        role="spare",
        generations=["legacy-wordtable-1.4.0", "mojiao-dictionary-2.2.0"],
        windows=[W2, W3, TOMORROW],
        teaching_source=LEGACY_SOURCE,
        at="2026-12-05T07:56:00+08:00",
    )
    for device_id in ("original-01", "spare-01"):
        desk.attach_evidence(device_id, desk_dir / "evidence" / f"{device_id}.json", at="2026-12-05T07:57:00+08:00")
        desk.grant_usage(device_id, CLASSROOM_ID, at="2026-12-05T07:58:00+08:00")

    desk.register_class(
        "FR-AM-01",
        student_id="stu-01",
        classroom_id=CLASSROOM_ID,
        plan=["1001", "1002", "1003", "1004"],
        windows=[W1, W2],
        device_id="original-01",
        at="2026-12-05T07:59:00+08:00",
    )
    desk.register_class(
        "FR-AM-02",
        student_id="stu-02",
        classroom_id=CLASSROOM_ID,
        plan=["1001", "1002"],
        windows=[YESTERDAY_A, W3],
        device_id="original-01",
        at="2026-12-05T07:59:00+08:00",
    )
    desk.register_class(
        "FR-AM-03",
        student_id="stu-03",
        classroom_id=CLASSROOM_ID,
        plan=["1001", "1002"],
        windows=[YESTERDAY_B, W3],
        device_id="original-01",
        at="2026-12-05T07:59:00+08:00",
    )

    # -------------------------------------------- 两个等待的班：上次合规提交
    for class_id, student, yesterday, open_at, close_at in [
        ("FR-AM-02", "stu-02", YESTERDAY_A, "2026-12-04T08:01:00+08:00", "2026-12-04T08:09:00+08:00"),
        ("FR-AM-03", "stu-03", YESTERDAY_B, "2026-12-04T08:21:00+08:00", "2026-12-04T08:29:00+08:00"),
    ]:
        assert desk.open_session(class_id, "original-01", open_at)["ok"]
        result = desk.submit_answer(class_id, "1001", "安装", "original-01", open_at)
        assert result["ok"] and result["submission"]["grading"]["verdict"] == "correct"
        desk.close_session(class_id, close_at)

    # ------------------------------------------------- 第一场：已交一题（确认）
    so1 = desk.open_session("FR-AM-01", "original-01", "2026-12-05T08:05:00+08:00")
    assert so1["ok"] and so1["start_order"]["resume_from"]["next_question"] == "1001"
    first = desk.submit_answer("FR-AM-01", "1001", "安装", "original-01", "2026-12-05T08:06:00+08:00")
    assert first["ok"] and first["submission"]["grading"]["verdict"] == "correct"
    desk.close_session("FR-AM-01", "2026-12-05T08:10:00+08:00")

    # ----------------------------- 第二次短暂接入：换机前后的歧义答（未确认）
    tentative = desk.submit_answer(
        "FR-AM-01", "1002", "图像", "original-01", "2026-12-05T08:13:00+08:00", confirmed=False
    )
    assert tentative["ok"] and tentative["submission"]["state"] == "tentative"
    tentative_id = tentative["submission"]["submission_id"]

    # ---------------------------------------------------- 第二场：普通换机
    swap = desk.swap_device("FR-AM-01", "spare-01", "2026-12-05T08:36:00+08:00")
    assert swap["ok"]
    checks["breakpoint_from_desk_journal"] = swap["breakpoint"]["source"] == "desk-journal-confirmed-submissions"
    checks["original_right_revoked_at_swap"] = (
        desk.device_status("original-01")["usage_rights"].get(CLASSROOM_ID) == "revoked"
    )
    so2 = desk.open_session("FR-AM-01", "spare-01", "2026-12-05T08:37:00+08:00")
    assert so2["ok"]
    resume = so2["start_order"]["resume_from"]
    # 断点只认已确认事实：歧义答不推进断点，预排的第二题不算已提交。
    checks["w2_resume_last_confirmed_1001"] = resume["last_confirmed"] == "1001"
    checks["w2_resume_next_is_1002"] = resume["next_question"] == "1002"
    facts_before = [s for s in desk.class_status("FR-AM-01")["submissions"] if s["classroom_fact"]]
    checks["tentative_not_fact_before_confirmation"] = [s["question_id"] for s in facts_before] == ["1001"]

    # 歧义确认：学生在课内确认最后一答，它才成为课堂事实并当场评阅。
    confirmed = desk.confirm_submission("FR-AM-01", tentative_id, by="stu-01", at="2026-12-05T08:38:00+08:00")
    assert confirmed["ok"] and confirmed["grading"]["verdict"] == "correct"
    # 同场安排真的下一题并实际评阅。
    third = desk.submit_answer("FR-AM-01", "1003", "订正", "spare-01", "2026-12-05T08:40:00+08:00")
    assert third["ok"] and third["submission"]["grading"]["verdict"] == "correct"
    # 交下题后能查设备和版本。
    spare_status_mid = desk.device_status("spare-01")
    checks["device_version_query_after_submit"] = (
        spare_status_mid["evidence_valid"]
        and {w["version"] for w in spare_status_mid["installed_wordlists"]} == {"1.4.0", "2.2.0"}
        and spare_status_mid["entrypoint"] == "mojiao.native_legacy:resolve"
        and third["submission"]["grading"]["dictionary_version"] == "1.4.0"
    )
    desk.close_session("FR-AM-01", "2026-12-05T08:48:00+08:00")
    facts_after = [s["question_id"] for s in desk.class_status("FR-AM-01")["submissions"] if s["classroom_fact"]]
    checks["facts_after_w2"] = facts_after == ["1001", "1002", "1003"]
    checks["planned_1004_not_a_submission"] = all(
        s["question_id"] != "1004" for s in desk.class_status("FR-AM-01")["submissions"]
    )

    # ------------------------------ 同场：两个等待的班按一致策略换机续进度
    decision = desk.choose_consistent_strategy(
        ["FR-AM-02", "FR-AM-03"],
        "swap-continue",
        at="2026-12-05T08:55:00+08:00",
        rationale="两班均同意换机续进度或在原处收口；课务台选定一致策略：换机续进度。",
    )
    checks["waiting_classes_consistent_strategy"] = decision["ok"]
    for class_id, swap_at, open_at, submit_at, close_at in [
        ("FR-AM-02", "2026-12-05T09:01:00+08:00", "2026-12-05T09:02:00+08:00", "2026-12-05T09:03:00+08:00", "2026-12-05T09:07:00+08:00"),
        ("FR-AM-03", "2026-12-05T09:10:00+08:00", "2026-12-05T09:11:00+08:00", "2026-12-05T09:12:00+08:00", "2026-12-05T09:15:00+08:00"),
    ]:
        assert desk.swap_device(class_id, "spare-01", swap_at)["ok"]
        order = desk.open_session(class_id, "spare-01", open_at)
        assert order["ok"] and order["start_order"]["resume_from"]["next_question"] == "1002"
        result = desk.submit_answer(class_id, "1002", "图像", "spare-01", submit_at)
        assert result["ok"] and result["submission"]["grading"]["verdict"] == "correct"
        desk.close_session(class_id, close_at)
        desk.close_class(class_id, close_at, reason="completed")
    checks["fr_am_02_completed"] = desk.class_status("FR-AM-02")["closed"]
    checks["fr_am_03_completed"] = desk.class_status("FR-AM-03")["closed"]

    occupation = desk.occupation_timeline()
    spare_intervals = [i for i in occupation if i["device_id"] == "spare-01"]
    checks["spare_occupied_in_turns"] = [i["class_id"] for i in spare_intervals] == ["FR-AM-01", "FR-AM-02", "FR-AM-03"]
    ends = [i["occupied_until"] for i in spare_intervals]
    starts = [i["occupied_from"] for i in spare_intervals]
    checks["occupation_no_overlap"] = all(e <= s for e, s in zip(ends, starts[1:]))

    # -------------------- 教学来源实验：另一份已签词材，比较同一班能否续题
    # 清单证明对安装后更新的 2.2.0 必须失败（它不在发布清单内），签封更新记录才作数。
    manifest_proof = desk.change_teaching_source(
        "spare-01", MODERN_SOURCE, proof={"kind": "manifest"}, at="2026-12-05T09:30:00+08:00"
    )
    checks["manifest_proof_rejected_for_post_install_update"] = not manifest_proof["ok"]
    switched = desk.change_teaching_source(
        "spare-01",
        MODERN_SOURCE,
        proof={"kind": "sealed-update", "record": str(UPDATE_RECORD)},
        at="2026-12-05T09:31:00+08:00",
    )
    checks["sealed_update_proof_accepted"] = switched["ok"]
    under_new = desk.compare_continuation(
        "FR-AM-01", "spare-01", at="2026-12-05T09:32:00+08:00", extra_probes=["W-NEW-017"]
    )
    checks["continuation_under_220_possible"] = under_new["can_continue"] and under_new["results"]["1004"]["status"] == "ok"
    # 更新使允许带出班的新材料范围变化：1004 可入班，W-NEW-017 不在旧词号契约内。
    checks["boundary_w_new_017_contract_error"] = under_new["boundary_probes"]["W-NEW-017"]["status"] == "contract_error"

    # 回到原材料：仅停用该课室对备机的使用权，不发出实际开始单。
    restored = desk.restore_original_source("spare-01", CLASSROOM_ID, at="2026-12-05T09:33:00+08:00")
    checks["restore_revokes_spare_right"] = (
        restored["usage_right"] == "revoked"
        and desk.device_status("spare-01")["usage_rights"].get(CLASSROOM_ID) == "revoked"
    )
    under_old = desk.compare_continuation("FR-AM-01", "spare-01", at="2026-12-05T09:34:00+08:00")
    checks["continuation_under_legacy_impossible"] = (
        not under_old["can_continue"] and under_old["results"]["1004"]["status"] == "old_id_not_found"
    )

    # ------------------------------------------------------------- 本人改约
    teacher_try = desk.reschedule("FR-AM-01", [W1, W2, TOMORROW], by="teacher-01", at="2026-12-05T09:40:00+08:00")
    checks["teacher_reschedule_refused"] = not teacher_try["ok"]
    student_ok = desk.reschedule("FR-AM-01", [W1, W2, TOMORROW], by="stu-01", at="2026-12-05T09:41:00+08:00")
    checks["student_reschedule_ok"] = student_ok["ok"]

    # 不能发出实际开始单：两台设备的该课室使用权均已停用。
    spare_try = desk.open_session("FR-AM-01", "spare-01", "2026-12-06T08:05:00+08:00")
    checks["no_start_order_on_revoked_spare"] = (
        not spare_try["ok"] and "usage_right_revoked_or_missing" in spare_try["reasons"]
    )
    checks["no_device_retains_usage_right"] = all(
        desk.device_status(d)["usage_rights"].get(CLASSROOM_ID) != "active" for d in ("original-01", "spare-01")
    )

    # ---------------------------------------------------------------- 报告
    journal_check = desk.verify_journal()
    checks["journal_chain_ok"] = journal_check["ok"]

    report = {
        "exercise": "class-desk-follow-reading-device-swap",
        "headline": {
            "question": "借来的备机验过包签，已经开场的跟读课能从哪一题接着做？",
            "answer_now": desk.breakpoint("FR-AM-01"),
            "answer_at_swap_moment": "08:37 开始单上的断点是已确认的 1001，故从 1002 接着做；08:13 的歧义答在 08:38 课内确认后才成为课堂事实。",
            "facts_source": "课务台账本（已确认提交），不读本机缓存，也不把预排题当作已提交。",
        },
        "devices": {device_id: desk.device_status(device_id) for device_id in ("original-01", "spare-01")},
        "classes": {class_id: desk.class_status(class_id) for class_id in ("FR-AM-01", "FR-AM-02", "FR-AM-03")},
        "occupation_timeline": occupation,
        "permission_outcome": {
            "original-01": "换机续上后即停用（superseded_by_swap_to:spare-01）",
            "spare-01": "教学来源回到原材料后停用；两台设备对该课室均无有效使用权，继续上课须重新授权。",
        },
        "source_experiment": {
            "under_signed_update_220": under_new,
            "under_original_legacy": under_old,
            "conclusion": "同一班在 2.2.0 下能续 1004，在原材料 1.4.0 下不能；W-NEW-017 不在旧词号契约内，更新扩大了可入班的新材料范围但未越契约边界。",
        },
        "evidence": {device_id: {"evidence_id": ev["evidence_id"], "ok": ev["ok"]} for device_id, ev in evidence.items()},
        "journal": journal_check,
        "checks": checks,
        "all_checks_pass": all(checks.values()),
    }
    reports_dir = desk_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    (reports_dir / "lesson-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (reports_dir / "lesson-report.md").write_text(_render_markdown(report), encoding="utf-8")
    return report


def _render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# 课务台跟读课换机续课报告",
        "",
        f"## {report['headline']['question']}",
        "",
        f"- 现在（FR-AM-01）：从 **{report['headline']['answer_now']['next_question']}** 接着做"
        f"（断点＝已确认的 {report['headline']['answer_now']['last_confirmed']}）。",
        f"- {report['headline']['answer_at_swap_moment']}",
        f"- 断点来源：{report['headline']['facts_source']}",
        "",
        "## 设备与版本",
        "",
    ]
    for device_id, status in report["devices"].items():
        versions = ", ".join(f"{w['list_id']}@{w['version']}" for w in status["installed_wordlists"])
        lines.append(
            f"- `{device_id}`（{status['role']}）：教学来源 `{status['teaching_source']}`；"
            f"装机词材 {versions}；入口 `{status['entrypoint']}`；验机据 {status['evidence_id']}"
            f"（有效＝{status['evidence_valid']}）；使用权 {status['usage_rights']}"
        )
    lines += [
        "",
        "## 班号与已提交题目（预排 ≠ 已提交）",
        "",
    ]
    for class_id, status in report["classes"].items():
        facts = [s for s in status["submissions"] if s["classroom_fact"]]
        tentative = [s for s in status["submissions"] if s["state"] == "tentative"]
        lines.append(
            f"- `{class_id}`：预排 {status['plan']}；课堂事实 "
            f"{[s['question_id'] for s in facts]}；待确认 {[s['question_id'] for s in tentative]}；"
            f"下一题 {status['breakpoint']['next_question']}；状态 "
            f"{'已收口' if status['closed'] else ('课中' if status['in_session'] else '待续')}"
        )
    lines += [
        "",
        "## 谁占了备机",
        "",
    ]
    for interval in report["occupation_timeline"]:
        lines.append(
            f"- `{interval['device_id']}` ← `{interval['class_id']}` "
            f"{interval['occupied_from']} → {interval['occupied_until'] or '（仍占用）'}"
        )
    lines += [
        "",
        "## 教学来源实验",
        "",
        f"- {report['source_experiment']['conclusion']}",
        "",
        "## 权限终态",
        "",
        f"- original-01：{report['permission_outcome']['original-01']}",
        f"- spare-01：{report['permission_outcome']['spare-01']}",
        "",
        "## 核查",
        "",
    ]
    for name, ok in sorted(report["checks"].items()):
        lines.append(f"- [{'x' if ok else ' '}] {name}")
    lines.append("")
    lines.append(f"账本链校验：{report['journal']}")
    lines.append("")
    return "\n".join(lines)
