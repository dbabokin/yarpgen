#include <cstdio>
#ifdef _MSC_VER
#define NOINLINE __declspec(noinline)
#else
#define NOINLINE __attribute__((noinline))
#endif
struct V {
    unsigned tag; unsigned long long n; unsigned status;
};
bool smaller(V a, V b) { return a.n < b.n; }
NOINLINE unsigned long long result(V p, V s, V inc, int count) {
    auto max = [](V a, V b) { return smaller(a, b) ? b : a; };
    V left = p, right = s;
    p = {8, (p.n * inc.n) & 65535, 0};
    left = max(left, p);
    V selected = max(left, right);
    return selected.n;
}
int main() {
    volatile unsigned inc = 65535;
    auto actual = result({8, 1, 0}, {8, 0, 0}, {8, inc, 0}, 2);
    std::printf("actual=%llu expected=65535\n", actual);
    return actual != 65535ULL;
}
