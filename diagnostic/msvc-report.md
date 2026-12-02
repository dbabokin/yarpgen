# MSVC x64 /O2 produces wrong value for nested by-value aggregate selection (19.52 and 19.53 preview)

## Reproduction

Compile the attached `repro.cpp` as C++17 for x64 with `cl /nologo /EHsc /std:c++17 /O2 repro.cpp` and run it. Recompile with `/Od` as a control.

For the attached preprocessed file, run `cl /nologo /TP /EHsc /std:c++17 /O2 repro.i` and run the resulting executable. It was generated with `cl /nologo /TP /P repro.cpp` using each corresponding toolset.

```cpp
#include <cstdio>
#ifdef _MSC_VER
#define NOINLINE __declspec(noinline)
#else
#define NOINLINE __attribute__((noinline))
#endif
struct V {
    unsigned tag; unsigned long long n;
};
bool smaller(V a, V b) { return a.n < b.n; }
NOINLINE unsigned long long result(V p, V s) {
    auto max = [](V a, V b) { return smaller(a, b) ? b : a; };
    V left = p;
    p.n = 65535;
    return max(max(left, p), s).n;
}
int main() {
    auto actual = result({8, 1}, {8, 0});
    std::printf("actual=%llu expected=65535\n", actual);
    return actual != 65535ULL;
}
```

The correct result is `actual=65535 expected=65535` and exit code 0. Both MSVC 19.52.37029.0 and 19.53.36930.0 preview print an incorrect large value and exit 1 with `/O2`. Both print 65535 and exit 0 with `/Od`. The preprocessed `repro.i` reproduces the same difference under both toolsets when compiled with `/TP` and the same flags. One 19.53 `/O2` run printed `actual=140699787989502 expected=65535`.

The source initializes both members of each aggregate. The first selection should choose 65535 over 1. The second should choose 65535 over 0. The wrong value depends on stack placement.

As a cross-check, Apple Clang 21.0.0 on arm64 compiled this source with `-std=c++17 -O2 -fsanitize=undefined -fno-sanitize-recover=all` and produced the expected result without a sanitizer diagnostic.

## Versions and environment

The reduced source fails with MSVC 19.52.37029.0 and 19.53.36930.0 preview, both x64, on Visual Studio Enterprise 2026 18.12.12412.261 Windows Server 2025 GitHub Actions runners. The original YARPGen unit test also fails with 19.53 preview. The exact `cl /Bv` outputs and preprocessed repros from both toolsets are attached.

[Reduced source and preprocessed repro under both toolsets](https://github.com/dbabokin/yarpgen/actions/runs/46779680479) · [YARPGen test under 19.53 preview](https://github.com/dbabokin/yarpgen/actions/runs/46777760319)

## Effect in YARPGen

The same wrong aggregate selection occurs in YARPGen's OpenMP reduction overflow check. A reduction lane reaches 65535, but the optimized helper picks 0 as its maximum. YARPGen then misses possible signed 32-bit overflow. The Windows `expr_test` fails. Changing the helper's parameters from values to `const IRValue&` made the Windows Release tests pass under 19.52.

## Attachments

Attach `repro.cpp`, `repro.i`, `results.json`, and `version-O2.txt` from the verified [19.53 preview artifact](https://github.com/dbabokin/yarpgen/actions/runs/46779680479/artifacts/15557455690). The [19.52 artifact](https://github.com/dbabokin/yarpgen/actions/runs/46779680479/artifacts/15556163616) provides the stable compiler comparison. These artifacts expire after 21 days, so please upload the files to the report itself.
