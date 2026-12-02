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
