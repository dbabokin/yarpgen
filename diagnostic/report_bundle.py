"""Capture MSVC version, preprocessing, and both optimization results for a report."""
import json
import re
import shutil
import subprocess
from pathlib import Path

from toolsets import installations, tool_env


root = Path(__file__).resolve().parents[1]
out = root / "build" / "msvc-report"
out.mkdir(parents=True, exist_ok=True)
compiler_version, _, compiler = next(
    item for item in reversed(installations()) if item[0][:2] == (14, 52)
)
environment = tool_env((compiler_version, compiler.parents[6], compiler))
shutil.copy2(root / "diagnostic/msvc_report_repro.cpp", out / "repro.cpp")


def command(args):
    result = subprocess.run(
        args, cwd=out, env=environment, capture_output=True, text=True,
        errors="replace"
    )
    print(" ".join(str(arg) for arg in args), flush=True)
    print(result.stdout + result.stderr, flush=True)
    if result.returncode:
        raise RuntimeError(f"Command failed with exit code {result.returncode}")
    return result.stdout + result.stderr


command([compiler, "/nologo", "/TP", "/P", "repro.cpp"])
if not (out / "repro.i").exists():
    raise RuntimeError("MSVC did not generate repro.i")

results = {}
for source in ("repro.cpp", "repro.i"):
    for optimization in ("O2", "Od"):
        executable = f"{source.replace('.', '-')}-{optimization}.exe"
        version_output = command([
            compiler, "/nologo", "/Bv", "/TP", "/EHsc", "/std:c++17",
            "/" + optimization, source, "/Fe:" + executable
        ])
        run = subprocess.run(
            [out / executable], cwd=out, env=environment,
            capture_output=True, text=True, errors="replace"
        )
        output = run.stdout + run.stderr
        print(f"RESULT {source} /{optimization}: exit={run.returncode} {output.strip()}", flush=True)
        found = re.fullmatch(r"actual=(\d+) expected=65535", output.strip())
        valid = found is not None and (
            (optimization == "Od" and int(found[1]) == 65535 and run.returncode == 0)
            or (optimization == "O2" and int(found[1]) != 65535 and run.returncode == 1)
        )
        results[f"{source} /{optimization}"] = {
            "exit_code": run.returncode, "output": output.strip(), "verified": valid
        }
        (out / f"version-{optimization}.txt").write_text(version_output)
        (out / executable).unlink()
        if not valid:
            raise RuntimeError(f"The expected compiler difference did not reproduce for {source} /{optimization}")
(out / "results.json").write_text(json.dumps(results, indent=2))
