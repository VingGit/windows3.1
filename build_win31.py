#!/usr/bin/env python3
"""Build the Windows 3.1 CD source in an isolated DOSBox-X workspace."""

import argparse
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from types import ModuleType
from urllib.request import urlopen
from zipfile import ZipFile


REPO = Path(__file__).resolve().parent
BUILD = REPO / "build"
DRIVE_D = BUILD / "d"
RUN = BUILD / "run"
WINDOWS = RUN / "WINDOWS"
DOSBOX_VERSION = "2026.12.01"
DOSBOX_ARCHIVE = f"dosbox-x-mingw64-{DOSBOX_VERSION}-portable.zip"
DOSBOX_SHA256 = "a4d49ae9807bd09e0672a1687c4291486f778a8f2330d25486e921dbbd79d87f"
DOSBOX_EXE = Path("mingw-build/mingw-sdl2/dosbox-x.exe")
EMULATOR_FLAGS = ["-fastlaunch", "-nopromptfolder", "-nogui"]


def stage_sources():
    image = REPO / "Win31.bin"
    size = image.stat().st_size
    if size < 19 * 2352 or size % 2352:
        raise ValueError("Win31.bin must be the full CD image. Run git lfs pull if it is an LFS pointer.")
    stamp = DRIVE_D / ".cd-source"
    signature = f"{size} {image.stat().st_mtime_ns}\n"
    staged = DRIVE_D.exists()
    if staged and (not stamp.is_file() or stamp.read_text(encoding="ascii") != signature):
        raise ValueError("Move build/d aside to stage a fresh copy of the CD image.")
    if staged and (DRIVE_D / "_CD").is_dir():
        return

    print("Extracting source from Win31.bin", flush=True)
    staging = Path(tempfile.mkdtemp(prefix="cd-", dir=BUILD))
    with image.open("rb") as disc:
        def read_extent(sector, length):
            count = (length + 2047) // 2048
            disc.seek(sector * 2352)
            data = disc.read(count * 2352)
            if len(data) != count * 2352:
                raise ValueError(f"Truncated CD extent at sector {sector}")
            payload = b"".join(data[offset + 16:offset + 2064] for offset in range(0, len(data), 2352))
            return payload[:length]

        def entries(extent, length):
            directory = read_extent(extent, length)
            for block in range(0, length, 2048):
                offset = block
                while offset < min(block + 2048, length) and directory[offset]:
                    record = directory[offset:offset + directory[offset]]
                    offset += len(record)
                    identifier = record[33:33 + record[32]]
                    if identifier in (b"\0", b"\1"):
                        continue
                    name = re.sub(r";\d+$", "", identifier.decode("utf-16be")).rstrip(".")
                    if not name or Path(name).name != name or re.search(r"[\\/:*?\"<>|]", name):
                        raise ValueError(f"Invalid CD filename {name!r}")
                    yield name, struct.unpack_from("<I4xI", record, 2), record[25], record[18:25]

        def extract(path, location, flags, date):
            if flags & 2:
                path.mkdir()
                for name, child_location, child_flags, child_date in entries(*location):
                    extract(path / name, child_location, child_flags, child_date)
            else:
                if flags & 128:
                    raise ValueError(f"Unsupported multi-extent file {path.name}")
                with path.open("xb") as output:
                    output.write(read_extent(*location))
            if date[0] and date[1]:
                offset = int.from_bytes(date[6:7], "little", signed=True) * 15
                zone = timezone(timedelta(minutes=offset))
                modified = datetime(date[0] + 1900, *date[1:6], tzinfo=zone).timestamp()
                os.utime(path, (modified, modified))

        descriptor = read_extent(18, 2048)
        if descriptor[:6] != b"\x02CD001" or descriptor[88:91] != b"%/@":
            raise ValueError("Win31.bin does not contain the expected Joliet directory.")
        root = struct.unpack_from("<I4xI", descriptor, 158)
        root_entries = list(entries(*root))
        collection = next(location for name, location, _, _ in root_entries if name.lower() == "win31")
        extras = staging / "_CD"
        extras.mkdir()
        for name, location, flags, date in entries(*collection):
            if name.upper() in {"WIN31", "SONIC"}:
                if not staged:
                    extract(staging / name.upper(), location, flags, date)
            else:
                extract(extras / name, location, flags, date)
        for name, location, flags, date in root_entries:
            if name.lower() != "win31":
                extract(extras / name, location, flags, date)
    if staged:
        extras.rename(DRIVE_D / extras.name)
        staging.rmdir()
    else:
        (staging / stamp.name).write_text(signature, encoding="ascii")
        staging.rename(DRIVE_D)


def find_emulator(explicit):
    if explicit:
        executable = shutil.which(explicit) or str(Path(explicit).resolve(strict=True))
        return Path(executable).resolve()
    if os.name != "nt":
        executable = shutil.which("dosbox-x")
        if not executable:
            raise ValueError("Install DOSBox-X or pass its executable path using --dosbox.")
        return Path(executable).resolve()

    tools = BUILD / "tools" / "dosbox-x"
    emulator = tools / DOSBOX_EXE
    if not emulator.is_file():
        archive = BUILD / DOSBOX_ARCHIVE
        if not archive.exists():
            print(f"Downloading portable DOSBox-X {DOSBOX_VERSION} into build/", flush=True)
            base_url = "https://github.com/joncampbell123/dosbox-x/releases/download"
            url = f"{base_url}/dosbox-x-v{DOSBOX_VERSION}/{DOSBOX_ARCHIVE}"
            partial = archive.with_suffix(".part")
            with urlopen(url, timeout=60) as response, partial.open("wb") as output:
                shutil.copyfileobj(response, output)
            partial.replace(archive)
        with archive.open("rb") as package:
            if hashlib.file_digest(package, "sha256").hexdigest() != DOSBOX_SHA256:
                raise ValueError(f"SHA-256 mismatch. Move {archive} aside and retry.")
        with ZipFile(archive) as package:
            package.extractall(tools)
    return emulator


def run_dosbox(emulator, conf, timeout, log):
    env = dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy")
    start = time.monotonic()
    with log.open("wb") as output:
        try:
            result = subprocess.run(
                [str(emulator), *EMULATOR_FLAGS, "-conf", str(conf)],
                cwd=BUILD, env=env, stdout=output, stderr=subprocess.STDOUT, timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return -9, time.monotonic() - start, True
    return result.returncode, time.monotonic() - start, False


def dosbox_config(drive_c, commands, drive_d=None, core="dynamic"):
    mounts = [f'mount c "{drive_c}"']
    if drive_d is not None:
        mounts.append(f'mount d "{drive_d}"')
    return (
        "[sdl]\noutput=surface\nautolock=false\n"
        "[dosbox]\nmemsize=32\nmachine=svga_s3\nshell environment size=4096\n"
        f"[cpu]\ncore={core}\ncputype=pentium\ncycles=max\n"
        "[dos]\nxms=true\nems=false\numb=true\nver=6.22\nautomount=false\n"
        "[config]\nfiles=100\n[autoexec]\n"
        + "\n".join(mounts + commands) + "\n"
    )


def probe_emulator(emulator):
    probe = BUILD / "probe"
    probe.mkdir(exist_ok=True)
    marker = probe / "READY.TXT"
    marker.unlink(missing_ok=True)
    conf = probe / "dosbox.conf"
    commands = [r"echo READY > C:\READY.TXT", "exit"]
    conf.write_text(dosbox_config(probe, commands), encoding="utf-8")
    log = probe / "dosbox.log"
    code, _, _ = run_dosbox(emulator, conf, 15, log)
    if code or not marker.is_file():
        raise ValueError(f"DOSBox-X did not start its built-in DOS. Use a standard full build. See {log}.")


def load_readme_builder(readme, emulator):
    # Keep the target lists and dependency staging in the README's build script.
    section = readme.split("## Complete Parallel Build Script", 1)[1]
    script = section.split("```python\n", 1)[1].split("\n```", 1)[0]
    builder = ModuleType("readme_win31_builder")
    sys.modules[builder.__name__] = builder
    old_root = os.environ.get("WIN31_BUILD_ROOT")
    os.environ["WIN31_BUILD_ROOT"] = str(BUILD)
    try:
        exec(compile(script, str(REPO / "README.md"), "exec"), builder.__dict__)
    finally:
        if old_root is None:
            del os.environ["WIN31_BUILD_ROOT"]
        else:
            os.environ["WIN31_BUILD_ROOT"] = old_root

    original_config = builder.make_dosbox_conf

    def make_config(worker, commands, path):
        original_config(worker, commands, path)
        autoexec = path.read_text(encoding="ascii").split("[autoexec]\n", 1)[1].splitlines()[2:]
        path.write_text(dosbox_config(worker, autoexec, DRIVE_D), encoding="utf-8")
        return path

    builder.make_dosbox_conf = make_config
    builder.run_dosbox = lambda conf, timeout_s, stdout_log: run_dosbox(emulator, conf, timeout_s, stdout_log)
    # U4150 is emitted as a warning when LIBW combines duplicated runtime modules.
    builder.ERROR_PATTERNS = [
        re.compile(r"\berror\s+U\d{4}\b.*:", re.I) if item.pattern == r"\bU\d{4}\b.*:" else item
        for item in builder.ERROR_PATTERNS
    ]
    return builder


def prepare_gdi_objects(builder):
    # MASM can loop in GDIOBJ.INC when FONTENG1 is assembled under nested XMSMAKE.
    # Assemble that translation unit directly using the GDI makefile's flags.
    work = BUILD / "gdi-objects"
    work.mkdir(exist_ok=True)
    commands = [r"cd \WIN31\CORE\GDI"]
    variants = [("debug", " -DDEBUG", "FENGDBG"), ("retail", "", "FENGRTL")]
    for _, flag, name in variants:
        (work / f"{name}.OBJ").unlink(missing_ok=True)
        commands.append(
            rf"masm -v -p -I.\{flag} -DINTERNAL -DDOS5=1 -DPMODE -DBUILDDLL -D?DF=1 "
            rf"fonteng1,C:\{name}.OBJ; < D:\NL.TXT > C:\{name}.LOG"
        )
    conf = builder.make_dosbox_conf(work, commands, work / "dosbox.conf")
    code, _, timeout = builder.run_dosbox(conf, 45, work / "dosbox.log")
    if code or timeout:
        raise ValueError(f"GDI font engine assembly failed. See {work / 'dosbox.log'}.")
    for mode, _, name in variants:
        source = work / f"{name}.OBJ"
        log = work / f"{name}.LOG"
        if not source.is_file() or not re.search(rb"^\s*0 Severe\s+Errors", log.read_bytes(), re.M):
            raise ValueError(f"GDI font engine assembly failed. See {log}.")
        target = DRIVE_D / "WIN31" / "core" / "gdi" / mode / "FONTENG1.OBJ"
        shutil.copy2(source, target)


def build_targets(builder, workers):
    builder.ensure_prerequisites()
    print("Stage 1: building prerequisite libraries and headers", flush=True)
    stage1_time, results = builder.build_stage1()
    for result in results:
        if not result["log_bytes"] and result["status"] == "OK":
            result["status"] = "FAIL"
    if any(result["status"] in {"FAIL", "TIMEOUT"} for result in results):
        return stage1_time, 0, results

    prepare_gdi_objects(builder)
    print(f"Stage 2: building Windows targets using {workers} workers", flush=True)
    prerequisites = {"pifedit", "cpwin386", "winmem32"}
    early = [target for target in builder.STAGE2_TARGETS if target.name in prerequisites]
    later = [target for target in builder.STAGE2_TARGETS if target.name not in prerequisites]
    early_time, results_early = builder.build_targets_parallel(early, min(workers, len(early)))
    later_time, results_later = builder.build_targets_parallel(later, workers)
    results.extend(results_early + results_later)
    for result in results[len(builder.STAGE1_TARGETS):]:
        if not result["log_bytes"] or result["dosbox_rc"]:
            if result["status"] != "TIMEOUT":
                result["status"] = "FAIL"
    return stage1_time, early_time + later_time, results


def build_supplements(builder):
    builder.ensure_prerequisites()
    log_dir = DRIVE_D / "WIN31" / "logs"
    kernel_dir = DRIVE_D / "WIN31" / "core" / "kernel"
    kernel_commands = []
    if not (kernel_dir / "retail2" / "KRNL286.EXE").is_file():
        kernel_commands.append('xmsmake /i 286P=1 DEST=RETAIL2 A1FLAGS="-DPROTECTMODE" CFLAGS= BREAK=')
    if not (kernel_dir / "retail3" / "KRNL386.EXE").is_file():
        kernel_commands.append('xmsmake /i 386P=1 DEST=RETAIL3 A1FLAGS="-DPROTECTMODE -DPM386" CFLAGS=-DPM386 BREAK=')
    commands = [r"cd \WIN31\CORE\KERNEL"]
    commands.extend(command + r" < D:\NL.TXT >> D:\WIN31\LOGS\RETAIL.LOG" for command in kernel_commands)
    sound_driver = DRIVE_D / "SONIC" / "mmsound" / "MMSOUND.DRV"
    if not sound_driver.is_file():
        commands.extend([
            r"cd \SONIC\MMSOUND",
            r"set INCLUDE=D:\SONIC\DDK;D:\SONIC\MMSYSTEM;D:\SONIC\RINC;D:\SONIC\INC;D:\WIN31\CORE\INC;D:\WIN31\DEV\INC",
            r"xmsmake /i DEBUG=NO mmsound.drv < D:\NL.TXT > D:\WIN31\LOGS\MMSOUND.LOG",
            "if exist mmsound.drv goto sounddone",
            r"rc -r -z mmsound.rc >> D:\WIN31\LOGS\MMSOUND.LOG",
            r"link /NOPACK/NOD/NOE/MAP/ALIGN:16 libinit+mmsound+utils+mdd_core+sound,mmsound.drv,mmsound.map,libw,mmsound.def; >> D:\WIN31\LOGS\MMSOUND.LOG",
            r"rc -t mmsound.res mmsound.drv >> D:\WIN31\LOGS\MMSOUND.LOG",
            ":sounddone",
        ])
    if len(commands) == 1:
        return
    conf = builder.make_dosbox_conf(BUILD / "c", commands, BUILD / "confs" / "finish.conf")
    code, _, timeout = builder.run_dosbox(conf, 600, log_dir / "finish.out")
    if timeout or code:
        raise ValueError(f"DOSBox-X failed while building retail kernels or MMSOUND.DRV. See {log_dir / 'finish.out'}.")


SYSTEM_FILES = {
    "KRNL286.EXE": "core/kernel/retail2",
    "KRNL386.EXE": "core/kernel/retail3",
    "DOSX.EXE": "core/dosx/retail",
    "GDI.EXE": "core/gdi/retail",
    "USER.EXE": "core/user/retail",
    "WIN386.EXE": "win386r",
    "WINOA386.MOD": "win386r",
    "WINOLDAP.MOD": "core/winoldap/woa286rm",
    "DSWAP.EXE": "core/winoldap/swapper",
    "WSWAP.EXE": "core/winoldap/swapper",
    "SYSTEM.DRV": "core/system",
    "VGA.DRV": "drivers/display/4plane/vga",
    "SUPERVGA.DRV": "drivers/display/4plane/svga",
    "KBD.DRV": "drivers/keyboard",
    "KBDUS.DLL": "drivers/keyboard",
    "MOUSE.DRV": "drivers/mouse/801",
    "COMM.DRV": "drivers/comm",
    "VGACOLOR.2GR": "core/winoldap/grabbers/vga/vgacolor",
    "VGA.3GR": "win386r",
    "VGADIB.3GR": "win386r",
    "VGA30.3GR": "win386r",
    "SHELL.DLL": "core/shell/library",
    "MAIN.CPL": "core/shell/control",
    "COMMDLG.DLL": "sdk/commdlg",
    "DDEML.DLL": "sdk/ddeml/retail",
    "OLECLI.DLL": "sdk/ole/client/retail",
    "OLESVR.DLL": "sdk/ole/server/retail",
    "VER.DLL": "sdk/ver",
    "TOOLHELP.DLL": "core/debug/toolhelp",
    "LZEXPAND.DLL": "core/lz/lzexpand",
    "LANGENG.DLL": "core/language",
    "CPWIN386.CPL": "win386r/w386cpl",
    "WINMEM32.DLL": "win386r/winmem32",
    "MORICONS.DLL": "dev/windows",
}
APPLICATION_FILES = (
    "PROGMAN.EXE WINFILE.EXE TASKMAN.EXE CONTROL.EXE PRINTMAN.EXE CALC.EXE CALENDAR.EXE "
    "CARDFILE.EXE CHARMAP.EXE CLIPBRD.EXE CLOCK.EXE NOTEPAD.EXE PACKAGER.EXE PBRUSH.EXE "
    "PBRUSH.DLL RECORDER.EXE RECORDER.DLL SYSEDIT.EXE TERMINAL.EXE WINTUTOR.EXE WRITE.EXE "
    "SOL.EXE WINMINE.EXE PIFEDIT.EXE WINVER.EXE DRWATSON.EXE"
).split()
BOOT_FILES = set((
    "KRNL286.EXE KRNL386.EXE DOSX.EXE GDI.EXE USER.EXE WIN386.EXE SYSTEM.DRV VGA.DRV KBD.DRV "
    "MOUSE.DRV COMM.DRV MMSOUND.DRV VGACOLOR.2GR VGA.3GR SHELL.DLL PROGMAN.EXE "
    "VGASYS.FON VGAFIX.FON VGAOEM.FON DOSAPP.FON"
).split())


def assemble(readme):
    tree = DRIVE_D / "WIN31"
    system = WINDOWS / "SYSTEM"
    system.mkdir(parents=True, exist_ok=True)
    (RUN / "TMP").mkdir(exist_ok=True)
    all_files = defaultdict(list)
    for file in tree.rglob("*"):
        if file.is_file() and file.stat().st_size:
            all_files[file.name.upper()].append(file)

    def select(name, folder):
        choices = all_files[name]
        prefix = tree / folder
        exact = prefix / name
        if exact in choices:
            return exact
        if folder:
            preferred = [path for path in choices if path.is_relative_to(prefix)]
            choices = preferred or choices
        candidates = [path for path in choices if not set(part.lower() for part in path.relative_to(tree).parts[:-1])
                      & {"debug", "debug2", "debug3", "tools", "win386d"}]
        if candidates:
            return min(candidates, key=lambda path: (
                path.relative_to(tree).parts[0] in {"build", "dev"},
                "retail" not in path.relative_to(tree).parts,
                -path.stat().st_mtime,
                str(path).lower(),
            ))

    missing = []
    installed = {}

    def install(name, destination, source):
        if source is None or not source.is_file() or not source.stat().st_size:
            missing.append(name)
            return
        target = destination / ("KEYBOARD.DRV" if name == "KBD.DRV" else name)
        shutil.copy2(source, target)
        installed[str(target.relative_to(WINDOWS))] = str(source.relative_to(BUILD))

    for name, folder in SYSTEM_FILES.items():
        install(name, system, select(name, folder))
    install("MMSOUND.DRV", system, DRIVE_D / "SONIC" / "mmsound" / "MMSOUND.DRV")
    for name in APPLICATION_FILES:
        install(name, WINDOWS, select(name, ""))
    for name in sorted(all_files):
        extension = Path(name).suffix
        if extension in {".FON", ".FOT", ".TTF", ".HLP", ".SCR", ".BMP"}:
            source = select(name, "apps/wallpape" if extension == ".BMP" else "")
            if source is None:
                continue
            if extension == ".BMP" and not source.is_relative_to(tree / "apps" / "wallpape"):
                continue
            if extension == ".FOT" and not (source.parent.name == "windows" or source.parent.name == "nodebug"):
                continue
            install(name, system if extension in {".FON", ".FOT", ".TTF"} else WINDOWS, source)

    setup = tree / "core" / "winoldap" / "setup"
    parts = [setup / "WIN.CNF", setup / "VGALOGO.LGO", setup / "logo" / "VGALOGO.RLE"]
    installed_names = {Path(path).name for path in installed}
    if "KEYBOARD.DRV" in installed_names:
        installed_names.add("KBD.DRV")
    needed = BOOT_FILES - installed_names
    needed.update(part.name for part in parts if not part.is_file() or not part.stat().st_size)
    if needed:
        raise ValueError("Missing Windows boot files: " + ", ".join(sorted(needed)))
    (WINDOWS / "WIN.COM").write_bytes(b"".join(part.read_bytes() for part in parts))
    for name in ("SYSTEM.INI", "WIN.INI", "PROGMAN.INI"):
        match = re.search(rf"\*\*`WINDOWS\\{re.escape(name)}`\*\*\n```ini\n(.*?)\n```", readme, re.S)
        (WINDOWS / name).write_bytes((match[1].replace("\n", "\r\n") + "\r\n").encode("ascii"))
    return installed, sorted(set(missing))


def write_boot_configs():
    for mode, option in (("standard", "/S"), ("enhanced", "/3")):
        commands = [
            "c:", r"set PATH=Z:\;C:\WINDOWS;C:\WINDOWS\SYSTEM", r"set TEMP=C:\TMP",
            r"set TMP=C:\TMP", r"cd \WINDOWS", f"win {option}",
        ]
        (BUILD / f"boot-{mode}.conf").write_text(dosbox_config(RUN, commands, core="normal"), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dosbox", help="path to a full DOSBox-X executable")
    parser.add_argument("--workers", type=int, default=8, choices=range(1, 9), metavar="1-8")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--stage-only", action="store_true", help="extract the CD source for browsing")
    action.add_argument("--assemble-only", action="store_true", help="assemble an existing compiled tree")
    action.add_argument("--boot", choices=["standard", "enhanced"], help="launch an existing build in DOSBox-X")
    args = parser.parse_args()
    if sys.version_info < (3, 12):
        parser.error("The README build script requires Python 3.12 or later.")
    try:
        if BUILD.resolve().parent != REPO or BUILD.is_symlink():
            raise ValueError("build/ must be a directory inside the repository.")
        BUILD.mkdir(exist_ok=True)
        if args.boot:
            if not (WINDOWS / "WIN.COM").is_file():
                raise ValueError("Build Windows before using --boot.")
            write_boot_configs()
            emulator = find_emulator(args.dosbox)
            conf = BUILD / f"boot-{args.boot}.conf"
            return subprocess.call([str(emulator), *EMULATOR_FLAGS, "-conf", str(conf)], cwd=BUILD)
        stage_sources()
        if args.stage_only:
            print(f"Staged source: {DRIVE_D}")
            return 0
        emulator = find_emulator(args.dosbox)
        probe_emulator(emulator)
        readme = (REPO / "README.md").read_text(encoding="utf-8-sig")
        builder = load_readme_builder(readme, emulator)
        report_path = BUILD / "build_report.json"
        if args.assemble_only:
            report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else {}
        else:
            stage1, stage2, results = build_targets(builder, args.workers)
            report = {
                "stage1_seconds": round(stage1, 2), "stage2_seconds": round(stage2, 2),
                "results": {entry["name"]: entry for entry in results},
            }
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        if not args.assemble_only and any(entry["status"] in {"FAIL", "TIMEOUT"} for entry in report["results"].values()):
            raise ValueError(f"Some build targets failed. See {report_path}.")
        build_supplements(builder)
        installed, missing = assemble(readme)
        write_boot_configs()
        report.update(installed=installed, missing_optional_files=missing)
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"Assembled {len(installed) + 4} files in {WINDOWS}")
        if missing:
            print("Optional files unavailable: " + ", ".join(missing))
        return 0
    except (OSError, ValueError) as error:
        print(f"Build error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
