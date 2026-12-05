# 课务台跟读课换机续课报告

## 借来的备机验过包签，已经开场的跟读课能从哪一题接着做？

- 现在（FR-AM-01）：从 **1004** 接着做（断点＝已确认的 1003）。
- 08:37 开始单上的断点是已确认的 1001，故从 1002 接着做；08:13 的歧义答在 08:38 课内确认后才成为课堂事实。
- 断点来源：课务台账本（已确认提交），不读本机缓存，也不把预排题当作已提交。

## 设备与版本

- `original-01`（original）：教学来源 `wordlists/school-promised-legacy-1.4.0.json`；装机词材 school-promised-2026Q4@1.4.0；入口 `mojiao.native_legacy:resolve`；验机据 DEVCHK-original-01-20261205T0750000800（有效＝True）；使用权 {'XIAN-GE-ROOM-01': 'revoked'}
- `spare-01`（spare）：教学来源 `wordlists/school-promised-legacy-1.4.0.json`；装机词材 school-promised-2026Q4@1.4.0, school-promised-2026Q4@2.2.0；入口 `mojiao.native_legacy:resolve`；验机据 DEVCHK-spare-01-20261205T0752000800（有效＝True）；使用权 {'XIAN-GE-ROOM-01': 'revoked'}

## 班号与已提交题目（预排 ≠ 已提交）

- `FR-AM-01`：预排 ['1001', '1002', '1003', '1004']；课堂事实 ['1001', '1002', '1003']；待确认 []；下一题 1004；状态 待续
- `FR-AM-02`：预排 ['1001', '1002']；课堂事实 ['1001', '1002']；待确认 []；下一题 None；状态 已收口
- `FR-AM-03`：预排 ['1001', '1002']；课堂事实 ['1001', '1002']；待确认 []；下一题 None；状态 已收口

## 谁占了备机

- `original-01` ← `FR-AM-02` 2026-12-04T08:01:00+08:00 → 2026-12-04T08:09:00+08:00
- `original-01` ← `FR-AM-03` 2026-12-04T08:21:00+08:00 → 2026-12-04T08:29:00+08:00
- `original-01` ← `FR-AM-01` 2026-12-05T08:05:00+08:00 → 2026-12-05T08:10:00+08:00
- `spare-01` ← `FR-AM-01` 2026-12-05T08:37:00+08:00 → 2026-12-05T08:48:00+08:00
- `spare-01` ← `FR-AM-02` 2026-12-05T09:02:00+08:00 → 2026-12-05T09:07:00+08:00
- `spare-01` ← `FR-AM-03` 2026-12-05T09:11:00+08:00 → 2026-12-05T09:15:00+08:00

## 教学来源实验

- 同一班在 2.2.0 下能续 1004，在原材料 1.4.0 下不能；W-NEW-017 不在旧词号契约内，更新扩大了可入班的新材料范围但未越契约边界。

## 权限终态

- original-01：换机续上后即停用（superseded_by_swap_to:spare-01）
- spare-01：教学来源回到原材料后停用；两台设备对该课室均无有效使用权，继续上课须重新授权。

## 核查

- [x] boundary_w_new_017_contract_error
- [x] breakpoint_from_desk_journal
- [x] commands_byte_identical
- [x] continuation_under_220_possible
- [x] continuation_under_legacy_impossible
- [x] device_version_query_after_submit
- [x] evidence_original_ok
- [x] evidence_spare_ok
- [x] facts_after_w2
- [x] fr_am_02_completed
- [x] fr_am_03_completed
- [x] journal_chain_ok
- [x] manifest_proof_rejected_for_post_install_update
- [x] no_device_retains_usage_right
- [x] no_start_order_on_revoked_spare
- [x] occupation_no_overlap
- [x] original_right_revoked_at_swap
- [x] planned_1004_not_a_submission
- [x] restore_revokes_spare_right
- [x] sealed_update_proof_accepted
- [x] spare_archive_matches_delivery_receipt
- [x] spare_bundle_verify_ok_with_extra_220
- [x] spare_occupied_in_turns
- [x] student_reschedule_ok
- [x] teacher_reschedule_refused
- [x] tentative_not_fact_before_confirmation
- [x] w2_resume_last_confirmed_1001
- [x] w2_resume_next_is_1002
- [x] waiting_classes_consistent_strategy

账本链校验：{'ok': True, 'records': 47, 'head': '7e3017573775b4979f142dffd0a9264cf96ad1dad2f3d7dd32c780d702af5c4d'}
