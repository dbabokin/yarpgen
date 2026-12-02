"""Instrument a disposable YARPGen checkout for the Windows expr_test investigation."""
import argparse
from pathlib import Path


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Expected one occurrence of {old!r}, found {source.count(old)}")
    return source.replace(old, new)


DUMP = r"""
static void dumpReductionValue(const char *label, IRValue value) {
    std::cerr << "[reduction] " << label << " id=" << int(value.getIntTypeID())
              << " ub=" << int(value.getUBCode());
    if (!value.hasUB()) {
        auto repr = value.getAbsValue();
        std::cerr << " negative=" << repr.isNegative << " value=" << repr.value;
    }
    std::cerr << std::endl;
}
"""

PROBES = r"""
static void standaloneReductionProbes() {
    auto type_id = IntTypeID::USHORT;
    auto wide_id = IntTypeID::ULLONG;
    IRValue acc(type_id, {false, 0});
    IRValue inc(type_id, {false, 65535});
    auto add = std::make_shared<BinaryExpr>(BinaryOp::ADD,
        std::make_shared<ConstantExpr>(acc), std::make_shared<ConstantExpr>(inc));
    add->propagateType();
    auto promoted = std::static_pointer_cast<IntegralType>(add->getValue()->getType());
    auto prom_id = promoted->getIntTypeId();
    std::cerr << "[reduction] promotion id=" << int(prom_id)
              << " signed=" << promoted->getIsSigned() << " bits=" << promoted->getBitSize()
              << " expected id=" << int(IntTypeID::INT)
              << " overflow code=" << int(UBKind::SignOvf) << std::endl;

    dumpReductionValue("ushort", inc);
    auto wide = inc.castToType(wide_id);
    dumpReductionValue("ushort to ullong", wide);
    IRValue one(wide_id, {false, 1});
    IRValue direct(wide_id, {false, 65535});
    IRValue signed_direct(IntTypeID::INT, {false, 65535});
    dumpReductionValue("constant signed product", signed_direct * signed_direct);
    dumpReductionValue("constant unsigned product", direct * direct);
    dumpReductionValue("1 < 65535", one < direct);
    dumpReductionValue("65535 < 1", direct < one);
    auto maximum = [](IRValue a, IRValue b) {
        return (a < b).getValueRef<bool>() ? b : a;
    };
    dumpReductionValue("max(1,65535)", maximum(one, direct));
    dumpReductionValue("max(65535,1)", maximum(direct, one));
    auto partial = one;
    auto serial = acc.castToType(wide_id);
    auto max_partial = partial;
    auto max_serial = serial;
    for (int i = 0; i < 2; ++i) {
        std::cerr << "[reduction] probe iteration=" << i << std::endl;
        auto product = partial * wide;
        dumpReductionValue("raw partial product", product);
        auto narrowed = product.castToType(type_id);
        dumpReductionValue("narrowed partial product", narrowed);
        partial = narrowed.castToType(wide_id);
        serial = (serial * wide).castToType(type_id).castToType(wide_id);
        dumpReductionValue("previous maximum < partial", max_partial < partial);
        max_partial = maximum(max_partial, partial);
        max_serial = maximum(max_serial, serial);
        dumpReductionValue("partial", partial);
        dumpReductionValue("serial", serial);
        dumpReductionValue("max partial", max_partial);
        dumpReductionValue("max serial", max_serial);
    }
    auto other = maximum(max_partial, max_serial);
    dumpReductionValue("cast final lhs", max_partial.castToType(prom_id));
    dumpReductionValue("cast final rhs", other.castToType(prom_id));
    dumpReductionValue("computed signed product", max_partial.castToType(prom_id) *
                                                  other.castToType(prom_id));
}
"""


def patch_probes(path):
    source = path.read_text()
    source = replace_once(source, "int main() {\n    ompReductionTest();",
                          DUMP + PROBES + "\nint main() {\n    standaloneReductionProbes();\n    ompReductionTest();")
    path.write_text(source)


def patch_trace(path):
    source = path.read_text()
    source = replace_once(source, '#include "expr.h"', '#include "expr.h"\n#include <iostream>')
    source = replace_once(source, "static bool narrowUnsignedProductOverflow(",
                          DUMP + "\nstatic bool narrowUnsignedProductOverflow(")
    source = replace_once(source, "    auto narrow = [acc_type_id](IRValue val) {", r"""    bool trace = total_iters_num == 2;
    if (trace) {
        std::cerr << "[reduction] narrow helper entry acc id=" << int(acc_type_id)
                  << " promote id=" << int(prom_type_id) << std::endl;
        dumpReductionValue("helper accumulator", acc);
        dumpReductionValue("helper increment", inc);
    }
    auto narrow = [acc_type_id, trace](IRValue val) {
        if (trace) dumpReductionValue("raw multiply before narrowing (lane then serial)", val);""")
    source = replace_once(source, "    IRValue max_serial = serial;\n", r"""    IRValue max_serial = serial;
    if (trace) dumpReductionValue("widened increment", inc);
""")
    source = replace_once(source, "        partial = narrow(partial * inc);",
                          '        if (trace) std::cerr << "[reduction] helper iteration=" << i << std::endl;\n'
                          "        partial = narrow(partial * inc);")
    source = replace_once(source, "        max_serial = max(max_serial, serial);", r"""        max_serial = max(max_serial, serial);
        if (trace) {
            dumpReductionValue("narrowed/widened partial", partial);
            dumpReductionValue("narrowed/widened serial", serial);
            dumpReductionValue("max partial", max_partial);
            dumpReductionValue("max serial", max_serial);
        }""")
    source = replace_once(source, """    return (max_partial.castToType(prom_type_id) *
            max_other.castToType(prom_type_id))
        .hasUB();""", r"""    if (trace) {
        dumpReductionValue("max other", max_other);
        dumpReductionValue("final lhs cast (probe)", max_partial.castToType(prom_type_id));
        dumpReductionValue("final rhs cast (probe)", max_other.castToType(prom_type_id));
    }
    auto product = max_partial.castToType(prom_type_id) * max_other.castToType(prom_type_id);
    if (trace) dumpReductionValue("actual final product", product);
    return product.hasUB();""")
    source = replace_once(source, "    inc = inc.castToType(acc_type->getIntTypeId());",
                          r"""    if (total_iters_num == 2) {
        std::cerr << "[reduction] partial-overflow entry type=" << int(acc_type->getIntTypeId())
                  << " signed=" << acc_type->getIsSigned() << " op=" << int(bin_op)
                  << " mul=" << int(BinaryOp::MUL) << std::endl;
        dumpReductionValue("entry accumulator", acc);
        dumpReductionValue("entry increment", inc);
    }
    inc = inc.castToType(acc_type->getIntTypeId());""")
    source = replace_once(source, "    IntTypeID prom_type_id = prom_type->getIntTypeId();",
                          r"""    IntTypeID prom_type_id = prom_type->getIntTypeId();
    if (total_iters_num == 2) {
        std::cerr << "[reduction] real promotion id=" << int(prom_type_id)
                  << " signed=" << prom_type->getIsSigned() << " bits=" << prom_type->getBitSize()
                  << std::endl;
        dumpReductionValue("increment after acc cast", inc);
    }""")
    source = replace_once(source, "    if (result_expr_eval_res->hasUB())\n        return result_expr_eval_res;",
                          r"""    if (ctx.total_iter_num == 2)
        std::cerr << "[reduction] serial result UB=" << int(result_expr_eval_res->getUBCode())
                  << " omp=" << is_omp_reduction << " op=" << int(bin_op) << std::endl;
    if (result_expr_eval_res->hasUB())
        return result_expr_eval_res;""")
    source = replace_once(source, "        return std::make_shared<ConstantExpr>(ub_val)->evaluate(ctx);",
                          r"""        auto flagged = std::make_shared<ConstantExpr>(ub_val)->evaluate(ctx);
        if (ctx.total_iter_num == 2)
            std::cerr << "[reduction] returned overflow code=" << int(flagged->getUBCode()) << std::endl;
        return flagged;""")
    path.write_text(source)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path, help="root of a fresh disposable checkout")
    parser.add_argument("mode", choices=["probes", "trace", "both"])
    args = parser.parse_args()
    if args.mode in ("probes", "both"):
        patch_probes(args.checkout / "src" / "expr_test.cpp")
    if args.mode in ("trace", "both"):
        patch_trace(args.checkout / "src" / "expr.cpp")
