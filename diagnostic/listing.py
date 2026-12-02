"""Capture the exact Release compilation of expr.cpp on the diagnostic checkout.

Run 'python diagnostic/listing.py prepare' from the root before CMake configure,
then 'python diagnostic/listing.py collect' after building the Release expr_test.
Upload build/reduction-listing/ as an artifact for each variant.
"""
import argparse
from pathlib import Path
import re
import shutil
import subprocess


CMAKE = '''
# Compiler listing for the Windows diagnostic job's actual expr.cpp compilation.
if(MSVC)
    file(MAKE_DIRECTORY "${CMAKE_BINARY_DIR}/reduction-listing")
    set_property(SOURCE expr.cpp APPEND PROPERTY COMPILE_OPTIONS
        "/FAcs" "/Fareduction-expr.asm")
endif()
'''

SOURCE_LINE = re.compile(r"^\s*;\s*\d+\s*:\s*(.*)$")
ANCHOR = re.compile(r"\bmax_other\s*=|\bmax_other\s*\(|return\s*\(lhs\s*<\s*rhs\)")
PROC = re.compile(r"^\s*(\S+)\s+PROC\b", re.I)


def read_text(path):
    data = path.read_bytes()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    if b"\x00" in data[:100]:
        return data.decode("utf-16-le", errors="replace")
    return data.decode("utf-8-sig", errors="replace")


def prepare(root):
    project = root / "src" / "CMakeLists.txt"
    if CMAKE.strip() not in project.read_text(encoding="utf-8"):
        with project.open("a", encoding="utf-8") as handle:
            handle.write(CMAKE)


def excerpts(text):
    lines = text.splitlines()
    proc = "<no enclosing PROC>"
    proc_at = []
    anchors = []
    for i, line in enumerate(lines):
        match = PROC.match(line)
        if match:
            proc = match.group(1)
        proc_at.append(proc)
        source = SOURCE_LINE.match(line)
        if source and ANCHOR.search(source[1]):
            anchors.append(i)
    if not anchors:
        # Some toolset versions omit a comment for a fully optimized source line.
        anchors = [i for i, line in enumerate(lines) if PROC.match(line)
                   and "narrowUnsignedProductOverflow" in line]
    ranges = []
    for i in anchors:
        start, end = max(0, i - 38), min(len(lines), i + 90)
        if ranges and start <= ranges[-1][1]:
            ranges[-1][1] = end
            ranges[-1][2].append(i)
        else:
            ranges.append([start, end, [i]])
    chunks = []
    for start, end, found in ranges:
        for i in found:
            chunks.append(f"expr.asm:{i+1} in {proc_at[i]}\n{lines[i]}")
        chunks.extend(f"{i+1:7} {lines[i]}" for i in range(start, end))
        chunks.append("")
    return "\n".join(chunks)


def collect(root, build):
    out = build / "reduction-listing"
    asm = out / "expr.asm"
    out.mkdir(parents=True, exist_ok=True)
    matches = [p for p in root.rglob("reduction-expr.asm") if out not in p.parents]
    if matches:
        shutil.copy2(matches[0], asm)
    if asm.exists():
        listing = read_text(asm)
        excerpt = excerpts(listing)
        (out / "max-excerpt.txt").write_text(excerpt, encoding="utf-8")
        print(f"Assembly listing: {asm} ({asm.stat().st_size:,} bytes)")
    else:
        print("Collecting the compiled object directly.")
    shutil.copy2(root / "src" / "expr.cpp", out / "expr.cpp")
    objects = [obj for obj in build.rglob("expr.obj")
               if "release" in [part.casefold() for part in obj.parts] and out not in obj.parents]
    if len(objects) != 1:
        print(f"Found {len(objects)} Release expr.obj files. Retaining source and assembly.")
        return
    shutil.copy2(objects[0], out / "expr.obj")
    for tlog in objects[0].parent.rglob("CL.command.1.tlog"):
        keep = []
        for record in re.split(r"(?m)(?=^\^)", read_text(tlog)):
            header = record.partition("\n")[0]
            if re.search(r"(?:^|[\\/])expr\.cpp(?:[|\r]|$)", header, re.I):
                keep.append(record)
        if keep:
            (out / "compiler-command.txt").write_text("\n".join(keep), encoding="utf-8")
            break
    # dumpbin from the exact compiler installation used by CMake. This disassembles
    # the object that was linked into expr_test, independent of the /FAcs text.
    for cache in build.glob("CMakeFiles/*/CMakeCXXCompiler.cmake"):
        compiler = re.search(r'(?m)^set\(CMAKE_CXX_COMPILER "([^"]+)"\)', read_text(cache))
        if compiler:
            dumpbin = Path(compiler[1]).with_name("dumpbin.exe")
            if dumpbin.exists():
                with (out / "expr.disasm.txt").open("wb") as handle:
                    status = subprocess.run([str(dumpbin), "/NOLOGO", "/DISASM", str(objects[0])],
                                            stdout=handle).returncode
                print(f"dumpbin exit code {status}")
            break


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "collect"])
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--build", type=Path, default=Path("build"))
    args = parser.parse_args()
    root = args.root.resolve()
    if args.action == "prepare":
        prepare(root)
    else:
        collect(root, (root / args.build).resolve())


if __name__ == "__main__":
    main()
