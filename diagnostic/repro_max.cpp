// Build as C++17, first with /O2, then /Od. Optional --trace prints loop values.
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <limits>

#if defined(_MSC_VER)
#define NOINLINE __declspec(noinline)
#else
#define NOINLINE __attribute__((noinline))
#endif

// A 24-byte aggregate mirroring the layout of a tagged scalar, with no union.
// Both the integer and the comparison result fit the byte storage. Access the
// former by memcpy and the latter by a reference to its low byte.
struct Value {
    std::uint32_t type;
    alignas(8) unsigned char data[8];
    std::uint32_t ub;

    NOINLINE static Value make(std::uint32_t type, std::uint64_t n) {
        Value value{type, {}, 0};
        std::memcpy(value.data, &n, sizeof(n));
        return value;
    }
    NOINLINE std::uint64_t number() const {
        std::uint64_t n;
        std::memcpy(&n, data, sizeof(n));
        return n;
    }
    NOINLINE unsigned char &predicate() { return data[0]; }
    NOINLINE Value convert(std::uint32_t dest) const {
        auto n = number();
        if (dest == 4) n = static_cast<std::uint16_t>(n);
        if (dest == 5) n = static_cast<std::uint32_t>(n);
        return make(dest, n);
    }
};
static_assert(sizeof(Value) == 24 && offsetof(Value, data) == 8);

NOINLINE Value operator<(Value a, Value b) {
    return Value::make(0, a.number() < b.number());
}
NOINLINE Value operator*(Value a, Value b) {
    auto product = a.number() * b.number();
    auto result = Value::make(a.type, product);
    if (a.type == 5 && product > std::uint64_t(std::numeric_limits<std::int32_t>::max()))
        result.ub = 2;
    return result;
}

NOINLINE bool reduction(Value acc, Value inc, std::size_t iterations, std::uint32_t promoted,
                        bool trace) {
    auto acc_type = acc.type;
    auto narrow = [acc_type](Value val) { return val.convert(acc_type).convert(8); };
    auto max = [](Value lhs, Value rhs) { return (lhs < rhs).predicate() ? rhs : lhs; };

    inc = inc.convert(8);
    Value partial = Value::make(8, 1);
    Value serial = acc.convert(8);
    Value max_partial = partial;
    Value max_serial = serial;
    for (std::size_t i = 0; i < iterations; ++i) {
        partial = narrow(partial * inc);
        serial = narrow(serial * inc);
        max_partial = max(max_partial, partial);
        max_serial = max(max_serial, serial);
    }
    Value max_other = max(max_partial, max_serial);
    if (trace)
        std::printf("max_partial=%llu max_serial=%llu max_other=%llu\n",
                    static_cast<unsigned long long>(max_partial.number()),
                    static_cast<unsigned long long>(max_serial.number()),
                    static_cast<unsigned long long>(max_other.number()));
    return (max_partial.convert(promoted) * max_other.convert(promoted)).ub != 0;
}

int main(int argc, char **) {
    volatile std::uint64_t dynamic_increment = 65535;
    bool detected = reduction(Value::make(4, 0), Value::make(4, dynamic_increment), 2, 5,
                              argc > 1);
    std::printf("reported overflow=%d; expected=1\n", int(detected));
    return detected ? 0 : 1;
}
