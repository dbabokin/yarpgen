"""Run the regression on the actual x64 compiler installations on a Windows runner."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "toolset-results"


def installations():
    vswhere = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
    instances = json.loads(subprocess.check_output([vswhere, "-all", "-prerelease", "-products", "*",
                                                   "-utf8", "-format", "json"]).decode("utf-8-sig"))
    found = []
    for instance in instances:
        base = Path(instance["installationPath"])
        for compiler in sorted(base.glob("VC/Tools/MSVC/*/bin/Hostx64/x64/cl.exe")):
            folder = compiler.parents[3].name
            print(f"INSTALLED {instance['displayName']} {instance['installationVersion']} {compiler}", flush=True)
            if re.fullmatch(r"\d+(?:\.\d+)+", folder):
                found.append((tuple(map(int, folder.split("."))), base, compiler))
    return sorted(found, key=lambda item: item[0])


def tool_env(tool):
    _, base, compiler = tool
    # Run the vendor's environment setup, then verify which cl.exe it selected.
    v = compiler.parents[3].name
    batch = OUT / "get-env.cmd"
    script = base / "VC/Auxiliary/Build/vcvarsall.bat"
    batch.write_text(f'@echo off\ncall "{script}" x64 -vcvars_ver={v} >nul || exit /b 1\nset\n')
    command = subprocess.check_output(["cmd.exe", "/d", "/u", "/c", str(batch)])
    env = dict(line.split("=", 1) for line in command.decode("utf-16-le").splitlines() if "=" in line and not line.startswith("="))
    env = {k.upper(): val for k, val in env.items()}
    selected = shutil.which("cl.exe", path=env["PATH"])
    if not selected or not Path(selected).samefile(compiler):
        raise RuntimeError(f"Expected {compiler}, selected {selected}")
    return env


def probe(tool, source, whole_project):
    _, base, compiler = tool
    folder = compiler.parents[3].name
    dest = OUT / (base.name + "-" + folder)
    dest.mkdir(parents=True, exist_ok=True)
    env = tool_env(tool)
    results = []
    for opt in ("Od", "O2"):
        cmd = [str(compiler), "/nologo", "/Bv", "/EHsc", "/std:c++17", "/" + opt,
               str(source), "/Fe:case.exe"]
        log = subprocess.run(cmd, cwd=dest, env=env, capture_output=True, text=True, errors="replace")
        (dest / ("compiler-" + opt + ".txt")).write_text(log.stdout + log.stderr, encoding="utf-8")
        print(log.stdout + log.stderr, flush=True)
        log.check_returncode()
        test = subprocess.run([dest / "case.exe"], cwd=dest, env=env, capture_output=True, text=True)
        print(f"STANDALONE {folder} /{opt} rc={test.returncode} {test.stdout.strip()}", flush=True)
        results.append([opt, test.returncode, test.stdout.strip()])
    if whole_project:
        bld = ROOT / ("build-" + folder)
        subprocess.run(["cmake", "-S", str(ROOT), "-B", str(bld), "-G", "Ninja",
                        "-DCMAKE_CXX_COMPILER:FILEPATH=" + str(compiler), "-DCMAKE_BUILD_TYPE=Release"], env=env, check=True)
        subprocess.run(["cmake", "--build", str(bld), "--parallel", "4"], env=env, check=True)
        for test in ("type_test", "data_test", "expr_test", "gen_test"):
            run = subprocess.run([bld / (test + ".exe")], cwd=dest, env=env, capture_output=True, text=True, errors="replace")
            print(f"YARPGEN {folder} {test} rc={run.returncode}", flush=True)
            if run.returncode:
                print((run.stdout + run.stderr)[-600:], flush=True)
            results.append([test, run.returncode])
    (dest / "results.json").write_text(json.dumps(results))
    for suffix in ("*.obj", "*.exe"):
        for f in dest.glob(suffix):
            f.unlink()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["compare", "reduce"])
    args, rest = parser.parse_known_args()
    OUT.mkdir(exist_ok=True)
    items = installations()
    if not items:
        raise RuntimeError("No x64 MSVC installations found")
    if args.mode == "reduce":
        tool = next(t for t in reversed(items) if t[0][:2] == (14, 52))
        print(f"REDUCER {tool[2]}", flush=True)
        subprocess.run([sys.executable, ROOT / "diagnostic/minimize_msvc.py", *rest],
                       env=tool_env(tool), cwd=ROOT, check=True)
        return
    source = ROOT / "diagnostic" / ("reduced.cpp" if (ROOT / "diagnostic/reduced.cpp").exists() else "repro_max.cpp")
    for tool in items:
        if tool[0][:2] >= (14, 51):
            probe(tool, source, tool == items[-1])


if __name__ == "__main__":
    main()
