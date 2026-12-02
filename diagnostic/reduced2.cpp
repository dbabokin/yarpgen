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
NOINLINE unsigned long long result(V p, V s, V inc) {
    auto max = [](V a, V b) { return smaller(a, b) ? b : a; };
    V left = p;
    p.n = 65535;
    left = max(left, p);
    return max(left, s).n;
}
int main() {
    unsigned inc = 65535;
    auto actual = result({8, 1}, {8, 0}, {8, inc});
    std::printf("actual=%llu expected=65535\n", actual);
    return actual != 65535ULL;
}
