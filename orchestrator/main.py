"""Studio CLI.

  python -m orchestrator.main doctor                      # show resolved binaries and versions
  python -m orchestrator.main smoke-test [--keep-frames]  # P0 exit gate (alias: --smoke-test)
  python -m orchestrator.main check-character PATH...     # grade downloaded characters (folders, files or .zip)
  python -m orchestrator.main check-character --all       # grade every sub-folder of assets/incoming/

Exit codes follow CONTRACTS.md C§2 (0 ok, 2 usage, 65 invalid/PENDING, 66 QC fail, 70 internal, 75 transient,
78 config).
"""

from __future__ import annotations

import argparse
import signal
import sys
import traceback
from pathlib import Path

if __package__ in (None, ""):  # allow `python orchestrator/main.py`
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = "orchestrator"

from orchestrator import exitcodes  # noqa: E402
from orchestrator.exitcodes import StageError  # noqa: E402
from orchestrator.settings import load_settings  # noqa: E402


def cmd_doctor(settings) -> int:
    from orchestrator import ffmpeg_tools as ff
    from orchestrator.blender_runner import check_blender

    ok = True
    print(f"blender : {settings.blender_bin}")
    try:
        print(f"          {check_blender(settings)}")
    except StageError as exc:
        ok = False
        print(f"          {exc}")
    print(f"ffmpeg  : {settings.ffmpeg_bin}")
    info = ff.ffmpeg_info(settings)
    print(f"          {info['version']}")
    print(f"          filters={info['filters']} flags={info['flags']}")
    for problem in info["problems"]:
        ok = False
        print(f"          PROBLEM: {problem}")
    probe_ok = settings.ffprobe_bin.is_file()
    ok = ok and probe_ok
    print(f"ffprobe : {settings.ffprobe_bin} ({'ok' if probe_ok else 'MISSING'})")
    font = settings.fonts_dir / settings.section("subtitles").get("font_file", "")
    ok = ok and font.is_file()
    print(f"fonts   : {settings.fonts_dir} ({', '.join(p.name for p in settings.fonts_dir.glob('*.ttf'))})"
          + ("" if font.is_file() else f"  MISSING {font.name}"))
    print(f"incoming: {settings.incoming_dir}")
    return exitcodes.OK if ok else exitcodes.CONFIG


def cmd_smoke(settings, keep_frames: bool) -> int:
    from orchestrator.smoke_test import run_smoke_test

    res = run_smoke_test(settings, keep_frames=keep_frames)
    r = res["render"]
    print(f"\nSmoke test {'PASSED' if res['passed'] else 'FAILED'}  ({res['job_id']})")
    print(f"  output       : {res['output']}")
    print(f"  subtitle png : {res['subtitle_check_frame']}")
    print(f"  {res['blender']} | {r['engine']} | view={r['view_transform']} | gpu={r['gpu'].get('renderer', r['gpu'])}")
    print(f"  render       : {r['frames_rendered']} frames, {r['seconds_per_frame']} s/frame "
          f"(blender wall {res['blender_wall_seconds']} s)")
    for c in res["checks"]:
        print(f"  [{'ok' if c['status'] == 'pass' else c['status'].upper()}] {c['id']:<18} {c['detail']}")
    return exitcodes.OK if res["passed"] else exitcodes.QC_FAIL


def collect_targets(settings, paths: list[str], check_all: bool) -> list[Path]:
    """PATH arguments as given, plus (--all) every sub-folder of assets/incoming/; bare files there are skipped."""
    targets = [Path(p).expanduser().resolve() for p in paths]
    if check_all:
        incoming = settings.incoming_dir
        entries = sorted(incoming.iterdir()) if incoming.is_dir() else []
        for p in entries:
            if p.name.startswith(".") or p.name == "README.md":
                continue
            if p.is_dir():
                targets.append(p.resolve())
            else:
                print(f"skipping {p.name}: --all checks sub-folders only; move it into its own folder "
                      f"{incoming}/<name>/ with a source.yaml")
    return list(dict.fromkeys(targets))


def cmd_check_character(settings, paths: list[str], check_all: bool) -> int:
    from orchestrator.character_check import check_many, exit_code

    targets = collect_targets(settings, paths, check_all)
    missing = [t for t in targets if not t.exists()]
    if missing:
        print("Not found: " + ", ".join(map(str, missing)), file=sys.stderr)
        return exitcodes.USAGE
    if not targets:
        print("Nothing to check. Pass a folder/file/.zip or use --all.", file=sys.stderr)
        return exitcodes.USAGE
    return exit_code(check_many(settings, targets))


def _on_sigterm(signum, frame):  # run the same cleanup as Ctrl-C (kills Blender's process group)
    sys.exit(128 + signum)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="studio", description="Hindi 3D animation studio")
    parser.add_argument("--smoke-test", action="store_true", help="alias for the smoke-test subcommand")
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("doctor", help="show resolved binaries and versions")
    sp = sub.add_parser("smoke-test", help="P0 headless render -> MP4 -> QC")
    sp.add_argument("--keep-frames", action="store_true")
    cc = sub.add_parser("check-character", help="grade downloaded characters")
    cc.add_argument("paths", nargs="*")
    cc.add_argument("--all", action="store_true", help="check every sub-folder of assets/incoming/")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:  # argparse: --help is 0, bad arguments are 2 (USAGE)
        return exc.code if isinstance(exc.code, int) else exitcodes.USAGE

    try:
        if signal.getsignal(signal.SIGTERM) == signal.SIG_DFL:
            signal.signal(signal.SIGTERM, _on_sigterm)
    except ValueError:  # not the main thread
        pass
    try:
        settings = load_settings()
        if args.smoke_test or args.cmd == "smoke-test":
            return cmd_smoke(settings, getattr(args, "keep_frames", False))
        if args.cmd == "doctor":
            return cmd_doctor(settings)
        if args.cmd == "check-character":
            return cmd_check_character(settings, args.paths, args.all)
    except StageError as exc:
        print(f"ERROR [{exc.code}]: {exc}", file=sys.stderr)
        return exc.code
    except Exception:  # noqa: BLE001 - anything else is an orchestrator bug (C§2: 70)
        traceback.print_exc()
        print(f"ERROR [{exitcodes.INTERNAL}]: internal error (traceback above)", file=sys.stderr)
        return exitcodes.INTERNAL
    parser.print_help()
    return exitcodes.USAGE


if __name__ == "__main__":
    sys.exit(main())
