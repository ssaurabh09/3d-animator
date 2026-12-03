"""Studio CLI.

  python -m orchestrator.main doctor                      # show resolved binaries and versions
  python -m orchestrator.main smoke-test [--keep-frames]  # P0 exit gate (alias: --smoke-test)
  python -m orchestrator.main check-character PATH...     # grade downloaded characters (folders, files or .zip)
  python -m orchestrator.main check-character --all       # grade every sub-folder of assets/incoming/
  python -m orchestrator.main certify-character NAME --face-map MAP --id ID --name-hi NAME   # certify + register (spec §7.4)
  python -m orchestrator.main retarget-clips --character ID        # Mixamo clips -> action library (spec §7.6)
  python -m orchestrator.main make-set ENVIRONMENT_ID               # kit layout -> set .blend + registry (spec §7.7)
  python -m orchestrator.main run-plan PLAN [--format F] [--preset mac]   # plan -> MP4 per format (spec §3.1)
  python -m orchestrator.main motion-reel REEL                      # generated body-motion preview reel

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


def cmd_certify_character(settings, name: str, face_map: str, character_id: str, name_hi: str) -> int:
    from orchestrator.certify_character import certify

    r = certify(settings, name, face_map, character_id, name_hi)
    print(f"\n=== certify {name} as {character_id} (tier {r['tier']}, map {face_map}) ===")
    for ch, c in r["channels"].items():
        print(f"  {ch:<14} bones {c['bones']:>2}  fcurves {c['fcurves']:>2}  moved {c['moved_mm']:>6} mm")
    if r.get("extras"):
        ex = r["extras"]
        print(f"  heights       : eye {ex['heights_m']['eye']} m, head top {ex['heights_m']['head_top']} m")
        print(f"  gaze/head     : {ex['checks']}")
        print(f"  sockets       : {', '.join(ex['sockets'].values())}")
    print(f"  normalize     : {r['normalize']}")
    print(f"  registry      : {r['registry']}")
    print(f"  blend         : {r['saved']}")
    print(f"  contact sheet : {r['contact_sheet']}  (tiles in the channel order above, 6 per row)")
    return exitcodes.OK


def cmd_retarget_clips(settings, character_id: str) -> int:
    from orchestrator.animation import retarget_clips

    r = retarget_clips(settings, character_id)
    print(f"\n=== retarget-clips {character_id} (rig {r['rig']}) ===")
    for c in r["clips"]:
        state = "ok" if not c["error"] and c.get("max_error_deg", 99) <= 1.0 else "FAIL"
        print(f"  [{state:<4}] {c['file']:<18} {c.get('frames', '-'):>4} frames  {c.get('duration_s', '-'):>6} s  "
              f"err {c.get('max_error_deg', '-')}°  loop {c.get('loopable', '-')}  {c['error'] or ''}")
    print(f"  library       : {r.get('library')}")
    print(f"  contact sheet : {r.get('contact_sheet')}")
    return exitcodes.OK if not r["bad"] else exitcodes.QC_FAIL


def cmd_make_set(settings, environment_id: str) -> int:
    from orchestrator.sets import make_set

    r = make_set(settings, environment_id)
    print(f"\n=== make-set {environment_id} ===")
    print(f"  pieces        : {r['pieces']} ({r['masters']} kit models), {r['faces']} faces")
    print(f"  markers       : {', '.join(r['markers'])}; lighting: {', '.join(r['lighting_presets'])}")
    print(f"  textures      : {len(r['textures_scaled'])} downscaled")
    print(f"  blend         : {r['blend']}")
    print(f"  registry      : {r['registry']}")
    return exitcodes.OK


def cmd_run_plan(settings, plan: str, formats: list[str] | None, preset: str) -> int:
    from orchestrator.episode import run_plan

    r = run_plan(settings, Path(plan).resolve(), formats, preset)
    print(f"\n=== run-plan {r['episode_id']} ({r['frame_count']} frames, lipsync_qc {r['lipsync_qc']}) ===")
    for f, x in r["formats"].items():
        print(f"  {f:<22} {x['qc']:<4} {x['mp4']}  {' '.join(x['failed'])}")
    return exitcodes.OK if all(x["qc"] == "pass" for x in r["formats"].values()) else exitcodes.QC_FAIL


def cmd_motion_reel(settings, reel: str, preset: str) -> int:
    from orchestrator.episode import make_reel

    r = make_reel(settings, Path(reel).resolve(), preset)
    print(f"\n=== motion-reel {r['reel_id']}: {r['takes']} takes, {r['frames']} frames ===\n  {r['mp4']}")
    return exitcodes.OK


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
    ce = sub.add_parser("certify-character", help="build a checked character's face channels (spec §7.4)")
    ce.add_argument("name", help="folder name under assets/incoming/")
    ce.add_argument("--face-map", required=True, help="config/face_maps/<name>.yaml, e.g. rain_v4")
    ce.add_argument("--id", required=True, help="character_id <name>_<dl|rain|snow|mpfb>_v<n>, e.g. rain_rain_v1")
    ce.add_argument("--name-hi", required=True, help="display name in Devanagari, e.g. मीरा")
    rc = sub.add_parser("retarget-clips", help="bake assets/raw/mixamo/*.fbx onto a certified character (spec §7.6)")
    rc.add_argument("--character", required=True, help="character_id, e.g. meera_rain_v1")
    ms = sub.add_parser("make-set", help="build a set from config/sets/<id>.yaml (spec §7.7)")
    ms.add_argument("environment_id", help="e.g. garden_v1")
    mr = sub.add_parser("motion-reel", help="render a generated body-motion preview reel")
    mr.add_argument("reel", help="e.g. config/reels/body_reel_v1.yaml")
    mr.add_argument("--preset", default="mac")
    rp = sub.add_parser("run-plan", help="render a hand-written plan to MP4 per format")
    rp.add_argument("plan", help="e.g. config/plans/p1_meera_hello.yaml")
    rp.add_argument("--format", action="append", dest="formats", help="only this format (repeatable)")
    rp.add_argument("--preset", default="mac", help="render preset from settings.yaml (default mac)")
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
        if args.cmd == "retarget-clips":
            return cmd_retarget_clips(settings, args.character)
        if args.cmd == "motion-reel":
            return cmd_motion_reel(settings, args.reel, args.preset)
        if args.cmd == "run-plan":
            return cmd_run_plan(settings, args.plan, args.formats, args.preset)
        if args.cmd == "make-set":
            return cmd_make_set(settings, args.environment_id)
        if args.cmd == "certify-character":
            return cmd_certify_character(settings, args.name, args.face_map, args.id, args.name_hi)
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
