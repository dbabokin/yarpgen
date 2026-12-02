"""Reduce the Windows max miscompile. Run from an x64 MSVC developer environment."""
import argparse
import concurrent.futures
import hashlib
import itertools
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time


HERE = Path(__file__).resolve().parent
SIGNATURE = re.compile(r"(?:reported overflow=(\d+); expected=(\d+)|actual=(\d+) expected=(\d+))")


def observation(result):
    # A build failure, exception, crash, timeout, or missing answer is never interesting.
    matches = list(SIGNATURE.fullmatch(line.strip()) for line in result.stdout.splitlines())
    matches = [m for m in matches if m is not None]
    if len(matches) != 1:
        return None
    a, e = [int(x) for x in matches[0].groups() if x is not None]
    if e not in (1, 65535, 4294836225) or result.returncode != int(a != e):
        return None
    return a, e


def run(args, cwd, seconds):
    try:
        return subprocess.run(args, cwd=cwd, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, encoding="utf-8",
                              errors="replace", timeout=seconds)
    except subprocess.TimeoutExpired:
        return None


class Oracle:
    def __init__(self, compiler, work):
        self.compiler = compiler
        self.work = work

    def __call__(self, source):
        with tempfile.TemporaryDirectory(dir=self.work, prefix="case-") as directory:
            path = Path(directory)
            (path / "test.cpp").write_text(source, encoding="utf-8")
            result = {}
            for flags, name in [("/O2", "optimized"), ("/Od", "unoptimized")]:
                build = run([self.compiler, "/nologo", "/EHsc", "/std:c++17", "/DNDEBUG",
                             flags, "/MD", "/Fe:test.exe", "test.cpp"], path, 25)
                if build is None or build.returncode:
                    return False, f"{flags} compile failed: {build.stdout[-400:] if build else 'timeout'}"
                test = run([str(path / "test.exe")], path, 5)
                obs = observation(test) if test else None
                if not obs:
                    return False, f"{flags} has no usable result"
                result[name] = (test.returncode, *obs)
                if name == "optimized" and obs[0] == obs[1]:
                    return False, f"{flags} correct: {obs}"
                if name == "unoptimized" and (obs[0] != obs[1] or obs[1] != result["optimized"][2]):
                    return False, f"{flags} does not establish the same correct expectation: {obs}"
            return True, result


ATTR = """#ifdef _MSC_VER
#define NOINLINE __declspec(noinline)
#else
#define NOINLINE __attribute__((noinline))
#endif
"""


def generated(loop, proxy, convert, output, arith):
    # Every test in this family has the same independent mathematical oracle.
    # The first lane value is 65535, its second value is 1, the other lane stays zero.
    header = "#include <cstdio>\n" + ATTR
    fields = "    unsigned tag; unsigned long long n; unsigned status;\n"
    extras = ""
    methods = ""
    if proxy:
        methods += "    NOINLINE unsigned long long &value() { return n; }\n"
        extras += "NOINLINE V smaller(V a, V b) { return {0, a.n < b.n, 0}; }\n"
        condition = "smaller(a, b).value()"
    else:
        extras += "NOINLINE bool smaller(V a, V b) { return a.n < b.n; }\n"
        condition = "smaller(a, b)"
    if convert:
        methods += "    NOINLINE V as(unsigned t) const { return {t, t == 4 ? n & 65535 : n, 0}; }\n"
    if arith == "raw":
        update = lambda v: f"{v} = {{8, ({v}.n * inc.n) & 65535, 0}};"
    else:
        if arith == "combined":
            extras += "NOINLINE V step(V a, V b) { return {8, (a.n * b.n) & 65535, 0}; }\n"
        else:
            extras += "NOINLINE V step(V a, V b) { return {8, a.n * b.n, 0}; }\n"
        if convert:
            update = lambda v: f"{v} = step({v}, inc).as(4).as(8);"
        else:
            update = lambda v: f"{v} = step({v}, inc);"
    out = "max(left, right)"
    if output == "first":
        out = "left"
    finish = f"    V selected = {out};\n"
    if output == "product":
        finish += "    return left.n * selected.n;\n"
        expected = 4294836225
    else:
        finish += "    return selected.n;\n"
        expected = 65535
    repeat = "    for (int i = 0; i < count; ++i) {\n" if loop else ""
    indent = "        " if loop else "    "
    return (header + "struct V {\n" + fields + methods + "};\n" + extras
            + "NOINLINE unsigned long long result(V p, V s, V inc, int count) {\n"
            + f"    auto max = [](V a, V b) {{ return {condition} ? b : a; }};\n"
            + "    V left = p, right = s;\n" + repeat
            + indent + update("p") + "\n" + indent + update("s") + "\n"
            + indent + "left = max(left, p);\n" + indent + "right = max(right, s);\n"
            + ("    }\n" if loop else "") + finish + "}\nint main() {\n"
            + "    volatile unsigned inc = 65535;\n"
            + "    auto actual = result({8, 1, 0}, {8, 0, 0}, {8, inc, 0}, 2);\n"
            + f'    std::printf("actual=%llu expected={expected}\\n", actual);\n'
            + f"    return actual != {expected}ULL;\n}}\n")


def families():
    for loop, proxy, output in itertools.product([False, True], [False, True],
                                                   ["first", "max", "product"]):
        for arith, casts in [("combined", False), ("product", True), ("raw", False)]:
            yield f"structural {loop=} {proxy=} {output=} {arith=}", generated(loop, proxy, casts, output, arith)


def candidates(s):
    def edit(name, old, new):
        if old in s:
            yield name, s.replace(old, new)

    def regex(name, pattern, replacement):
        t = re.sub(pattern, replacement, s, flags=re.S)
        if t != s:
            yield name, t

    # Simplifications for the already reduced, defined 24-byte aggregate case.
    if "struct V" in s:
        yield from edit("drop unused count", "V inc, int count)", "V inc)")
        if "V inc, int count)" in s:
            yield "drop count and argument", s.replace("V inc, int count)", "V inc)").replace(", 2);", ");")
        if "V p, V s, V inc)" in s:
            yield "drop unused increment", (s.replace("V p, V s, V inc)", "V p, V s)")
                .replace("    unsigned inc = 65535;\n", "")
                .replace("{8, 0}, {8, inc});", "{8, 0});"))
        if "V p, V s, V inc)" in s and "    unsigned inc = 65535;\n" in s:
            yield "inline increment constant", (s.replace("    unsigned inc = 65535;\n", "")
                .replace("{8, inc}", "{8, 65535}"))
        yield from edit("compare fields directly", "smaller(a, b) ? b : a", "a.n < b.n ? b : a")
        yield from edit("drop comparison helper", "bool smaller(V a, V b) { return a.n < b.n; }\n", "")
        yield from edit("update numeric field", "p = {8, (p.n * inc.n) & 65535, 0};", "p.n = (p.n * inc.n) & 65535;")
        yield from edit("use direct lane value", "p = {8, (p.n * inc.n) & 65535, 0};", "p.n = 65535;")
        yield from edit("drop selected local", "V selected = max(left, right);\n    return selected.n;", "return max(left, right).n;")
        yield from edit("drop right local", "V left = p, right = s;", "V left = p;")
        if "V left = p, right = s;" in s:
            yield "use source argument", s.replace("V left = p, right = s;", "V left = p;").replace("max(left, right)", "max(left, s)")
        yield from edit("omit status field", "unsigned tag; unsigned long long n; unsigned status;", "unsigned tag; unsigned long long n;")
        if "unsigned tag; unsigned long long n; unsigned status;" in s:
            yield "omit status and initializers", (s.replace("unsigned tag; unsigned long long n; unsigned status;", "unsigned tag; unsigned long long n;")
                 .replace("{8, 1, 0}", "{8, 1}").replace("{8, 0, 0}", "{8, 0}")
                 .replace("{8, inc, 0}", "{8, inc}").replace("{8, (p.n * inc.n) & 65535, 0}", "{8, (p.n * inc.n) & 65535}"))
        if "unsigned tag; unsigned long long n; unsigned status;" in s:
            yield "retain only numeric field", (s.replace("unsigned tag; unsigned long long n; unsigned status;", "unsigned long long n;")
                 .replace("{8, 1, 0}", "{1}").replace("{8, 0, 0}", "{0}")
                 .replace("{8, inc, 0}", "{inc}").replace("{8, (p.n * inc.n) & 65535, 0}", "{(p.n * inc.n) & 65535}"))
        yield from edit("drop volatile input", "volatile unsigned inc = 65535;", "unsigned inc = 65535;")
        yield from edit("drop volatile with constexpr input", "volatile unsigned inc = 65535;", "constexpr unsigned inc = 65535;")
        yield from edit("return value directly", "return selected.n;", "return max(left, right).n;")
        yield from edit("remove tag", "unsigned tag; unsigned long long n;", "unsigned long long n;")
        if "unsigned tag; unsigned long long n;" in s:
            yield "remove tag and initializers", (s.replace("unsigned tag; unsigned long long n;", "unsigned long long n;")
                .replace("{8, 1}", "{1}").replace("{8, 0}", "{0}")
                .replace("{8, inc}", "{inc}").replace("{8, 65535}", "{65535}"))
        yield from edit("remove numeric update", "    p.n = 65535;\n", "")
        yield from edit("use direct second value", "    p.n = 65535;", "    p = {8, 65535};")
        yield from edit("combine two maxima", "    left = max(left, p);\n    return max(left, s).n;", "    return max(max(left, p), s).n;")
        yield from edit("return selected field", "    return max(left, s).n;", "    V selected = max(left, s);\n    return selected.n;")
        yield from edit("drop argument name", "V p, V s, V inc)", "V p, V s, V)")
        yield from edit("remove noinline macro", "NOINLINE unsigned long long result", "unsigned long long result")
        if "NOINLINE" not in s.replace("#define NOINLINE", ""):
            yield from regex("drop noinline definition", r"#ifdef _MSC_VER\n#define NOINLINE __declspec\(noinline\)\n#else\n#define NOINLINE __attribute__\(\(noinline\)\)\n#endif\n", "")

    # No deletion touches initialization of a subsequently-read object. Each arithmetic
    # reduction below either preserves the reference answer or is rejected by /Od.
    yield from regex("drop source comments", r"(?m)^//[^\n]*\n", "")
    yield from regex("drop optional trace", r"    if \(trace\)\s*std::printf\(.*?max_other.number\(\)\)\);\n", "")
    yield from edit("remove size assertion", "static_assert(sizeof(Value) == 24 && offsetof(Value, data) == 8);\n", "")
    yield from edit("remove optional trace parameter", ",\n                        bool trace", "")
    yield from edit("simplify main", "int main(int argc, char **)", "int main()")
    # Signature and call must change atomically.
    if "if (trace)" not in s:
        yield "remove runtime trace argument", (s.replace(",\n                        bool trace", "")
             .replace(",\n                              argc > 1", "").replace("int main(int argc, char **)", "int main()"))
    yield from edit("fixed input", "volatile std::uint64_t dynamic_increment = 65535;", "constexpr unsigned dynamic_increment = 65535;")
    yield from edit("select left directly", "max(max_partial, max_serial);", "max_partial;")
    yield from edit("select right directly", "max(max_partial, max_serial);", "max_serial;")
    yield from edit("read selected value", "return (max_partial.convert(promoted) * max_other.convert(promoted)).ub != 0;",
                    "return max_other.number() == 65535;")
    yield from edit("read retained left value", "return (max_partial.convert(promoted) * max_other.convert(promoted)).ub != 0;",
                    "return max_partial.number() == 65535;")
    yield from edit("raw final multiply", "return (max_partial.convert(promoted) * max_other.convert(promoted)).ub != 0;",
                    "return max_partial.number() * max_other.number() > 2147483647;")
    yield from edit("remove overflow fields", """    if (a.type == 5 && product > std::uint64_t(std::numeric_limits<std::int32_t>::max()))
        result.ub = 2;
""", "")
    yield from edit("construct product directly", """    auto product = a.number() * b.number();
    auto result = Value::make(a.type, product);
    return result;""", "    return Value::make(a.type, a.number() * b.number());")
    for old in ("    inc = inc.convert(8);\n", "    inc = inc.convert(8);\n",
                "        max_serial = max(max_serial, serial);\n",
                "        serial = narrow(serial * inc);\n",
                "    if (dest == 5) n = static_cast<std::uint32_t>(n);\n",
                "        if (dest == 5) n = static_cast<std::uint32_t>(n);\n",
                "    Value max_other = max_partial;\n"):
        yield from edit("remove " + old.strip(), old, "")
    yield from edit("one iteration", ", 2, 5", ", 1, 5")
    yield from edit("one iteration", ", 2);", ", 1);")
    yield from regex("unroll a single iteration", r"    for \(std::size_t i = 0; i < iterations; \+\+i\) \{\n(.*?)    \}\n",
                     lambda m: re.sub(r"(?m)^    ", "", m[1]))
    yield from edit("drop widening", ".convert(acc_type).convert(8)", ".convert(acc_type)")
    yield from edit("drop narrow expression", "val.convert(acc_type).convert(8)", "val")
    yield from edit("single conversion", ".convert(4).convert(8)", ".convert(4)")
    yield from edit("direct assignment initial value", "acc.convert(8)", "acc")
    yield from edit("direct aggregate comparison", "(lhs < rhs).predicate()", "lhs.number() < rhs.number()")
    yield from edit("remove abs value proxy", "(lhs < rhs).predicate()", "(lhs < rhs).number()")
    yield from edit("remove ref getter", "smaller(a, b).value()", "smaller(a, b).n")
    yield from edit("direct comparison", "smaller(a, b).value()", "a.n < b.n")
    yield from edit("direct comparison", "smaller(a, b) ?", "a.n < b.n ?")
    yield from edit("return existing max", "max(left, right);", "left;")
    yield from edit("drop serial max", "        right = max(right, s);\n", "")
    yield from edit("drop serial max", "    right = max(right, s);\n", "")
    yield from regex("drop single-use right lane computation", r"(?m)^((?:    )+)s = (?:step\(s, inc\)[^;]*|\{8, [^;]+);\n", "")
    yield from edit("raw getter", "unsigned long long &value()", "unsigned long long value()")
    yield from edit("remove second compare result conversion", "t == 4 ? n & 65535 : n", "n & 65535")
    # Switch storage + its accessors in one step; leave no inactive union members.
    if "unsigned char data[8];" in s:
        yield "typed storage", (s.replace("alignas(8) unsigned char data[8];", "std::uint64_t n;")
            .replace("Value value{type, {}, 0};\n        std::memcpy(value.data, &n, sizeof(n));\n        return value;", "return {type, n, 0};")
            .replace("std::uint64_t n;\n        std::memcpy(&n, data, sizeof(n));\n        return n;", "return n;")
            .replace("unsigned char &predicate() { return data[0]; }", "std::uint64_t &predicate() { return n; }")
            .replace("offsetof(Value, data)", "offsetof(Value, n)"))
    # Try eliminating noinline attributes separately and in combinations. Inlining can
    # change register allocation, so failing candidates are tested again after each pass.
    for m in re.finditer(r"(?m)^([ ]*)NOINLINE (?=[^#\n]+\()", s):
        yield "allow inline " + s[m.end():].split("(")[0].strip(), s[:m.start()] + m[1] + s[m.end():]
    # Drop unused helpers/headers following earlier simplifications. Compiling each
    # candidate enforces that signatures remain valid.
    for symbol in ["predicate", "operator<", "operator*", "smaller", "value", "as", "step"]:
        pattern = r"(?m)^([ ]*)(?:NOINLINE )?(?:static )?[\w: &*]+ " + re.escape(symbol) + r"\([^\n]*?\)(?: const)? \{[^{}]*?\}\n"
        yield from regex("remove unused " + symbol, pattern, "")
    for header in ["cstddef", "cstdint", "cstring", "limits"]:
        yield from edit("drop unused header " + header, f"#include <{header}>\n", "")
    for old, new in [("std::size_t iterations", "int iterations"), ("std::size_t i", "int i"),
                     ("std::uint64_t", "unsigned long long"), ("std::uint32_t", "unsigned"),
                     ("static_cast<std::uint16_t>(n)", "n & 65535"),
                     ("        unsigned long long n;\n        std::memcpy", "        unsigned long long n;\n        std::memcpy")]:
        yield from edit("simplify type", old, new)


def find_compiler(name):
    if os.name == "nt" and (not shutil.which(name) or not os.environ.get("INCLUDE") or not os.environ.get("LIB")):
        # Work both after VsDevCmd.bat and directly in actions/windows-latest PowerShell.
        vswhere = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
        result = subprocess.run([str(vswhere), "-latest", "-products", "*", "-requires",
                                 "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property",
                                 "installationPath"], check=True, capture_output=True, text=True)
        vcvars = Path(result.stdout.strip()) / "VC/Auxiliary/Build/vcvars64.bat"
        if not vcvars.is_file():
            raise RuntimeError(f"Missing x64 Visual C++ build environment: {vcvars}")
        # /u makes the built-in SET output UTF-16LE even when user paths contain Unicode.
        command = f'cmd.exe /d /u /s /c ""{vcvars}" >nul && set"'
        environment = subprocess.run(command, check=True, capture_output=True).stdout.decode("utf-16-le")
        for line in environment.splitlines():
            if "=" in line and not line.startswith("="):
                key, value = line.split("=", 1)
                os.environ[key] = value
    compiler = shutil.which(name)
    if not compiler:
        raise RuntimeError(f"Cannot locate compiler: {name}")
    return os.path.abspath(compiler)


def cost(s):
    # Prioritize C++ tokens, retaining original layout, variable names and readability.
    tokens = re.findall(r"\w+|[^\w\s]", s)
    return len(tokens), len(s)


def clean(s):
    return re.sub(r"\n\n\n+", "\n\n", s).strip() + "\n"


def key(s):
    return hashlib.sha256(s.encode()).digest()


def report(path, source, info, history):
    path.mkdir(parents=True, exist_ok=True)
    (path / "repro.cpp").write_text(source, encoding="utf-8")
    (path / "verification.txt").write_text(
        "Each result is [exit code, actual, expected].\n" + json.dumps(info, indent=2)
        + "\n\n" + "\n".join(history) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=HERE / "repro_max.cpp")
    parser.add_argument("--verify", type=Path, help="only verify this exact candidate in both modes")
    parser.add_argument("--compiler", default="cl", help="cl.exe path or executable name")
    parser.add_argument("--out", type=Path, default=Path("build/reduced"))
    parser.add_argument("--seconds", type=int, default=230)
    parser.add_argument("--jobs", type=int, default=3)
    args = parser.parse_args()
    compiler = find_compiler(args.compiler)
    source = (args.verify or args.source).read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="msvc-max-") as scratch:
        oracle = Oracle(compiler, scratch)
        ok, baseline = oracle(source)
        print("Baseline:", baseline, flush=True)
        if not ok:
            raise SystemExit("Input did not reproduce the known optimized/unoptimized difference")
        if args.verify:
            return
        best, history = source, ["original"]
        report(args.out, best, baseline, history)
        expires = time.monotonic() + max(5, args.seconds)
        seen = {key(source): (ok, baseline)}
        workers = min(max(args.jobs, 1), 12)

        def search_round(entries, pool):
            nonlocal best, history
            before = best
            items = []
            pending_hashes = set()
            for name, candidate in entries:
                candidate = clean(candidate)
                digest = key(candidate)
                if cost(candidate) >= cost(before) or digest in pending_hashes:
                    continue
                items.append((name, candidate, digest))
                pending_hashes.add(digest)
            items.sort(key=lambda item: cost(item[1]))
            for i in range(0, len(items), workers):
                if time.monotonic() >= expires:
                    break
                batch = items[i:i + workers]
                todo = {digest: pool.submit(oracle, candidate) for _, candidate, digest in batch
                        if digest not in seen}
                for digest, future in todo.items():
                    seen[digest] = future.result()
                for name, candidate, digest in batch:
                    ok, evidence = seen[digest]
                    if ok and cost(candidate) < cost(best):
                        best = candidate
                        history = history + [name]
                        report(args.out, best, evidence, history)
                        print(f"Accepted {name}: {len(best.splitlines())} lines, {cost(best)[0]} tokens",
                              evidence, flush=True)
                # The sorted batch already produced the smallest surviving candidate
                # tested in this round. Iterate from it and keep time for another pass.
                if best != before:
                    break
            return best != before

        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            # Try deliberately simple whole programs and known standalone cases before
            # shrinking the best confirmed failure under the exact same compiler.
            seeds = list(families())
            seeds += [(p.name, p.read_text()) for p in sorted((HERE / "mini").glob("*.cpp"))]
            search_round(seeds, pool)
            for _ in range(80):
                if time.monotonic() >= expires or not search_round(candidates(best), pool):
                    break
        ok, final = oracle(best)
        if not ok:
            raise SystemExit(f"Final verification failed: {final}")
        report(args.out, best, final, history)
        print(f"Final: {args.out / 'repro.cpp'} ({len(best.splitlines())} lines, "
              f"{cost(best)[0]} tokens, {len(seen)} distinct cases); {final}", flush=True)


if __name__ == "__main__":
    main()
