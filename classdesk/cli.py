from __future__ import annotations

import argparse
import json
from pathlib import Path

from .desk import ClassDesk

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DESK_DIR = ROOT / "class-desk"


def cmd_demo(args: argparse.Namespace) -> int:
    from .demo import run_demo

    report = run_demo(args.desk_dir)
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report["all_checks_pass"] else 1


def cmd_verify_journal(args: argparse.Namespace) -> int:
    desk = ClassDesk(args.desk_dir)
    result = desk.verify_journal()
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if result.get("ok") else 3


def cmd_status(args: argparse.Namespace) -> int:
    desk = ClassDesk(args.desk_dir)
    if args.class_id:
        out = desk.class_status(args.class_id)
    elif args.device_id:
        out = desk.device_status(args.device_id)
    else:
        out = {
            "classes": {cid: desk.class_status(cid) for cid in desk.state["classes"]},
            "devices": {did: desk.device_status(did) for did in desk.state["devices"]},
            "occupation_timeline": desk.occupation_timeline(),
        }
    print(json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="classdesk", description="课务台：跟读课排课、换机与断点续课")
    sub = parser.add_subparsers(dest="command", required=True)

    demo = sub.add_parser("demo", help="重建并演练整个上午的换机续课场景")
    demo.add_argument("--desk-dir", type=Path, default=DEFAULT_DESK_DIR)
    demo.set_defaults(func=cmd_demo)

    journal = sub.add_parser("verify-journal", help="校验课务台账本哈希链")
    journal.add_argument("--desk-dir", type=Path, default=DEFAULT_DESK_DIR)
    journal.set_defaults(func=cmd_verify_journal)

    status = sub.add_parser("status", help="查班号断点或查设备和版本")
    status.add_argument("--desk-dir", type=Path, default=DEFAULT_DESK_DIR)
    status.add_argument("--class", dest="class_id")
    status.add_argument("--device", dest="device_id")
    status.set_defaults(func=cmd_status)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
