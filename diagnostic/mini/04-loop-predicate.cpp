// Full path with typed scalar fields instead of byte storage or arithmetic dispatch.
#include <cstdio>
#ifdef _MSC_VER
#define NOINLINE __declspec(noinline)
#else
#define NOINLINE __attribute__((noinline))
#endif
struct Value {
    unsigned tag; unsigned long long n; unsigned status;
    NOINLINE unsigned long long &value() { return n; }
    NOINLINE Value convert(unsigned t) const { return {t, t == 4 ? n & 65535 : n, 0}; }
};
NOINLINE Value operator<(Value a, Value b) { return {0, a.n < b.n, 0}; }
NOINLINE Value operator*(Value a, Value b) { return {a.tag, a.n * b.n, 0}; }
NOINLINE unsigned long long result(Value first, Value inc, int count) {
    auto max = [](Value a, Value b) { return (a < b).value() ? b : a; };
    Value p{8, 1, 0}, s = first.convert(8), mp = p, ms = s;
    inc = inc.convert(8);
    for (int i = 0; i < count; ++i) {
        p = (p * inc).convert(4).convert(8); s = (s * inc).convert(4).convert(8);
        mp = max(mp, p); ms = max(ms, s);
    }
    Value other = max(mp, ms);
    return (mp.convert(5) * other.convert(5)).n;
}
int main() {
    volatile unsigned n = 65535;
    auto actual = result({4, 0, 0}, {4, n, 0}, 2);
    std::printf("actual=%llu expected=4294836225\n", actual);
    return actual != 4294836225ULL;
}
