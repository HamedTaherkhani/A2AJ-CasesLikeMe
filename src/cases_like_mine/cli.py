"""Command-line interface: `clm <command>`."""
from __future__ import annotations

import argparse
import json


def main() -> None:
    parser = argparse.ArgumentParser(prog="clm",
                                     description="Cases Like Mine — Phase 1 pipeline")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("db-upgrade", help="Apply pending database migrations")

    p = sub.add_parser("ingest-cases", help="Ingest case-law forums into PostgreSQL")
    p.add_argument("--forums", nargs="*", default=None,
                   help="Partitions to ingest (default: SST CHRT TCC)")

    sub.add_parser("ingest-laws", help="Ingest all canadian-laws partitions")

    sub.add_parser("segment", help="Segment ingested decisions (heuristic)")

    sub.add_parser("pilot-sample", help="Draw the stratified 200-decision pilot sample")

    p = sub.add_parser("pilot-extract", help="Run structured-outcome extraction on the pilot")
    p.add_argument("--run-id", default="pilot-1")
    p.add_argument("--attempts", type=int, default=2)
    p.add_argument("--limit", type=int, default=None,
                   help="Only process this many decisions (for smoke tests)")
    p.add_argument("--ids", default=None,
                   help="Comma-separated decision ids to restrict extraction to")
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--scope", choices=["pilot", "corpus"], default="pilot",
                   help="'corpus' extracts ALL ingested decisions, not just the pilot sample")

    p = sub.add_parser("pilot-verify", help="LLM-as-judge verification of pilot extractions")
    p.add_argument("--run-id", default="pilot-1")
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--scope", choices=["pilot", "corpus"], default="pilot")
    p.add_argument("--ids", default=None,
                   help="Comma-separated decision ids to restrict verification to")

    p = sub.add_parser("pilot-report", help="Write the pilot schema-revision report")
    p.add_argument("--run-id", default="pilot-1")

    p = sub.add_parser("assemble", help="Assemble the publishable JSONL dataset")
    p.add_argument("--run-id", required=True)
    p.add_argument("--out", default="dist")

    sub.add_parser("index-paragraphs",
                   help="Build the paragraph-number -> character-span index")

    p = sub.add_parser("link-statutes",
                       help="Resolve a run's statutes_cited to laws/law_sections rows")
    p.add_argument("--run-id", required=True)

    args = parser.parse_args()

    if args.command == "db-upgrade":
        from .db import migrate

        applied = migrate()
        print(f"Applied: {applied or 'nothing (up to date)'}")
    elif args.command == "ingest-cases":
        from .config import CASE_FORUMS
        from .ingest.cases import ingest_all

        ingest_all(tuple(args.forums) if args.forums else CASE_FORUMS)
    elif args.command == "ingest-laws":
        from .ingest.laws import ingest_all

        ingest_all()
    elif args.command == "segment":
        from .segmentation.run import segment_all

        print(f"Segmented {segment_all()} decisions")
    elif args.command == "pilot-sample":
        from .pilot.sample import sample_pilot

        print(f"Sampled: {sample_pilot()}")
    elif args.command == "pilot-extract":
        from .extraction.extractor import extract_pilot
        from .llm.client import get_client

        ids = ([int(x) for x in args.ids.split(",")] if args.ids else None)
        n = extract_pilot(get_client(), run_id=args.run_id,
                          attempts=args.attempts, limit=args.limit,
                          decision_ids=ids, workers=args.workers,
                          scope=args.scope)
        print(f"Extracted {n} decisions")
    elif args.command == "pilot-verify":
        from .extraction.verifier import verify_pilot
        from .llm.client import get_client

        vids = ([int(x) for x in args.ids.split(",")] if args.ids else None)
        n = verify_pilot(get_client(), run_id=args.run_id, limit=args.limit,
                         workers=args.workers, scope=args.scope,
                         decision_ids=vids)
        print(f"Verified {n} decisions")
    elif args.command == "pilot-report":
        from .pilot.report import write_report

        json_path, md_path = write_report(args.run_id)
        print(f"Wrote {json_path}\nWrote {md_path}")
    elif args.command == "assemble":
        from .assembly import assemble

        print(json.dumps(assemble(args.run_id, args.out), indent=2))
    elif args.command == "index-paragraphs":
        from .linking.paragraphs import index_all

        print(f"Indexed {index_all()} decisions")
    elif args.command == "link-statutes":
        from .linking.statutes import link_run

        stats = link_run(args.run_id)
        n = stats["citations"] or 1
        print(f"{stats['citations']} citations: "
              f"{stats['law_resolved']} law-resolved "
              f"({100 * stats['law_resolved'] / n:.0f}%), "
              f"{stats['section_resolved']} section-resolved "
              f"({100 * stats['section_resolved'] / n:.0f}%)")


if __name__ == "__main__":
    main()
