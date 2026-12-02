"""Build each standalone input with the same x64 MSVC, then print its results."""
from pathlib import Path
import shutil
import subprocess

root = Path.cwd()
inputs = root / "diagnostic"
stage = root / "standalone-sources"
build = root / "standalone-build"
archive = root / "compiler-output"
for directory in (stage, archive):
    directory.mkdir(exist_ok=True)
project = ["cmake_minimum_required(VERSION 3.20)", "project(standalone LANGUAGES CXX)"]
targets = []
for input_file in [inputs / "repro_max.cpp", *sorted((inputs / "mini").glob("*.cpp"))]:
    for mode in ("O2", "Od"):
        target = input_file.stem + "_" + mode
        targets.append(target)
        dest = stage / (target + ".cpp")
        shutil.copyfile(input_file, dest)
        project.extend([f"add_executable({target} {dest.name})",
                        f"target_compile_features({target} PRIVATE cxx_std_17)",
                        f"target_compile_options({target} PRIVATE /{mode} /FAcs)"])
(stage / "CMakeLists.txt").write_text("\n".join(project) + "\n")
subprocess.run(["cmake", "-S", str(stage), "-B", str(build), "-A", "x64"], check=True)
subprocess.run(["cmake", "--build", str(build), "--config", "Release", "--parallel", "4"], check=True)
for target in targets:
    for suffix in (".obj", ".asm"):
        for item in build.rglob(target + suffix):
            shutil.copy2(item, archive / item.name)
    for args in ([], ["--trace"]):
        result = subprocess.run([str(build / "Release" / (target + ".exe")), *args],
                                capture_output=True, text=True)
        print(f"RESULT {target} {args} rc={result.returncode}: {result.stdout.strip()}", flush=True)
