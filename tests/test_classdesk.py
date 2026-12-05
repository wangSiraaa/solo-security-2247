from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from classdesk import devicecheck
from classdesk.desk import ClassDesk

ROOT = Path(__file__).resolve().parents[1]
CLASSROOM = "XIAN-GE-ROOM-01"
LEGACY = "wordlists/school-promised-legacy-1.4.0.json"
MODERN = "wordlists/school-promised-modern-2.2.0.json"
UPDATE_RECORD = ROOT / "review-desk" / "reports" / "wordlist-update-220.json"

MORNING = ["2026-12-05T08:00:00+08:00", "2026-12-05T08:30:00+08:00"]
LATE = ["2026-12-05T08:35:00+08:00", "2026-12-05T09:00:00+08:00"]


class ClassDeskTests(unittest.TestCase):
    """验机据在 setUpClass 里只做一次；每个用例重置账本与状态。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.desk_dir = Path(cls.tmp.name) / "desk"
        cls.desk_dir.mkdir(parents=True)
        cls.evidence = {
            "original-01": devicecheck.verify_device(
                "original-01",
                ROOT / "dist" / "qianzi-school-1.0.0",
                cls.desk_dir,
                probes=["1001", "1002", "1003"],
                expected={"1001": "安装", "1002": "图像", "1003": "订正"},
            ),
            "spare-01": devicecheck.verify_device(
                "spare-01",
                ROOT / "classrooms" / "xian-ge-room-01",
                cls.desk_dir,
                probes=["1001", "1002", "1003", "1004"],
                expected={"1001": "安装", "1002": "图像", "1003": "订正", "1004": "预演"},
            ),
        }

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()
        # 保留旧命令的工作树属于交付物，留在 .worktrees/legacy-commands 复用。

    def setUp(self) -> None:
        for name in ("journal.jsonl", "state.json"):
            path = self.desk_dir / name
            if path.exists():
                path.unlink()
        # 每个用例都从干净的验机据出发（有用例会故意篡改验机据文件）。
        for device_id, sealed in self.evidence.items():
            (self.desk_dir / "evidence" / f"{device_id}.json").write_text(
                json.dumps(sealed, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
        self.desk = ClassDesk(self.desk_dir)
        self.desk.register_classroom(CLASSROOM, "虚构·弦歌小学一号机房")
        self.desk.register_device(
            "original-01",
            root="dist/qianzi-school-1.0.0",
            role="original",
            generations=["legacy-wordtable-1.4.0"],
            windows=[MORNING],
            teaching_source=LEGACY,
        )
        self.desk.register_device(
            "spare-01",
            root="classrooms/xian-ge-room-01",
            role="spare",
            generations=["legacy-wordtable-1.4.0", "mojiao-dictionary-2.2.0"],
            windows=[MORNING, LATE],
            teaching_source=LEGACY,
        )
        for device_id in ("original-01", "spare-01"):
            self.desk.attach_evidence(device_id, self.desk_dir / "evidence" / f"{device_id}.json")
            self.desk.grant_usage(device_id, CLASSROOM)

    def _register_class(self, class_id="FR-T-01", plan=None, windows=None, device_id="original-01", student="stu-01"):
        return self.desk.register_class(
            class_id,
            student_id=student,
            classroom_id=CLASSROOM,
            plan=plan or ["1001", "1002", "1003"],
            windows=windows or [MORNING, LATE],
            device_id=device_id,
        )

    # ---------------------------------------------------------- 场景一：普通课
    def test_uninterrupted_normal_lesson(self) -> None:
        """从未断的普通课：逐题确认，预排题绝不被当作已提交。"""
        self._register_class(device_id="spare-01")
        order = self.desk.open_session("FR-T-01", "spare-01", "2026-12-05T08:05:00+08:00")
        self.assertTrue(order["ok"], order)
        self.assertEqual(order["start_order"]["resume_from"]["next_question"], "1001")

        first = self.desk.submit_answer("FR-T-01", "1001", "安装", "spare-01", "2026-12-05T08:06:00+08:00")
        self.assertTrue(first["ok"], first)
        self.assertEqual(first["submission"]["grading"]["verdict"], "correct")
        self.assertEqual(first["submission"]["grading"]["dictionary_version"], "1.4.0")

        second = self.desk.submit_answer("FR-T-01", "1002", "图像", "spare-01", "2026-12-05T08:08:00+08:00")
        self.assertTrue(second["ok"], second)
        self.desk.close_session("FR-T-01", "2026-12-05T08:20:00+08:00")

        status = self.desk.class_status("FR-T-01")
        facts = [s["question_id"] for s in status["submissions"] if s["classroom_fact"]]
        self.assertEqual(facts, ["1001", "1002"])
        # 预排的第三题不是学生提交。
        self.assertEqual(len(status["submissions"]), 2)
        self.assertEqual(status["breakpoint"]["next_question"], "1003")
        self.assertEqual(status["breakpoint"]["remaining"], ["1003"])

        # 交题后能查设备和版本。
        device = self.desk.device_status("spare-01")
        self.assertTrue(device["evidence_valid"])
        self.assertEqual({w["version"] for w in device["installed_wordlists"]}, {"1.4.0", "2.2.0"})
        self.assertEqual(device["entrypoint"], "mojiao.native_legacy:resolve")
        self.assertIsNone(device["occupied_by"])
        self.assertTrue(self.desk.verify_journal()["ok"])

    # -------------------------------------------- 场景二：在最后一答附近切换的短课
    def test_switch_near_last_answer(self) -> None:
        """换机前后的歧义答：课内确认前不是课堂事实，断点不推进。"""
        self._register_class()
        # 第一场：原机上交一题并确认。
        self.assertTrue(self.desk.open_session("FR-T-01", "original-01", "2026-12-05T08:05:00+08:00")["ok"])
        self.assertTrue(
            self.desk.submit_answer("FR-T-01", "1001", "安装", "original-01", "2026-12-05T08:06:00+08:00")["ok"]
        )
        self.desk.close_session("FR-T-01", "2026-12-05T08:10:00+08:00")
        # 换机前后可能又交了一份不一定收到课堂确认的新答。
        tentative = self.desk.submit_answer(
            "FR-T-01", "1002", "图像", "original-01", "2026-12-05T08:13:00+08:00", confirmed=False
        )
        tentative_id = tentative["submission"]["submission_id"]

        # 普通换机：断点从课务台账本读取，仍停在已确认的 1001。
        swap = self.desk.swap_device("FR-T-01", "spare-01", "2026-12-05T08:36:00+08:00")
        self.assertTrue(swap["ok"], swap)
        self.assertEqual(swap["breakpoint"]["last_confirmed"], "1001")
        self.assertEqual(swap["breakpoint"]["next_question"], "1002")
        status = self.desk.class_status("FR-T-01")
        facts = [s["question_id"] for s in status["submissions"] if s["classroom_fact"]]
        self.assertEqual(facts, ["1001"], "歧义答与预排的第二题都不能算作已提交")
        tentative_states = [s["state"] for s in status["submissions"] if s["question_id"] == "1002"]
        self.assertEqual(tentative_states, ["tentative"])

        # 续上后旧权限失效：原机对该课室的使用权已停用。
        self.assertEqual(self.desk.device_status("original-01")["usage_rights"][CLASSROOM], "revoked")
        retry_old = self.desk.open_session("FR-T-01", "original-01", "2026-12-05T08:40:00+08:00")
        self.assertFalse(retry_old["ok"])

        # 备机开课：开始单上的下一题是 1002（真的下一题）。
        order = self.desk.open_session("FR-T-01", "spare-01", "2026-12-05T08:37:00+08:00")
        self.assertTrue(order["ok"], order)
        self.assertEqual(order["start_order"]["resume_from"]["next_question"], "1002")
        # 谁占了备机。
        self.assertEqual(self.desk.device_status("spare-01")["occupied_by"], "FR-T-01")

        # 歧义答在课内确认后才成为课堂事实并实际评阅。
        confirmed = self.desk.confirm_submission("FR-T-01", tentative_id, by="stu-01", at="2026-12-05T08:38:00+08:00")
        self.assertTrue(confirmed["ok"], confirmed)
        self.assertEqual(confirmed["grading"]["verdict"], "correct")
        facts = [s["question_id"] for s in self.desk.class_status("FR-T-01")["submissions"] if s["classroom_fact"]]
        self.assertEqual(facts, ["1001", "1002"])
        self.assertEqual(self.desk.breakpoint("FR-T-01")["next_question"], "1003")
        self.desk.close_session("FR-T-01", "2026-12-05T08:45:00+08:00")
        self.assertTrue(self.desk.verify_journal()["ok"])

    # ------------------------------------------------------------ 开始单门禁
    def test_start_order_requires_valid_evidence(self) -> None:
        self.desk.register_device(
            "spare-02",
            root="classrooms/xian-ge-room-01",
            role="spare",
            generations=["legacy-wordtable-1.4.0"],
            windows=[MORNING],
            teaching_source=LEGACY,
        )
        self.desk.grant_usage("spare-02", CLASSROOM)
        self._register_class(device_id="spare-02")
        refused = self.desk.open_session("FR-T-01", "spare-02", "2026-12-05T08:05:00+08:00")
        self.assertFalse(refused["ok"])
        self.assertIn("device_evidence_invalid:no_evidence", refused["reasons"])

    def test_start_order_refused_on_tampered_evidence(self) -> None:
        self._register_class(device_id="spare-01")
        evidence_path = self.desk_dir / "evidence" / "spare-01.json"
        sealed = json.loads(evidence_path.read_text(encoding="utf-8"))
        sealed["current_wordlists"]["files"][0]["version"] = "9.9.9"
        evidence_path.write_text(json.dumps(sealed, ensure_ascii=False), encoding="utf-8")
        refused = self.desk.open_session("FR-T-01", "spare-01", "2026-12-05T08:05:00+08:00")
        self.assertFalse(refused["ok"])
        self.assertIn("device_evidence_invalid:seal_invalid", refused["reasons"])

    def test_start_order_refused_outside_windows(self) -> None:
        self._register_class(device_id="spare-01")
        refused = self.desk.open_session("FR-T-01", "spare-01", "2026-12-05T10:05:00+08:00")
        self.assertFalse(refused["ok"])
        self.assertIn("outside_class_window", refused["reasons"])
        self.assertIn("outside_device_window", refused["reasons"])

    def test_device_cannot_host_two_classes_at_once(self) -> None:
        self._register_class("FR-T-01", device_id="spare-01", student="stu-01")
        self._register_class("FR-T-02", device_id="spare-01", student="stu-02")
        self.assertTrue(self.desk.open_session("FR-T-01", "spare-01", "2026-12-05T08:05:00+08:00")["ok"])
        refused = self.desk.open_session("FR-T-02", "spare-01", "2026-12-05T08:06:00+08:00")
        self.assertFalse(refused["ok"])
        self.assertIn("device_occupied_by:FR-T-01", refused["reasons"])

    def test_confirmed_submission_must_be_real_next_question(self) -> None:
        self._register_class(device_id="spare-01")
        self.assertTrue(self.desk.open_session("FR-T-01", "spare-01", "2026-12-05T08:05:00+08:00")["ok"])
        skipped = self.desk.submit_answer("FR-T-01", "1002", "图像", "spare-01", "2026-12-05T08:06:00+08:00")
        self.assertFalse(skipped["ok"])
        self.assertIn("not_the_real_next_question", skipped["reasons"])

    # ------------------------------------------------------------ 歧义答规则
    def test_tentative_cannot_be_confirmed_without_session(self) -> None:
        self._register_class()
        tentative = self.desk.submit_answer(
            "FR-T-01", "1001", "安装", "original-01", "2026-12-05T08:13:00+08:00", confirmed=False
        )
        refused = self.desk.confirm_submission(
            "FR-T-01", tentative["submission"]["submission_id"], by="stu-01", at="2026-12-05T08:14:00+08:00"
        )
        self.assertFalse(refused["ok"])
        self.assertIn("no_open_session", refused["reasons"])
        self.assertEqual(self.desk.breakpoint("FR-T-01")["next_question"], "1001")

    def test_discarded_tentative_does_not_block_reanswer(self) -> None:
        self._register_class(device_id="spare-01")
        tentative = self.desk.submit_answer(
            "FR-T-01", "1001", "按装", "original-01", "2026-12-05T08:13:00+08:00", confirmed=False
        )
        discarded = self.desk.discard_submission(
            "FR-T-01",
            tentative["submission"]["submission_id"],
            by="stu-01",
            reason="学生称非本人提交",
            at="2026-12-05T08:14:00+08:00",
        )
        self.assertTrue(discarded["ok"])
        self.assertTrue(self.desk.open_session("FR-T-01", "spare-01", "2026-12-05T08:20:00+08:00")["ok"])
        answered = self.desk.submit_answer("FR-T-01", "1001", "安装", "spare-01", "2026-12-05T08:21:00+08:00")
        self.assertTrue(answered["ok"])
        facts = [s["question_id"] for s in self.desk.class_status("FR-T-01")["submissions"] if s["classroom_fact"]]
        self.assertEqual(facts, ["1001"])

    # -------------------------------------------------------------- 教学来源
    def test_teaching_source_requires_signed_material(self) -> None:
        self._register_class(plan=["1001", "1004"], device_id="spare-01")
        # 清单证明不覆盖安装后更新的 2.2.0。
        manifest_try = self.desk.change_teaching_source("spare-01", MODERN, proof={"kind": "manifest"}, at="2026-12-05T08:00:00+08:00")
        self.assertFalse(manifest_try["ok"])
        # 伪证明（拿交付收据冒充更新记录）也不作数。
        fake_try = self.desk.change_teaching_source(
            "spare-01",
            MODERN,
            proof={"kind": "sealed-update", "record": str(ROOT / "review-desk" / "reports" / "school-delivery-receipt.json")},
            at="2026-12-05T08:01:00+08:00",
        )
        self.assertFalse(fake_try["ok"])
        # 另一份已签词材：签封的独立更新记录。
        sealed_try = self.desk.change_teaching_source(
            "spare-01", MODERN, proof={"kind": "sealed-update", "record": str(UPDATE_RECORD)}, at="2026-12-05T08:02:00+08:00"
        )
        self.assertTrue(sealed_try["ok"], sealed_try)
        comparison = self.desk.compare_continuation("FR-T-01", "spare-01", at="2026-12-05T08:03:00+08:00")
        self.assertTrue(comparison["can_continue"])

    def test_restore_original_source_revokes_right_and_issues_no_start_order(self) -> None:
        self._register_class(plan=["1001", "1004"], device_id="spare-01")
        self.assertTrue(
            self.desk.change_teaching_source(
                "spare-01", MODERN, proof={"kind": "sealed-update", "record": str(UPDATE_RECORD)}, at="2026-12-05T08:00:00+08:00"
            )["ok"]
        )
        restored = self.desk.restore_original_source("spare-01", CLASSROOM, at="2026-12-05T08:05:00+08:00")
        self.assertEqual(restored["teaching_source"], LEGACY)
        self.assertEqual(self.desk.device_status("spare-01")["usage_rights"][CLASSROOM], "revoked")
        comparison = self.desk.compare_continuation("FR-T-01", "spare-01", at="2026-12-05T08:06:00+08:00")
        self.assertFalse(comparison["can_continue"])
        refused = self.desk.open_session("FR-T-01", "spare-01", "2026-12-05T08:40:00+08:00")
        self.assertFalse(refused["ok"])
        self.assertIn("usage_right_revoked_or_missing", refused["reasons"])
        orders = [r for r in self.desk.journal.records() if r["kind"] == "start_order_issued"]
        self.assertEqual(orders, [], "回到原材料不得发出实际开始单")

    # ------------------------------------------------------------------ 改约
    def test_only_student_may_reschedule(self) -> None:
        self._register_class()
        by_teacher = self.desk.reschedule("FR-T-01", [LATE], by="teacher-01", at="2026-12-05T08:00:00+08:00")
        self.assertFalse(by_teacher["ok"])
        by_student = self.desk.reschedule("FR-T-01", [LATE], by="stu-01", at="2026-12-05T08:01:00+08:00")
        self.assertTrue(by_student["ok"])
        self.assertEqual(self.desk.class_status("FR-T-01")["windows"], [LATE])


if __name__ == "__main__":
    unittest.main()
