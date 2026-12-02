// Select between two by-value aggregates. The caller still needs the first.
#include <cstdio>
#ifdef _MSC_VER
#define NOINLINE __declspec(noinline)
#else
#define NOINLINE __attribute__((noinline))
#endif
struct Value { unsigned tag; unsigned long long n; unsigned status; };

NOINLINE bool smaller(Value a, Value b) { return a.n < b.n; }
NOINLINE unsigned long long result(Value a, Value b) {
    auto max = [](Value x, Value y) { return smaller(x, y) ? y : x; };
    Value c = max(a, b);
    return a.n * c.n;
}
int main() {
    volatile unsigned n = 65535;
    auto actual = result({8, n, 0}, {8, 0, 0});
    std::printf("actual=%llu expected=4294836225\n", actual);
    return actual != 4294836225ULL;
}
