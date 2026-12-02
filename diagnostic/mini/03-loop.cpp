// Two maxima, by-value ternary, ordinary bool comparison.
#include <cstdio>
#ifdef _MSC_VER
#define NOINLINE __declspec(noinline)
#else
#define NOINLINE __attribute__((noinline))
#endif
struct Value { unsigned tag; unsigned long long n; unsigned status; };
NOINLINE bool smaller(Value a, Value b) { return a.n < b.n; }
NOINLINE Value next(Value a, unsigned k) { a.n = (a.n * k) & 65535; return a; }
NOINLINE unsigned long long result(Value a, Value b, unsigned k, int count) {
    auto max = [](Value x, Value y) { return smaller(x, y) ? y : x; };
    Value left = a, right = b;
    for (int i = 0; i < count; ++i) {
        a = next(a, k); b = next(b, k);
        left = max(left, a); right = max(right, b);
    }
    Value c = max(left, right);
    return left.n * c.n;
}
int main() {
    volatile unsigned k = 65535;
    auto actual = result({8, 1, 0}, {8, 0, 0}, k, 2);
    std::printf("actual=%llu expected=4294836225\n", actual);
    return actual != 4294836225ULL;
}
