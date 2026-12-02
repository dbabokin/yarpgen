from pathlib import Path
p = Path('src/ir_value.cpp')
old = """IRValue::IRValue(IntTypeID _type_id)
    : type_id(_type_id), ub_code(UBKind::Uninit) {
    value.ullong_val = 0;
}"""
new = """IRValue::IRValue(IntTypeID _type_id)
    : type_id(_type_id), ub_code(UBKind::Uninit) {
    value.ullong_val = 0;
    if (type_id != IntTypeID::MAX_INT_TYPE_ID) {
        setValue({false, 0});
        ub_code = UBKind::Uninit;
    }
}"""
text = p.read_text()
assert text.count(old) == 1
p.write_text(text.replace(old, new))
