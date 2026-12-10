"""Build every sensor ID and the gateway from one source snapshot; never flash.

Usage: python tools/build_fleet.py --parallel 2 --jobs 8
Artifacts/logs/manifest: data/firmware/oselm_v4/
The shared linker hook supports ordinary builds from Windows Unicode paths.
"""
import argparse
import concurrent.futures
import configparser
import datetime
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
VERSION = "oselm_v4"
GROUPS = ("distance", "hwt901b", "environment", "temphum", "water")
ENVIRONMENTS = [f"node_{group}_{n}" for group in GROUPS for n in (1, 2, 3)] + ["gateway"]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sources():
    paths = [ROOT / "platformio.ini", ROOT / "tools/platformio_relative_map.py",
             ROOT / "tools/build_fleet.py", *sorted((ROOT / "include").glob("*.h")),
             *sorted((ROOT / "src").glob("*.cpp"))]
    return {p.relative_to(ROOT).as_posix(): digest(p) for p in paths}


def validate_environments():
    config = configparser.ConfigParser(interpolation=None)
    config.read(ROOT / "platformio.ini", encoding="utf-8-sig")
    for index, name in enumerate(ENVIRONMENTS):
        flags = config[f"env:{name}"]["build_flags"]
        node_id = 240 if name == "gateway" else index + 1
        if not re.search(rf"-DNODE_ID={node_id}(?:\s|$)", flags):
            raise RuntimeError(f"Incorrect node ID: {name}")
        if name != "gateway" and not re.search(rf"-DNODE_SLOT_INDEX={index}(?:\s|$)", flags):
            raise RuntimeError(f"Incorrect slot: {name}")
        if "${env.build_flags}" not in flags:
            raise RuntimeError(f"Shared build flags missing: {name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parallel", type=int, choices=(1, 2, 3), default=2)
    parser.add_argument("--jobs", type=int, default=8)
    parser.add_argument("--compile-only", action="store_true",
                        help="Compile every project source for every ID; do not link/export firmware")
    parser.add_argument("--link-env", action="append", choices=ENVIRONMENTS, default=[],
                        help="With --compile-only, additionally link/export this representative environment")
    args = parser.parse_args()
    if args.link_env and not args.compile_only:
        parser.error("--link-env is only needed with --compile-only")
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    validate_environments()
    platformio = shutil.which("pio") or shutil.which("platformio")
    if not platformio:
        candidate = Path.home() / ".platformio/penv/Scripts/platformio.exe"
        if candidate.is_file():
            platformio = str(candidate)
    if not platformio:
        raise SystemExit("PlatformIO executable not found")
    snapshot = sources()
    output = ROOT / "data/firmware" / VERSION
    output.mkdir(parents=True, exist_ok=True)
    # Invalidate an old success manifest before starting another build.
    manifest = output / ("validation_manifest.json" if args.link_env else
                         "compile_manifest.json" if args.compile_only else "manifest.json")
    manifest.unlink(missing_ok=True)
    def build(name):
        full_build = not args.compile_only or name in args.link_env
        log = output / f"{name}{'_compile' if args.compile_only else ''}.log"
        command = [platformio, "run", "--disable-auto-clean", "-e", name, "-j", str(args.jobs)]
        source_files = sorted((ROOT / "src").glob("*.cpp"))
        if not full_build:
            for source in source_files:
                command.extend(["-t", f".pio/build/{name}/src/{source.name}.o"])
        with log.open("wb") as stream:
            result = subprocess.run(command, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT)
        print(f"{name}: {'SUCCESS' if result.returncode == 0 else 'FAILED'}", flush=True)
        if result.returncode:
            raise RuntimeError(f"Build failed; see {log}")
        if not full_build:
            return {"environment": name, "node_id": 240 if name == "gateway" else
                    ENVIRONMENTS.index(name) + 1, "validation": "project_sources_only",
                    "compiled_sources": [s.name for s in source_files]}
        target = output / name
        target.mkdir(exist_ok=True)
        images = {}
        for filename in ("firmware.bin", "bootloader.bin", "partitions.bin"):
            source = ROOT / ".pio/build" / name / filename
            shutil.copy2(source, target / filename)
            images[filename] = {"sha256": digest(source), "bytes": source.stat().st_size}
        return {"environment": name, "node_id": 240 if name == "gateway" else
                ENVIRONMENTS.index(name) + 1, "validation": "full_firmware",
                "compiled_sources": [s.name for s in source_files], "images": images}

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.parallel) as executor:
        images = list(executor.map(build, ENVIRONMENTS))
    if sources() != snapshot:
        raise RuntimeError("Firmware sources changed during build; rebuild the whole fleet")
    manifest.write_text(json.dumps({"version": VERSION,
        "validation": "project_sources_with_selected_links" if args.link_env else
                      "project_sources_only" if args.compile_only else "full_firmware",
        "created_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "source_sha256": snapshot, "devices": images,
        "note": "Every project source compiled for every ID; selected environments additionally linked/exported." if args.link_env else
                "Every project C++ source compiled for every ID; firmware linking/export is not included." if args.compile_only else
                "Application images are ID-specific. Flash using the matching PlatformIO environment; no device has been flashed by this script."},
        indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"All 15 sensor nodes + gateway {'compiled' if args.compile_only else 'linked/exported'}. Manifest: {manifest}", flush=True)


if __name__ == "__main__":
    main()
