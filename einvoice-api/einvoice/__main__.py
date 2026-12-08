"""Command line.

  python -m einvoice fetch-rules                           download the official validation rules once
  python -m einvoice convert invoice.json -f peppol-bis-3  write the e-invoice XML
  python -m einvoice validate invoice.json                 check the JSON, show totals
  python -m einvoice check received.xml                    check a received e-invoice
  python -m einvoice formats                               list formats
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import service
from .formats import FORMATS

ICON = {"error": "✗", "warning": "!"}


def _print_report(report: dict) -> None:
    for issue in report.get("issues", []):
        where = f" [{issue['path']}]" if issue.get("path") else ""
        print(f"  {ICON.get(issue['severity'], '?')} {issue['code']}{where}: {issue['message']}  "
              f"({issue['source']})", file=sys.stderr)
    off = report.get("official")
    if off:
        if off["rules_missing"]:
            print(f"  ! official rules not installed: {', '.join(off['rules_missing'])} "
                  "(run: python -m einvoice fetch-rules)", file=sys.stderr)
        elif off["rules_run"]:
            print(f"  official rules: {', '.join(off['rules_run'])}"
                  f"{' + XML schema' if off['schema_checked'] else ''}", file=sys.stderr)
    verdict = "VALID" if report["valid"] else "INVALID"
    print(f"{verdict}: {report['errors']} error(s), {report['warnings']} warning(s)", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="einvoice", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("convert", help="JSON -> e-invoice XML")
    c.add_argument("file")
    c.add_argument("-f", "--format", choices=list(FORMATS))
    c.add_argument("-o", "--output")
    c.add_argument("--no-official", action="store_true", help="skip the official rule check")
    v = sub.add_parser("validate", help="check invoice JSON")
    v.add_argument("file")
    v.add_argument("-f", "--format", choices=list(FORMATS))
    k = sub.add_parser("check", help="check a received UBL/CII e-invoice")
    k.add_argument("file")
    k.add_argument("--json", action="store_true", help="print the extracted invoice data as JSON")
    k.add_argument("--no-official", action="store_true")
    sub.add_parser("formats", help="list output formats")
    sub.add_parser("fetch-rules", help="download the official validation rules")
    args = ap.parse_args(argv)

    if args.cmd == "formats":
        for f in FORMATS.values():
            print(f"{f.key:15} {f.name}")
        return 0
    if args.cmd == "fetch-rules":
        from .rules import fetch

        fetch()
        return 0
    if args.cmd == "check":
        report = service.check_xml(Path(args.file).read_bytes(), not args.no_official)
        print(f"{args.file}: {report.get('syntax', '?').upper()} / {report.get('format') or 'unknown profile'}",
              file=sys.stderr)
        _print_report(report)
        if args.json:
            print(json.dumps(report.get("invoice", {}), indent=2, ensure_ascii=False))
        return 0 if report["valid"] else 1

    data = json.loads(Path(args.file).read_text(encoding="utf-8"))
    if args.cmd == "validate":
        report = service.validate_json(data, args.format)
        _print_report(report)
        if "totals" in report:
            t = report["totals"]
            print(f"  net {t['tax_exclusive']} + VAT {t['tax_total']} = {t['tax_inclusive']}; "
                  f"due {t['payable']}", file=sys.stderr)
        return 0 if report["valid"] else 1

    report = service.convert(data, args.format, not args.no_official)
    print(f"format: {report.get('format')}", file=sys.stderr)
    _print_report(report)
    if not report["valid"]:
        return 1
    if args.output:
        Path(args.output).write_text(report["xml"], encoding="utf-8")
        print(f"written to {args.output}", file=sys.stderr)
    else:
        sys.stdout.write(report["xml"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
