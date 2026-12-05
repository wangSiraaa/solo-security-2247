"""Append-only hash-chained journal owned by the class desk.

Same tamper-evidence idea as ``reviewdesk.ledger`` but stored under the
desk's own directory so the 课务台 keeps its facts （已提交题目、开始单、
换机、改约） independent from the review desk's ledger.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from reviewdesk.hashing import canonical_hash


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class Journal:
    def __init__(self, path: str | Path):
        self.path = Path(path)

    def append(self, kind: str, payload: dict[str, Any], *, at: str | None = None) -> dict[str, Any]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        previous_hash = "0" * 64
        seq = 1
        records = self.records()
        if records:
            previous_hash = records[-1]["record_hash"]
            seq = int(records[-1]["seq"]) + 1
        record = {
            "seq": seq,
            "at": at or utc_now(),
            "kind": kind,
            "payload": payload,
            "prev_hash": previous_hash,
        }
        record["record_hash"] = canonical_hash({k: v for k, v in record.items() if k != "record_hash"})
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
        return record

    def records(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def verify(self) -> dict[str, Any]:
        previous = "0" * 64
        records = self.records()
        for record in records:
            if record.get("prev_hash") != previous:
                return {"ok": False, "reason": f"prev hash mismatch at seq {record.get('seq')}"}
            stored = record.pop("record_hash")
            actual = canonical_hash(record)
            record["record_hash"] = stored
            if stored != actual:
                return {"ok": False, "reason": f"record hash mismatch at seq {record.get('seq')}"}
            previous = stored
        return {"ok": True, "records": len(records), "head": previous}
