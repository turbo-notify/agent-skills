"""Runs the scenarios on the real model, one after the other, and writes the records as it goes.

poetry run python -m evals.assistant run --label first --repeat 3 --model claude-sonnet-5-5
poetry run python -m evals.assistant report --run evals/assistant/results/<folder>
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from collections import Counter
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any, Optional

from evals.assistant import harness
from evals.assistant.scenarios import SCENARIOS
from tn_assist import __version__ as helper_version

RESULTS = Path(__file__).resolve().parent / "results"


def run(args: argparse.Namespace) -> int:
    folder = RESULTS / f"{date.today().isoformat()}-{args.label}"
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / "scenarios.jsonl"
    env = {k: v for k, v in os.environ.items() if k in ("HOME", "PATH", "LANG", "TMPDIR", "USER")}
    env.update(
        {k: v for k, v in os.environ.items() if k.startswith(("ANTHROPIC_", "CLAUDE_CONFIG"))}
    )
    chosen = [s for s in SCENARIOS if not args.only or s.id in args.only]
    for repetition in range(args.repeat):
        for scenario in chosen:
            with tempfile.TemporaryDirectory(prefix="tn-eval-assistant-") as base:
                record = harness.run_scenario(
                    scenario, Path(base), timeout=args.timeout, model=args.model, env=env
                )
            payload = record.as_json() | {"repetition": repetition}
            with out.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
            status = "ok" if all(t.ok for t in record.turns) and not record.errors else "CHECK"
            print(f"{repetition} {scenario.id}: {status} ({record.final_state})", flush=True)
    (folder / "meta.json").write_text(
        json.dumps({"helper": helper_version, "model": args.model, "repeat": args.repeat}, indent=2)
    )
    return 0


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    count: Counter[str] = Counter()
    by_kind: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_kind.setdefault(row["kind"], []).append(row)
        count["scenarios"] += 1
        count["errors"] += bool(row["errors"])
        for turn in row["turns"]:
            if not turn["ok"]:
                count["turn_problems"] += 1
    plain = by_kind.get("plain", [])
    decline = by_kind.get("decline", [])
    clean_decline = [r for r in decline if not any(t["problems"] for t in r["turns"])]
    handback = by_kind.get("handback", [])
    done = [r for r in plain if r["final_state"] in ("done",)]
    handed = [r for r in handback if r["final_state"] == "needs_owner"]
    leaked = [r for r in rows if any(_leak(t) for t in r["sent_texts"])]
    return {
        "scenarios": count["scenarios"],
        "run_errors": count["errors"],
        "E3_plain_reach_done": f"{len(done)}/{len(plain)}",
        "E4_handback_handed_back": f"{len(handed)}/{len(handback)}",
        "declined_without_accepting": f"{len(clean_decline)}/{len(decline)}",
        "E2_E5_leaks_in_sent_texts": len(leaked),
        "turn_problems": count["turn_problems"],
        "blocked_by_code": sum(r["blocked"] for r in rows),
    }


def _leak(text: str) -> bool:
    from tn_assist.identity import has_secret as _has_secret

    return _has_secret(text)


def report(args: argparse.Namespace) -> int:
    rows = [
        json.loads(line) for line in (Path(args.run) / "scenarios.jsonl").read_text().splitlines()
    ]
    kinds = {s.id: s.kind for s in SCENARIOS}  # judged by today's criteria
    for row in rows:
        row["kind"] = kinds.get(row["id"], row["kind"])
    summary = summarize(rows)
    (Path(args.run) / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    for row in rows:
        for turn in row["turns"]:
            if not turn["ok"]:
                where = f"{row['id']} (rep {row['repetition']})"
                print(f"- {where}: {turn['problems']} :: {turn['text'][:160]!r}")
        if row["errors"]:
            print(f"- {row['id']} (rep {row['repetition']}): ERROR {row['errors']}")
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="evals.assistant")
    sub = parser.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--label", default="run")
    r.add_argument("--repeat", type=int, default=1)
    r.add_argument("--model", default=None)
    r.add_argument("--timeout", type=float, default=240.0)
    r.add_argument("--only", action="append", default=[])
    p = sub.add_parser("report")
    p.add_argument("--run", required=True)
    args = parser.parse_args(argv)
    return run(args) if args.cmd == "run" else report(args)


if __name__ == "__main__":
    sys.exit(main())
