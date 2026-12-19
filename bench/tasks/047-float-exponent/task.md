# Float literals with an exponent

Today `1e9` is not a number: the lexer reads `1` and then a name `e9`. Add float literals with an exponent.

- Forms: `1e9`, `2.5e-3`, `6.02E+23`, `1E+2`: digits, an optional fraction (digits on both sides of the `.`, as
  before), then `e` or `E`, an optional sign and digits. A literal with an exponent is always a `Float`, even when its
  value is integral (`1e5` is `100000.0`).
- Digit separators `_` work in the mantissa and in the exponent as in other literals (`1_000e1_0` is `1e13`).
- The value is rounded once, correctly, from the exact decimal: `12345678901234567890123e-5` equals
  `123456789012345678.90123`, `5e-324` is the smallest subnormal and `1.7976931348623157e308` the largest `Float`.
  A literal past the `Float` range is the existing `E0006` error.
- Where an `Int` is expected, such a literal is the existing `E0220` (`expected Int, found Float`), and since its value
  is integral the diagnostic offers the `Int` spelling as a fix: `const MOD: Int = 1e9 + 7` should suggest
  `1000000000`.
