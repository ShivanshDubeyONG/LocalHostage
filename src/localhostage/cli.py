import argparse
import contextlib
import io
import sys

from localhostage import __version__
from localhostage.check_cmd import DEFAULT_TIMEOUT_S, ci_invalid, run_check
from localhostage.demo import DEFAULT_BROKEN, run_demo
from localhostage.config import ConfigError, load_config
from localhostage.export_cmd import run_export
from localhostage.format_text import format_findings
from localhostage.models import Severity
from localhostage.history import run_history
from localhostage.init_cmd import run_init
from localhostage.pair import DEFAULT_OUT_DIR
from localhostage.quick_check import DEFAULT_PATH, run_quick_check
from localhostage.retest import run_retest
from localhostage.save_flow import run_save_flow
from localhostage.scan_checks import scan_to_findings
from localhostage.scanner import ScanError, scan
from localhostage.serve import DEFAULT_PORT, run_serve

DEFAULT_CONFIG = "localhostage.yaml"


def _positive_seconds(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number of seconds.")
    if value <= 0:
        raise argparse.ArgumentTypeError("must be more than 0 seconds.")
    return value


def _add_timeout(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument(
        "--timeout", type=_positive_seconds, default=DEFAULT_TIMEOUT_S,
        help=f"seconds to wait for a page, request or flow step (default: {DEFAULT_TIMEOUT_S:g})",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="localhostage",
        description="Compare a localhost run and a deployed run of the same user flow.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command")
    scan_cmd = sub.add_parser("scan", help="static scan of the live page and its JS bundles")
    scan_cmd.add_argument("--config", default=DEFAULT_CONFIG, help=f"config file (default: {DEFAULT_CONFIG})")
    _add_timeout(scan_cmd)
    check_cmd = sub.add_parser(
        "check", help="compare one route (--local/--live/--path) or a saved flow (--config) on local and live",
        description="Quick Check: --local URL --live URL [--path /route]. Saved flow: --config FILE. "
        "Use one or the other, not both.",
    )
    check_cmd.add_argument("--local", help="Quick Check: base URL of your running local app, like http://localhost:5173")
    check_cmd.add_argument("--live", help="Quick Check: base URL of the deployed app")
    check_cmd.add_argument("--path", help=f"Quick Check: route to open on both (default: {DEFAULT_PATH})")
    check_cmd.add_argument("--config", default=None, help=f"config file for a saved flow (default: {DEFAULT_CONFIG})")
    check_cmd.add_argument("--out", default=DEFAULT_OUT_DIR, help=f"folder for run results (default: {DEFAULT_OUT_DIR})")
    check_cmd.add_argument("--ci", action="store_true",
                           help="print one shareable JSON summary to stdout instead of the report text; exit 0 pass, 1 fail, 2 blocked/incomplete/invalid")
    check_cmd.add_argument("--retry-live-once", action="store_true",
                           help="Quick Check: if the first live page load times out or gets HTTP 502, 503 or 504, wait a few seconds and try it once more")
    _add_timeout(check_cmd)
    retest_cmd = sub.add_parser("retest", help="rerun a past run's config and show what was fixed")
    retest_cmd.add_argument("run_dir", nargs="?", help="run folder to repeat (default: latest in the runs folder)")
    retest_cmd.add_argument("--out", default=None, help=f"folder for the new run (default: beside that run; latest is looked up in {DEFAULT_OUT_DIR})")
    export_cmd = sub.add_parser("export", help="print a run's verdict, coverage and check states as shareable JSON")
    export_cmd.add_argument("run_dir", help="run folder made by check or demo")
    export_cmd.add_argument("--format", choices=["json"], default="json", help="output format (default: json)")
    history_cmd = sub.add_parser("history", help="list past runs")
    history_cmd.add_argument("--out", default=DEFAULT_OUT_DIR, help=f"runs folder (default: {DEFAULT_OUT_DIR})")
    serve_cmd = sub.add_parser("serve", help="serve the runs folder on localhost")
    serve_cmd.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"port (default: {DEFAULT_PORT})")
    serve_cmd.add_argument("--out", default=DEFAULT_OUT_DIR, help=f"runs folder (default: {DEFAULT_OUT_DIR})")
    demo_cmd = sub.add_parser("demo", help="try the tool on built-in apps, no setup needed")
    demo_cmd.add_argument("--broken", default=DEFAULT_BROKEN, help=f"broken app to use as the live side, or 'none' (default: {DEFAULT_BROKEN})")
    demo_cmd.add_argument("--out", default=DEFAULT_OUT_DIR, help=f"folder for run results (default: {DEFAULT_OUT_DIR})")
    sub.add_parser("init", help="write an example config and flow into the current folder")
    save_cmd = sub.add_parser(
        "save-flow", help="save one public interaction as a flow and config, asking for what is missing",
        description="Writes flows/NAME.flow.yaml and a config. Only for public pages: no logins, no forms that change data.",
    )
    save_cmd.add_argument("--from-run", help="Quick Check run folder to take --local, --live and --path from")
    save_cmd.add_argument("--name", help="short name for the check, like search")
    save_cmd.add_argument("--local", dest="local_url", help="local base URL")
    save_cmd.add_argument("--live", dest="live_url", help="live base URL")
    save_cmd.add_argument("--path", help="page to open, like /search")
    save_cmd.add_argument("--input", dest="input_selector", help="CSS selector of the field to type into")
    save_cmd.add_argument("--value", dest="input_value", help="text to type into --input")
    save_cmd.add_argument("--submit", choices=["click", "enter", "none"], help="how to send it (default: none)")
    save_cmd.add_argument("--button", help="CSS selector of the button for --submit click")
    save_cmd.add_argument("--result", help="CSS selector of the element that shows the result")
    save_cmd.add_argument("--expect", help="text the result must contain")
    return parser


def run_scan(config_path: str, timeout_s: float = DEFAULT_TIMEOUT_S) -> int:
    try:
        cfg = load_config(config_path)
        result = scan(cfg.live_url, timeout_s)
    except (ConfigError, ScanError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    findings = scan_to_findings(result, cfg.live_is_remote, cfg.expected_api_host)
    print(format_findings(findings))
    serious = {Severity.HIGH, Severity.MEDIUM}
    return 1 if any(f.severity in serious for f in findings) else 0


def _usage_error(message: str, ci: bool = False) -> int:
    if ci:
        return ci_invalid("invalid_input", "the options are not valid. Run without --ci to see why.")
    print(f"error: {message}", file=sys.stderr)
    return 2


def _check(args: argparse.Namespace) -> int:
    # a URL flag means Quick Check; mixing it with --config could silently pick the wrong target
    quick = args.local is not None or args.live is not None
    if quick and args.config is not None:
        return _usage_error("Use --config or --local/--live, not both.", args.ci)
    if args.path is not None and not quick:
        return _usage_error("--path only works with --local and --live (Quick Check). A saved flow sets its own pages.", args.ci)
    if args.retry_live_once and not quick:
        return _usage_error("--retry-live-once only works with --local and --live (Quick Check).", args.ci)
    if quick:
        if args.local is None or args.live is None:
            return _usage_error("Quick Check needs both --local and --live.", args.ci)
        return run_quick_check(args.local, args.live, args.path or DEFAULT_PATH, args.out, args.timeout, DEFAULT_CONFIG, args.ci,
                               args.retry_live_once)
    return run_check(args.config or DEFAULT_CONFIG, args.out, args.timeout, args.ci)


def _ci_requested(argv: list[str]) -> bool:
    # read before argparse runs, so a bad option can still be answered in JSON
    command = next((a for a in argv if not a.startswith("-")), None)
    return command == "check" and "--ci" in argv


def _parse_for_ci(parser: argparse.ArgumentParser, argv: list[str]) -> argparse.Namespace | None:
    """Parse with argparse's own error text hidden: it repeats the bad value, which can be a URL or a token."""
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            return parser.parse_args(argv)
    except SystemExit as e:
        if e.code == 0:  # --help printed to stdout, as usual
            raise
        return None


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    argv = sys.argv[1:] if argv is None else argv
    if _ci_requested(argv):
        args = _parse_for_ci(parser, argv)
        if args is None:
            return ci_invalid("invalid_input", "the command-line options are not valid. Run without --ci to see why.")
    else:
        args = parser.parse_args(argv)
    if args.command == "scan":
        return run_scan(args.config, args.timeout)
    if args.command == "check":
        return _check(args)
    if args.command == "retest":
        return run_retest(args.run_dir, args.out)
    if args.command == "export":
        return run_export(args.run_dir, args.format)
    if args.command == "history":
        return run_history(args.out)
    if args.command == "serve":
        return run_serve(args.out, args.port)
    if args.command == "demo":
        return run_demo(args.broken, args.out)
    if args.command == "init":
        return run_init()
    if args.command == "save-flow":
        fields = ["name", "local_url", "live_url", "path", "input_selector", "input_value", "submit", "button", "result", "expect"]
        return run_save_flow({f: getattr(args, f) or "" for f in fields}, args.from_run)
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
