"""One-variable experiments for the incorrect final maximum on MSVC x64."""
from pathlib import Path
import sys

variant = sys.argv[1]
source = Path("src/expr.cpp")
text = source.read_text(encoding="utf-8")
which = "    IRValue max_other = max(max_partial, max_serial);"
sig = "auto max = [](IRValue lhs, IRValue rhs)"
cases = {
    "const-ref": (sig, "auto max = [](const IRValue &lhs, const IRValue &rhs)"),
    "if-return": (
        "return (lhs < rhs).getValueRef<bool>() ? rhs : lhs;",
        "if ((lhs < rhs).getValueRef<bool>()) return rhs;\n        return lhs;",
    ),
    "reference-result": (
        which,
        """    const bool serial_is_larger = (max_partial < max_serial).getValueRef<bool>();
    IRValue &max_other = serial_is_larger ? max_serial : max_partial;""",
    ),
    "trace-choice": (
        "return (lhs < rhs).getValueRef<bool>() ? rhs : lhs;",
        """bool take_rhs = (lhs < rhs).getValueRef<bool>();
        std::cerr << "max-choice lhs=" << lhs.getAbsValue().value
                  << " rhs=" << rhs.getAbsValue().value << " take_rhs=" << take_rhs << std::endl;
        return take_rhs ? rhs : lhs;""",
    ),
}
if variant in cases:
    old, new = cases[variant]
    assert text.count(old) == 1
    text = text.replace(old, new)
    source.write_text(text, encoding="utf-8")
