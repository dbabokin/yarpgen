// The comparison yields an aggregate temporary with a referenced payload.
#include <cstdio>
#ifdef _MSC_VER
#define NOINLINE __declspec(noinline)
#else
#define NOINLINE __attribute__((noinline))
#endif
struct Value {
    unsigned tag; unsigned long long n; unsigned status;
    NOINLINE unsigned long long &value() { return n; }
};
NOINLINE Value operator<(Value a, Value b) { return {0, a.n < b.n, 0}; }
NOINLINE unsigned long long result(Value a, Value b) {
    auto max = [](Value x, Value y) { return (x < y).value() ? y : x; };
    a = max(b, a);
    Value c = max(a, b);
    return a.n * c.n;
}
int main() {
    volatile unsigned n = 65535;
    auto actual = result({8, n, 0}, {8, 0, 0});
    std::printf("actual=%llu expected=4294836225\n", actual);
    return actual != 4294836225ULL;
}
