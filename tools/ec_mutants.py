"""Mutation adequacy for the ECDSA verify code (docs/notes/ecdsa-verify.md section 7 item 6) and for the own-code TLS
modules of the sources stages.

Families:
  rules      one change at a time in tools/fieldgen.zt (emission rules, printer, point and verify templates, test
             helpers as a separate group); the mutated generator runs in a scratch directory, so lib/std is untouched
  module     one change at a time in the production part of lib/std/tls_ec.zt
  instances  --count random single-line changes in the production part of lib/std/tls_ec_curves.zt (--seed)
  s4-module  one change at a time in the production part of lib/std/tls_cipher.zt (judged by std.tls_cipher) and of
             lib/std/tls_x25519.zt (judged by std.tls_x25519); docs/notes/s4-aead-x25519.md section 7 item 4
  s4-instances  --count random single-line changes in the production part of lib/std/tls_f25519.zt
  s4-rules   one change at a time in the loose-limb plan and ladder items of tools/fieldgen.zt; judged by the
             regenerated lib/std/tls_f25519.zt against std.tls_f25519 and std.tls_x25519
             (the s4 families are not part of all; --family s4 runs the three)
  s6-module  one change at a time in the production part of lib/std/tls_rsa.zt, judged by std.tls_rsa's tests;
             docs/notes/s6-rsa-bigint.md section 7 item 7 (not part of all)
  s5-emitters  one change at a time in compiler/gcm_kernels.zt (constants and emitters); each mutant builds a
             compiler from a scratch copy of compiler/ and is judged by that compiler's std.tls_cipher tests;
             docs/notes/s5-aes-gcm-kernels.md section 7 (not part of all)
  s9         one change at a time in the production parts of lib/std/tls_keys.zt, tls_record.zt and tls_client.zt
             (up to struct BogoRun) and in the TLS client's new functions of tls_wire.zt and tls_cipher.zt; each
             group is judged by its own module's tests, then by the modules that build on it;
             docs/notes/s9-tls-client.md section 7 item 13 (not part of all; needs ZONTAN_TLS_CERTS too)

--emit DIR writes one spec for tools/mutants.zt per judge (the checks of a spec apply to all its mutants): module,
instances, rules, s4-module-cipher, s4-module-x25519, s4-instances, s4-rules, s5-emitters, s6-module, s9-<group>.
A spec copies lib (and tools/fieldgen.zt for the rules specs, compiler for s5) and runs the judge's suites with
ZONTAN_STD_DIR on the copy. A rules spec first runs the mutated generator: a generator that stops (bounds proof,
self-check, step check) or does not compile makes the mutant stillborn, an output identical up to blank lines makes it
unchanged. A suite is run as `zontan test <suite>`, so a mutant that does not compile counts as killed (building a
std module with --test does not work: the module is not a program). Specs whose suites include the old sanity suite start with sanity:<family>, which must come out killed.
Mutant names are family:group:line:number. ZONTAN_TLS_VECTORS (default ~/.cache/zontan-native/vectors) is written into
the spec; unset ZONTAN_BOGO_FLAGS before an s9 run.

Usage: python3 tools/ec_mutants.py [--family rules|module|instances|all|s4|s4-module|s4-instances|s4-rules|s5-emitters|s6-module|s9]
       [--group NAME] [--count 1000] [--seed 1] (--emit DIR | --list | --self-test)
       nice -n 10 bin/zontan run tools/mutants.zt DIR/<judge>.jsonl [--jobs 2]
"""

import argparse
import json
import os
import random
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIELDGEN = os.path.join(REPO, "tools", "fieldgen.zt")
CURVES = os.path.join(REPO, "lib", "std", "tls_ec_curves.zt")
VERIFY = os.path.join(REPO, "lib", "std", "tls_ec.zt")
CIPHER = os.path.join(REPO, "lib", "std", "tls_cipher.zt")
F25519 = os.path.join(REPO, "lib", "std", "tls_f25519.zt")
X25519 = os.path.join(REPO, "lib", "std", "tls_x25519.zt")
S4_FAMILIES = ["s4-module", "s4-instances", "s4-rules"]
COMPILER = os.path.join(REPO, "compiler")
GCM_KERNELS = os.path.join(COMPILER, "gcm_kernels.zt")
S5_FAMILY = "s5-emitters"
S5_SANITY = ("const GHASH_FOLD: Int = 0x87", "const GHASH_FOLD: Int = 0x86")
RSA = os.path.join(REPO, "lib", "std", "tls_rsa.zt")
S6_FAMILY = "s6-module"
S6_GROUPS = [("arith", "module "), ("encoding", "fn hash_length(")]
S6_END = "const ORACLE_DIGIT_BITS"
S6_SANITY = ("    wrapping_sub(0, inverse)\n", "    inverse\n")
TIMEOUT_SECONDS = 60
VECTORS = os.environ.get("ZONTAN_TLS_VECTORS") or os.path.join(os.path.expanduser("~"), ".cache", "zontan-native", "vectors")
STD = os.path.join(REPO, "lib", "std")
S9_FAMILY = "s9"
S9_RANGES = [("keys", "tls_keys.zt", "module ", "fn h(", ["std.tls_keys", "std.tls_record", "std.tls_client"]),
             ("record", "tls_record.zt", "module ", "fn h(", ["std.tls_record", "std.tls_client"]),
             ("client", "tls_client.zt", "module ", "struct BogoRun", ["std.tls_client"])]
S9_FUNCTIONS = [("wire", "tls_wire.zt", ["Writer", "writer", "written", "put_big_endian", "put_uint8", "put_uint16",
                                         "put_uint24", "put_uint32", "put_bytes", "open_block", "open_uint8_block",
                                         "open_uint16_block", "open_uint24_block", "close_block"],
                 ["std.tls_wire", "std.tls_client"]),
                ("cipher", "tls_cipher.zt", ["checked_plaintext", "checked_ranges", "seal_into",
                                             "chacha20_poly1305_seal_into", "chacha20_poly1305_open_range",
                                             "aes_gcm_seal_into"],
                 ["std.tls_cipher", "std.tls_record", "std.tls_client"])]
S9_SANITY = ("tls_keys.zt", "    let full_label = b\"tls13 \" + label", "    let full_label = b\"tls12 \" + label")

RULE_GROUPS = {
    "ir": ["new_builder", "input_ids", "emit", "constant", "add_c", "sub_b", "add_word", "and_const", "claim",
           "drop_carry", "chain_add", "chain_sub", "product_columns", "comba", "plan_product", "plan_square",
           "final_subtract", "power_of_two_exponent", "row_products", "plan_montgomery", "fold_mersenne",
           "plan_mersenne", "plan_add", "plan_sub", "arity_of", "input_bound_of", "build_fn", "curve_fns",
           "MERSENNE_FOLDS"],
    "printer": ["operand_names", "print_fn", "struct_of", "struct_text", "HELPERS", "checked_fn", "generate"],
    "domain": ["field_domain", "scalar_domain", "to_domain", "decoded", "byte_len_of", "literal_of", "constant_fn",
               "limb_read", "decode_fn", "compare_fns", "exponent_windows", "bytes_literal", "inverse_fn",
               "conversion_fns", "domain_fns"],
    "points": ["G_TABLE_POINTS", "SCRATCH_FIELDS", "names_of", "formula", "function_text", "point_types", "scratch_fn",
               "double_steps", "cached_differences", "cached_sum", "affine_differences", "affine_sum",
               "signed_difference", "into_infinity", "equal_or_opposite", "double_fn", "add_cached_fn",
               "add_affine_fn", "to_cached_steps", "to_cached_fn", "on_curve_steps", "on_curve_fn",
               "to_affine_steps", "to_affine_fn", "template_steps", "check_steps", "le_bytes", "odd_multiples",
               "g_table_fns", "point_fns"],
    "verify": ["G_WNAF_WIDTH", "Q_WNAF_WIDTH", "verify_helpers", "verify_template", "filled_template",
               "scalar_reduced_fn", "below_fn", "limbs_fn", "verify_fns"],
    "test-helpers": ["SWEEP_HELPERS", "sweep_fns", "signing_template", "signing_fns"],
}

CIPHER_GROUPS = [("chacha20", "module "), ("poly1305", "struct WordSum"), ("aead", "fn checked_key("),
                 ("aes", "const AES_BLOCK_SIZE"), ("ghash", "struct Product128"), ("gcm", "const AES_REFERENCE")]
CIPHER_END = "fn unhex("

S4_RULE_GROUPS = {
    "loose": ["LOOSE_LIMBS", "LOOSE_BITS", "LOOSE_MASK", "LOOSE_FOLD", "LOOSE_EDGE_INPUTS", "LOOSE_STORED_CASES",
              "Column", "LoosePlan", "f25519_prime", "product_limit", "loose_plans", "sum_input_limit",
              "loose_columns", "loose_carry", "no_starts", "loose_product", "loose_square", "loose_plus_a24_times",
              "folded_limbs", "mul_terms", "sqr_terms", "small_terms", "loose_add", "loose_sub", "nat_words_of_width",
              "carry_words", "loose_canonical", "build_loose", "loose_expected", "loose_value", "loose_edges",
              "loose_sample", "loose_result", "loose_self_check", "LOOSE_HELPERS", "loose_spelling", "limbs_literal",
              "loose_stored_test", "generate_f25519"],
    "ladder": ["LADDER_A24", "ladder_names", "LADDER_TOP_BIT", "ladder_step_fn", "nat_ladder_step",
               "ladder_self_check", "limb_names", "masked_swap_lines", "masked_select_lines",
               "print_ladder"],
}

WORD_SWAPS = [("wrapping_add(", "wrapping_sub("), ("wrapping_sub(", "wrapping_add("), ("add64(", "sub64("),
              ("sub64(", "add64("), ("_add(", "_sub("), ("_sub(", "_add("), ("_mul(", "_add("), ("band(", "bor("),
              ("bor(", "band("), ("bxor(", "bor("), ("shl(", "ushr("), ("ushr(", "shl("), ("&&", "||"),
              ("||", "&&"), (" + ", " - "), (" - ", " + "), ("\"add ", "\"sub "), ("\"sub ", "\"add "),
              ("\"mul ", "\"add "), ("wrapping_mul(", "mul_high("), ("mul_high(", "wrapping_mul(")]
COMPARISONS = {"==": "!=", "!=": "==", "<=": "<", ">=": ">", "<": "<=", ">": ">="}
COMPARISON = re.compile(r"==|!=|<=|>=|(?<![-=])>|<(?!-)")
LITERAL = re.compile(r"(?<![\w\\$.])(0x[0-9a-fA-F_]+|\d[\d_]*)(?![\w.])")
BOOLEAN = re.compile(r"\b(true|false)\b")
NEGATION = re.compile(r"!(?!=)")
ONE_LINE_IF = re.compile(r"if (.+?) \{ (.+?) \} else \{ (.+?) \}")
SELECT_FIELDS = re.compile(r"x: ([^,]+), y: ([^}]+?) \}")
STEP = re.compile(r"\"(sub|neg|inv|add|mul|sqr)( [\w.]+)+\"")
CARRY_CALLS = {"add64": "0", "sub64": "0", "add_c": "b.zero", "sub_b": "b.zero", "add_words": "0"}
SWAPPED_CALLS = ("sub64", "wrapping_sub", "sub_b", "chain_sub", "plan_sub", "_sub")
STRUCTURAL = re.compile(r"^(pub |fn |struct |enum |const |import |module |test |let |\}|\]|\))")


def occurrences(line, needle):
    start = line.find(needle)
    while start >= 0:
        yield start
        start = line.find(needle, start + 1)


def call_args(line, open_paren):
    depth, args, current = 0, [], open_paren + 1
    for index in range(open_paren + 1, len(line)):
        char = line[index]
        if char in "([{":
            depth += 1
        elif char in ")]}":
            if depth == 0:
                args.append((current, index))
                return args
            depth -= 1
        elif char == "," and depth == 0:
            args.append((current, index))
            current = index + 1
    return None


def stripped_span(line, span):
    start, end = span
    while start < end and line[start] == " ":
        start += 1
    return start, end


def named_calls(line, names):
    for match in re.finditer(r"([A-Za-z_][\w]*)\(", line):
        name = match.group(1)
        if any(name == wanted or (wanted.startswith("_") and name.endswith(wanted)) for wanted in names):
            args = call_args(line, match.end() - 1)
            if args:
                yield name, [stripped_span(line, span) for span in args]


def replaced(line, start, end, text):
    return line[:start] + text + line[end:]


def inside_string(line, at):
    return line[:at].count("\"") % 2 == 1


def literal_mutants(line, strings_are_code):
    for match in LITERAL.finditer(line):
        if not strings_are_code and inside_string(line, match.start()):
            continue
        text = match.group(1).replace("_", "")
        value = int(text, 16) if text.startswith("0x") else int(text)
        for delta in (1, -1):
            changed = value + delta
            if text.startswith("0x"):
                shown = "0x%x" % (changed % (1 << 64))
            elif changed < 0:
                continue
            else:
                shown = str(changed)
            yield "literal%+d" % delta, replaced(line, match.start(), match.end(), shown)


def carry_mutants(line):
    for name, args in named_calls(line, CARRY_CALLS):
        start, end = args[-1]
        zero = CARRY_CALLS[name]
        if len(args) == 3 and line[start:end] != zero:
            yield "drop-carry", replaced(line, start, end, zero)


def swap_mutants(line):
    for _, args in named_calls(line, SWAPPED_CALLS):
        plain = [span for span in args if not line[span[0]:span[1]].startswith("mut ")]
        if len(plain) >= 2:
            (a0, a1), (b0, b1) = plain[0], plain[1]
            yield "swap-operands", line[:a0] + line[b0:b1] + line[a1:b0] + line[a0:a1] + line[b1:]
    for match in ONE_LINE_IF.finditer(line):
        yield "swap-branches", replaced(line, match.start(), match.end(),
                                        "if %s { %s } else { %s }" % (match.group(1), match.group(3), match.group(2)))
    for match in SELECT_FIELDS.finditer(line):
        if "Select" in line:
            yield "swap-select", replaced(line, match.start(), match.end(),
                                          "x: %s, y: %s }" % (match.group(2), match.group(1)))
    for match in STEP.finditer(line):
        words = match.group(0)[1:-1].split(" ")
        if words[0] == "sub" and len(words) == 4:
            yield "swap-operands", replaced(line, match.start(), match.end(),
                                            "\"%s\"" % " ".join(words[:2] + [words[3], words[2]]))


def line_mutants(line, strings_are_code=True):
    for old, new in WORD_SWAPS:
        for start in occurrences(line, old):
            if old in (" + ", " - ") and line[start - 1:start] in "=([,{" + "\"":
                continue
            yield "swap " + old.strip(), replaced(line, start, start + len(old), new)
    for match in COMPARISON.finditer(line):
        yield "compare " + match.group(0), replaced(line, match.start(), match.end(), COMPARISONS[match.group(0)])
    for match in BOOLEAN.finditer(line):
        yield "boolean", replaced(line, match.start(), match.end(), "false" if match.group(1) == "true" else "true")
    for match in NEGATION.finditer(line):
        yield "drop-not", replaced(line, match.start(), match.end(), "")
    yield from literal_mutants(line, strings_are_code)
    yield from carry_mutants(line)
    yield from swap_mutants(line)
    body = line.strip().lstrip("\"")
    if body and not line.rstrip().endswith(("{", "[", "(", "{\",", "{\"")) and not STRUCTURAL.match(body):
        yield "delete", ""


def top_level_items(lines):
    items, current = {}, None
    for index, line in enumerate(lines):
        match = re.match(r"^(?:pub )?(?:fn|const|struct|enum|test) (\w+)", line)
        if match:
            current = match.group(1)
            items.setdefault(current, [])
        elif line and not line[0].isspace() and line[0] not in "}])\"":
            current = None
        if current:
            items[current].append(index)
    return items


def mutants_of(lines, indices, family, group):
    for index in indices:
        for number, (operator, new) in enumerate(line_mutants(lines[index], family in ("rules", "s4-rules"))):
            if new != lines[index]:
                yield {"family": family, "group": group, "line": index + 1, "number": number,
                       "operator": operator, "new": new}


def rule_mutants(group_filter, groups=RULE_GROUPS, family="rules"):
    lines = read_lines(FIELDGEN)
    items = top_level_items(lines)
    for group, names in groups.items():
        if group_filter and group != group_filter:
            continue
        missing = [name for name in names if name not in items]
        if missing:
            sys.exit("ec_mutants: tools/fieldgen.zt has no item %s" % ", ".join(missing))
        indices = sorted(index for name in names for index in items[name])
        yield from mutants_of(lines, indices, family, group)


def production_range(lines, first, end):
    start = next(index for index, line in enumerate(lines) if line.startswith(first))
    stop = next(index for index, line in enumerate(lines) if line.startswith(end))
    return range(start, stop)


def module_mutants():
    lines = read_lines(VERIFY)
    yield from mutants_of(lines, production_range(lines, "pub enum Curve", "struct Sample"), "module", "tls_ec")


def s4_module_mutants(group_filter):
    lines = read_lines(CIPHER)
    starts = [(group, production_range(lines, first, CIPHER_END).start) for group, first in CIPHER_GROUPS]
    ends = [start for _, start in starts[1:]] + [production_range(lines, "module ", CIPHER_END).stop]
    for (group, start), stop in zip(starts, ends):
        if not group_filter or group == group_filter:
            yield from mutants_of(lines, range(start, stop), "s4-module", group)
    if not group_filter or group_filter == "x25519":
        lines = read_lines(X25519)
        yield from mutants_of(lines, production_range(lines, "module ", "fn unhex("), "s4-module", "x25519")


def s6_module_mutants(group_filter):
    lines = read_lines(RSA)
    starts = [(group, production_range(lines, first, S6_END).start) for group, first in S6_GROUPS]
    ends = [start for _, start in starts[1:]] + [production_range(lines, "module ", S6_END).stop]
    for (group, start), stop in zip(starts, ends):
        if not group_filter or group == group_filter:
            yield from mutants_of(lines, range(start, stop), S6_FAMILY, group)


def s5_emitter_mutants():
    lines = read_lines(GCM_KERNELS)
    yield from mutants_of(lines, production_range(lines, "const ", "test "), S5_FAMILY, "gcm_kernels")


def s9_mutants(group_filter):
    for group, name, first, end, _ in S9_RANGES:
        if not group_filter or group == group_filter:
            lines = read_lines(os.path.join(STD, name))
            yield from mutants_of(lines, production_range(lines, first, end), S9_FAMILY, group)
    for group, name, functions, _ in S9_FUNCTIONS:
        if not group_filter or group == group_filter:
            lines = read_lines(os.path.join(STD, name))
            items = top_level_items(lines)
            missing = [function for function in functions if function not in items]
            if missing:
                sys.exit("ec_mutants: lib/std/%s has no item %s" % (name, ", ".join(missing)))
            yield from mutants_of(lines, sorted(index for function in functions for index in items[function]),
                                  S9_FAMILY, group)


def s9_file_and_suites(group):
    for entry in S9_RANGES + S9_FUNCTIONS:
        if entry[0] == group:
            return entry[1], entry[-1]
    raise KeyError(group)


def s4_instance_mutants(count, seed):
    lines = read_lines(F25519)
    candidates = list(mutants_of(lines, production_range(lines, "module ", "test "), "s4-instances", "tls_f25519"))
    chosen = random.Random(seed).sample(candidates, min(count, len(candidates)))
    return sorted(chosen, key=lambda m: (m["line"], m["number"]))


def instance_mutants(count, seed):
    lines = read_lines(CURVES)
    candidates = list(mutants_of(lines, production_range(lines, "module ", "pub fn sweep_word("), "instances",
                                 "tls_ec_curves"))
    chosen = random.Random(seed).sample(candidates, min(count, len(candidates)))
    return sorted(chosen, key=lambda m: (m["line"], m["number"]))


def read_lines(path):
    with open(path) as handle:
        return handle.read().split("\n")


def occurrence_at(text, old, target):
    position = 0
    parts = text.split(old)
    for number, part in enumerate(parts[:-1], 1):
        position += len(part)
        if position == target:
            return number
        position += len(old)
    return None


def line_edit(relative, lines, index, new):
    text = "\n".join(lines)
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line) + 1)
    for first in range(index, -1, -1):
        old = "\n".join(lines[first:index + 1])
        if not old.strip():
            continue
        number = occurrence_at(text, old, starts[first])
        if number:
            return {"file": relative, "old": old, "new": "\n".join(lines[first:index] + [new]), "occurrence": number}
    raise ValueError("%s:%d has no unique anchor" % (relative, index + 1))


def edited_like_the_runner(text, edit):
    parts = text.split(edit["old"])
    at = edit["occurrence"]
    return edit["old"].join(parts[:at]) + edit["new"] + edit["old"].join(parts[at:])


def write_spec(path, records):
    with open(path, "w") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    print("%s: %d mutants" % (path, sum(1 for record in records if record["kind"] == "mutant")), file=sys.stderr)


def key_of(mutant):
    return "%s:%s:%d:%d" % (mutant["family"], mutant["group"], mutant["line"], mutant["number"])


def read_text(path):
    with open(path) as handle:
        return handle.read()


def selected(args):
    families = {"all": ["rules", "module", "instances"], "s4": S4_FAMILIES}.get(args.family, [args.family])
    mutants = []
    if "rules" in families:
        mutants += list(rule_mutants(args.group))
    if "module" in families:
        mutants += list(module_mutants())
    if "instances" in families:
        mutants += instance_mutants(args.count, args.seed)
    if "s4-module" in families:
        mutants += list(s4_module_mutants(args.group))
    if "s4-instances" in families:
        mutants += s4_instance_mutants(args.count, args.seed)
    if "s4-rules" in families:
        mutants += list(rule_mutants(args.group, S4_RULE_GROUPS, "s4-rules"))
    if S5_FAMILY in families:
        mutants += list(s5_emitter_mutants())
    if S9_FAMILY in families:
        mutants += list(s9_mutants(args.group))
    if S6_FAMILY in families:
        mutants += list(s6_module_mutants(args.group))
    return mutants


def self_test():
    sub = list(line_mutants("    let d1 = sub64(a.l1, 0x4319055358e8617b, d0.carry)"))
    operators = [operator for operator, _ in sub]
    assert ("swap sub64(", "    let d1 = add64(a.l1, 0x4319055358e8617b, d0.carry)") in sub
    assert ("drop-carry", "    let d1 = sub64(a.l1, 0x4319055358e8617b, 0)") in sub
    assert ("swap-operands", "    let d1 = sub64(0x4319055358e8617b, a.l1, d0.carry)") in sub
    assert ("literal+1", "    let d1 = sub64(a.l1, 0x4319055358e8617c, d0.carry)") in sub
    assert "delete" not in operators and "literal-1" in operators
    assert ("delete", "") in list(line_mutants("    p256_fe_sub(mut s.t4, s.t5, s.t3)"))
    assert ("literal+1", "    let v = sub64(a.l1, 0x0, 0)") in list(line_mutants("    let v = sub64(a.l1, 0xffffffffffffffff, 0)"))
    step = list(line_mutants("        \"sub s.t3 p.x s.t0\","))
    assert ("swap \"sub", "        \"add s.t3 p.x s.t0\",") in step
    assert ("swap-operands", "        \"sub s.t3 s.t0 p.x\",") in step
    field = list(line_mutants("    p256_fe_sub(mut s.t4, s.t5, s.t3)"))
    assert ("swap-operands", "    p256_fe_sub(mut s.t4, s.t3, s.t5)") in field
    compare = dict((new, operator) for operator, new in line_mutants("    if key.len() != 1 + 2 * 32 || key[0] != 4 {"))
    assert compare["    if key.len() == 1 + 2 * 32 || key[0] != 4 {"] == "compare !="
    assert "    if key.len() != 1 - 2 * 32 || key[0] != 4 {" in compare
    assert "    if key.len() != 1 + 2 * 32 && key[0] != 4 {" in compare
    assert not [new for operator, new in line_mutants("pub fn p256_dbl(p: mut P256Jacobian) -> Unit {") if operator == "delete"]
    assert not [new for _, new in line_mutants("fn wnaf(limbs: List[Int]) -> List[Int] {") if "<=" in new]
    branches = list(line_mutants("    let low = if limb < n { ushr(x, offset) } else { 0 }"))
    assert ("swap-branches", "    let low = if limb < n { 0 } else { ushr(x, offset) }") in branches
    select = "            selected = selected.push(emit(mut b, Select { mask: mask, x: diffs[index], y: xs[index] }))"
    assert ("swap-select", select.replace("x: diffs[index], y: xs[index]", "x: xs[index], y: diffs[index]")) in list(line_mutants(select))
    for group in RULE_GROUPS:
        assert list(rule_mutants(group)), group
    assert not [new for operator, new in line_mutants("    P256 => Shape { title: \"P-256\", order_bits: 256 },", False) if "P-25" in new and "P-256" not in new]
    assert list(module_mutants()) and len(instance_mutants(50, 1)) == 50
    assert ("drop-carry", "    let c = add_words(a, b, 0)") in list(line_mutants("    let c = add_words(a, b, k.carry)"))
    assert ("swap mul_high(", "    let h = wrapping_mul(a, b)") in list(line_mutants("    let h = mul_high(a, b)"))
    groups = set(m["group"] for m in s4_module_mutants(""))
    assert groups == set(group for group, _ in CIPHER_GROUPS) | {"x25519"}, groups
    for group in S4_RULE_GROUPS:
        assert list(rule_mutants(group, S4_RULE_GROUPS, "s4-rules")), group
    assert len(s4_instance_mutants(50, 1)) == 50
    s5 = list(s5_emitter_mutants())
    assert s5 and all(read_lines(GCM_KERNELS)[m["line"] - 1].strip() for m in s5)
    assert any(m["new"].strip() == S5_SANITY[1] for m in s5)
    s9_groups = set(m["group"] for m in s9_mutants(""))
    assert s9_groups == set(entry[0] for entry in S9_RANGES + S9_FUNCTIONS), s9_groups
    assert not [m for m in s9_mutants("client") if m["line"] >= next(
        index + 1 for index, line in enumerate(read_lines(os.path.join(STD, "tls_client.zt")))
        if line.startswith("struct BogoRun"))]
    assert S9_SANITY[1] in read_lines(os.path.join(STD, S9_SANITY[0]))
    assert set(m["group"] for m in s6_module_mutants("")) == set(group for group, _ in S6_GROUPS)
    assert S6_SANITY[0] in read_text(RSA)
    repeated = ["a", "}", "b", "}", "", "}", "x}"]
    for index, line in enumerate(repeated):
        if line.strip():
            edit = line_edit("f", repeated, index, "NEW")
            expected = "\n".join(repeated[:index] + ["NEW"] + repeated[index + 1:])
            assert edited_like_the_runner("\n".join(repeated), edit) == expected, (index, edit)
    runtime = read_lines(os.path.join(REPO, "lib", "runtime.zt"))
    for index in range(0, len(runtime), 97):
        if runtime[index].strip():
            edit = line_edit("lib/runtime.zt", runtime, index, "MUTATED")
            assert edited_like_the_runner("\n".join(runtime), edit).split("\n")[index] == "MUTATED", index
    print("ec_mutants self-test ok")


SANITY = {
    "ec": ("lib/std/tls_ec_curves.zt", "    let v11 = add64(a.l1, b.l1, v9.carry)", "    let v11 = add64(a.l1, b.l1, 0)",
           "std.tls_ec_curves"),
    "s4": ("lib/std/tls_f25519.zt", "wrapping_mul(b.l1, 19)", "wrapping_mul(b.l1, 18)", "std.tls_f25519"),
    S5_FAMILY: ("compiler/gcm_kernels.zt", S5_SANITY[0], S5_SANITY[1], "std.tls_cipher"),
    S6_FAMILY: ("lib/std/tls_rsa.zt", S6_SANITY[0], S6_SANITY[1], "std.tls_rsa"),
    S9_FAMILY: ("lib/std/" + S9_SANITY[0], S9_SANITY[1], S9_SANITY[2], "std.tls_keys"),
}


def judge_of(mutant):
    family, group = mutant["family"], mutant["group"]
    if family == "rules":
        return "rules", "tools/fieldgen.zt", ["std.tls_ec_curves", "std.tls_ec"], "tls_ec_curves.zt", "ec"
    if family == "module":
        return "module", "lib/std/tls_ec.zt", ["std.tls_ec"], None, "ec"
    if family == "instances":
        return "instances", "lib/std/tls_ec_curves.zt", ["std.tls_ec_curves", "std.tls_ec"], None, "ec"
    if family == "s4-module" and group == "x25519":
        return "s4-module-x25519", "lib/std/tls_x25519.zt", ["std.tls_x25519"], None, "s4"
    if family == "s4-module":
        return "s4-module-cipher", "lib/std/tls_cipher.zt", ["std.tls_cipher"], None, "s4"
    if family == "s4-instances":
        return "s4-instances", "lib/std/tls_f25519.zt", ["std.tls_f25519", "std.tls_x25519"], None, "s4"
    if family == "s4-rules":
        return "s4-rules", "tools/fieldgen.zt", ["std.tls_f25519", "std.tls_x25519"], "tls_f25519.zt", "s4"
    if family == S5_FAMILY:
        return S5_FAMILY, "compiler/gcm_kernels.zt", ["std.tls_cipher"], None, S5_FAMILY
    if family == S6_FAMILY:
        return S6_FAMILY, "lib/std/tls_rsa.zt", ["std.tls_rsa"], None, S6_FAMILY
    name, suites = s9_file_and_suites(group)
    return "s9-" + group, "lib/std/" + name, suites, None, S9_FAMILY


def std_env(family):
    env = ["ZONTAN_STD_DIR={work}/lib/std", "ZONTAN_TLS_VECTORS=" + VECTORS]
    if family == S9_FAMILY:
        env.append("ZONTAN_TLS_CERTS={repo}/tests/tls/certs")
    return env


def suite_checks(suites, env):
    checks = []
    for suite in suites:
        checks.append({"kind": "check", "name": suite, "argv": ["{zontan}", "test", suite], "env": env,
                       "dir": "", "seconds": TIMEOUT_SECONDS})
    return checks


def generate_check(output, env):
    script = 'cd "$1" && rm -f "lib/std/$2" && "$0" run tools/fieldgen.zt && grep -v "^[[:space:]]*$" "lib/std/$2" > gen.stripped'
    return {"kind": "check", "name": "generate", "argv": ["sh", "-c", script, "{zontan}", "{work}", output], "env": env,
            "role": "build", "seconds": TIMEOUT_SECONDS, "compare": ["gen.stripped"]}


def checks_of(family, suites, generated):
    warm = {"kind": "check", "name": "warm", "argv": ["{zontan}", "--version"], "role": "build"}
    if family == S5_FAMILY:
        return [{"kind": "copy", "paths": ["compiler"]},
                {"kind": "check", "name": "compiler", "argv": ["{zontan}", "build", "{work}/compiler/zontan.zt", "-o",
                                                               "{work}/zontan"], "role": "build", "seconds": 600},
                {"kind": "check", "name": "std.tls_cipher", "argv": ["{work}/zontan", "test", "std.tls_cipher"],
                 "env": ["ZONTAN_TLS_VECTORS=" + VECTORS], "seconds": TIMEOUT_SECONDS}]
    env = std_env(family)
    copies = ["lib"] + (["tools/fieldgen.zt"] if generated else [])
    records = [{"kind": "copy", "paths": copies}, warm]
    if generated:
        records.append(generate_check(generated, env))
    return records + suite_checks(suites, env)


def sanity_mutant(family):
    relative, old, new, _ = SANITY[family]
    if old not in read_text(os.path.join(REPO, relative)):
        sys.exit("ec_mutants: the %s sanity mutant's text is gone from %s" % (family, relative))
    return {"kind": "mutant", "name": "sanity:" + family, "edits": [{"file": relative, "old": old, "new": new}]}


def specs(mutants):
    by_spec = {}
    lines = {}
    for mutant in mutants:
        name, relative, suites, generated, family = judge_of(mutant)
        if name not in by_spec:
            records = checks_of(mutant["family"], suites, generated)
            if not generated and SANITY[family][3] in suites:
                records.append(sanity_mutant(family))
            by_spec[name] = records
        source = lines.setdefault(relative, read_lines(os.path.join(REPO, relative)))
        edit = line_edit(relative, source, mutant["line"] - 1, mutant["new"])
        by_spec[name].append({"kind": "mutant", "name": key_of(mutant), "edits": [edit]})
    return by_spec


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--family", default="all", choices=["rules", "module", "instances", "all", "s4", S5_FAMILY, S6_FAMILY, S9_FAMILY] + S4_FAMILIES)
    parser.add_argument("--group", default="")
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--emit", metavar="DIR")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    mutants = selected(args)
    if args.list:
        for mutant in mutants:
            print("%s\t%s\t%s" % (key_of(mutant), mutant["operator"], mutant["new"].strip()[:120]))
        print("%d mutants" % len(mutants), file=sys.stderr)
        return
    if not args.emit:
        parser.error("give --emit DIR, --list or --self-test")
    os.makedirs(args.emit, exist_ok=True)
    for name, records in specs(mutants).items():
        write_spec(os.path.join(args.emit, name + ".jsonl"), records)


if __name__ == "__main__":
    main()
