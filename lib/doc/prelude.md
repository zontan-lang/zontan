# Prelude

The prelude is always in scope and is pure. Several prelude functions share a name; the type of the first argument
picks one. Standard modules follow the same rule: importing a name from two standard modules imports both versions
(`read_lines` from `std.fs` and `std.io`, `read_all` from `std.io` and `std.net`), each with its own effect, and a
call without arguments picks the version without parameters. User functions cannot overload anything. A shared name
used as a function value without a call needs an expected type to pick its version:
`let cut: fn(Str, Str) -> List[Str] = split`. Type parameters below are inferred at every call.

## Signatures

```
enum Option[T] { Some(T), None }
enum Result[T, E] { Ok(T), Err(E) }
struct MapEntry[K, V] { key: K, value: V }
struct Indexed[T] { index: Int, item: T }
const PI: Float = 3.141592653589793

fn unwrap_or[T](o: Option[T], default: T) -> T
fn ok_or[T, E](o: Option[T], err: E) -> Result[T, E]
fn is_some[T](o: Option[T]) -> Bool
fn is_none[T](o: Option[T]) -> Bool
fn map[T, U](o: Option[T], f: fn(T) -> U) -> Option[U]
fn and_then[T, U](o: Option[T], f: fn(T) -> Option[U]) -> Option[U]

fn map_err[T, E, F](r: Result[T, E], f: fn(E) -> F) -> Result[T, F]
fn unwrap_or[T, E](r: Result[T, E], default: T) -> T
fn is_ok[T, E](r: Result[T, E]) -> Bool
fn is_err[T, E](r: Result[T, E]) -> Bool
fn map[T, E, U](r: Result[T, E], f: fn(T) -> U) -> Result[U, E]
fn and_then[T, E, U](r: Result[T, E], f: fn(T) -> Result[U, E]) -> Result[U, E]

fn len[T](xs: List[T]) -> Int
fn get[T](xs: List[T], i: Int) -> Option[T]
fn push[T](xs: List[T], x: T) -> List[T]
fn concat[T](a: List[T], b: List[T]) -> List[T]
fn map[T, U](xs: List[T], f: fn(T) -> U) -> List[U]
fn filter[T](xs: List[T], keep: fn(T) -> Bool) -> List[T]
fn fold[T, A](xs: List[T], init: A, f: fn(A, T) -> A) -> A
fn sum[N](xs: List[N]) -> N
fn any[T](xs: List[T], f: fn(T) -> Bool) -> Bool
fn all[T](xs: List[T], f: fn(T) -> Bool) -> Bool
fn find[T](xs: List[T], f: fn(T) -> Bool) -> Option[T]
fn contains[T](xs: List[T], x: T) -> Bool
fn take[T](xs: List[T], n: Int) -> List[T]
fn drop[T](xs: List[T], n: Int) -> List[T]
fn slice[T](xs: List[T], start: Int, end: Int) -> List[T]
fn last[T](xs: List[T]) -> Option[T]
fn reverse[T](xs: List[T]) -> List[T]
fn sort[O](xs: List[O]) -> List[O]
fn sort_by[T](xs: List[T], less: fn(T, T) -> Bool) -> List[T]
fn enumerate[T](xs: List[T]) -> List[Indexed[T]]
fn join(xs: List[Str], sep: Str) -> Str
fn range(start: Int, end: Int) -> List[Int]

fn empty_map[K, V]() -> Map[K, V]
fn get[K, V](m: Map[K, V], k: K) -> Option[V]
fn insert[K, V](m: Map[K, V], k: K, v: V) -> Map[K, V]
fn remove[K, V](m: Map[K, V], k: K) -> Map[K, V]
fn has_key[K, V](m: Map[K, V], k: K) -> Bool
fn keys[K, V](m: Map[K, V]) -> List[K]
fn values[K, V](m: Map[K, V]) -> List[V]
fn entries[K, V](m: Map[K, V]) -> List[MapEntry[K, V]]
fn len[K, V](m: Map[K, V]) -> Int

fn len(s: Str) -> Int
fn chars(s: Str) -> List[Str]
fn split(s: Str, sep: Str) -> List[Str]
fn trim(s: Str) -> Str
fn lower(s: Str) -> Str
fn upper(s: Str) -> Str
fn contains(s: Str, part: Str) -> Bool
fn starts_with(s: Str, prefix: Str) -> Bool
fn ends_with(s: Str, suffix: Str) -> Bool
fn replace(s: Str, from: Str, to: Str) -> Str
fn slice(s: Str, start: Int, end: Int) -> Str
fn index_of(s: Str, part: Str) -> Option[Int]
fn pad_left(s: Str, width: Int, fill: Str) -> Str
fn pad_right(s: Str, width: Int, fill: Str) -> Str
fn is_alpha(c: Str) -> Bool
fn is_digit(c: Str) -> Bool
fn is_space(c: Str) -> Bool
fn byte_len(s: Str) -> Int
fn byte_at(s: Str, i: Int) -> Int
fn byte_slice(s: Str, start: Int, end: Int) -> Str

fn to_str[T](x: T) -> Str
fn to_int(s: Str) -> Option[Int]
fn to_int(f: Float) -> Int
fn to_float(i: Int) -> Float
fn to_float(s: Str) -> Option[Float]
fn float_bits(x: Float) -> Int
fn to_fixed(x: Float, digits: Int) -> Str

fn abs[N](x: N) -> N
fn min[O](a: O, b: O) -> O
fn max[O](a: O, b: O) -> O
fn sqrt(x: Float) -> Float
fn floor(x: Float) -> Float
fn ceil(x: Float) -> Float
fn round(x: Float) -> Float
fn pow(base: Float, exp: Float) -> Float
fn exp(x: Float) -> Float
fn log(x: Float) -> Float
fn sin(x: Float) -> Float
fn cos(x: Float) -> Float
fn atan2(y: Float, x: Float) -> Float
fn band(a: Int, b: Int) -> Int
fn bor(a: Int, b: Int) -> Int
fn bxor(a: Int, b: Int) -> Int
fn shl(a: Int, n: Int) -> Int
fn shr(a: Int, n: Int) -> Int
fn ushr(a: Int, n: Int) -> Int
fn bnot(a: Int) -> Int
fn wrapping_add(a: Int, b: Int) -> Int
fn wrapping_sub(a: Int, b: Int) -> Int
fn wrapping_mul(a: Int, b: Int) -> Int
fn count_ones(a: Int) -> Int
fn leading_zeros(a: Int) -> Int
fn trailing_zeros(a: Int) -> Int

fn unreachable[T](reason: Str) -> T
```

`N` is `Int` or `Float`; `O` is `Int`, `Float`, `Str` or `Bytes`. The `Bytes` versions of `len`, `get`, `push`,
`slice`, `starts_with`, `ends_with`, `contains`, `split`, `to_bytes` and `to_text`, and the binary integers `be16`,
`be32`, `be64`, `le16`, `le32` and `le64`, are in `zontan doc bytes`.

## Semantics

- `Int` `/` truncates toward zero; `%` has the sign of the dividend. Overflow aborts, including in `abs` and `sum`.
  `Float` follows IEEE 754: dividing by zero gives an infinity or NaN and does not abort. `round` rounds half away
  from zero. `pow`, `sqrt`, `floor` and `ceil` follow IEEE 754 too. `exp`, `log` (natural logarithm), `sin`, `cos`
  (radians) and `atan2(y, x)` (the angle of the point `(x, y)` in `-PI..=PI`) are within one unit in the last place
  of the exact result on every target; `log` of a negative number is NaN and `log(0.0)` is `-inf`.
- `get` with a negative or too large index returns `None`. `take` and `drop` clamp `n` to `0..=len`.
  `range(a, b)` with `b <= a` is empty. `concat(a, b)` is `a + b`. `slice(xs, start, end)` keeps the items at
  `start..end` and aborts unless `0 <= start <= end <= len(xs)`; `last(xs)` is `None` for an empty list.
- `sort` orders `Int` and `Str` ascending (`Str` by bytes), `Float` by IEEE total order and `Bytes` by byte, a prefix
  first. `sort_by(xs, less)` is a stable bottom-up merge sort: runs of 1, 2, 4, ... are merged left to right, and
  `less(right, left)` decides whether the right item goes first. With a comparator that is not a strict weak order the
  result is what that algorithm produces. `min` and `max` on `Float` use the order of `sort` (IEEE total order:
  `-0.0` below `0.0`, a NaN above `inf`, a negated NaN below `-inf`), so `max(x, NaN)` is NaN and `min(x, NaN)` is
  `x`; test `x != x` to find a NaN. For the other types they return `a` when the two are equal.
- `keys`, `values` and `entries` follow key order (`Int` ascending, `Str` and `Bytes` by bytes). `insert` replaces the
  value of an existing key; `remove` of a missing key returns the map unchanged.
- `len(s)` and `slice(s, start, end)` count characters (Unicode scalar values). `slice` aborts unless
  `0 <= start <= end <= len(s)`. `chars(s)` gives one `Str` per character. `split(s, sep)` with an empty separator
  aborts; `"a,b,".split(",")` is `["a", "b", ""]` and `"".split(",")` is `[""]`. `trim` removes leading and trailing
  Unicode whitespace. `replace` replaces every non-overlapping match, left to right (`"aaa".replace("aa", "b")` is
  `"ba"`); an empty `from` matches between every two characters and at both ends (`"x".replace("", "y")` is `"yxy"`).
- `index_of(s, part)` is the character index of the first match (`"héllo".index_of("llo")` is `Some(2)`), `Some(0)`
  for an empty `part` and `None` when `part` does not occur. `pad_left(s, width, fill)` and `pad_right` add `fill`
  before or after `s` until it is `width` characters long (`"7".pad_left(3, "0")` is `"007"`) and return `s` unchanged
  when it is already that long; they abort unless `fill` is exactly one character.
- `byte_len(s)` counts UTF-8 bytes. `byte_at(s, i)` returns the byte as `0..=255` and aborts unless
  `0 <= i < byte_len(s)`; `byte_slice(s, start, end)` aborts unless `0 <= start <= end <= byte_len(s)` and both ends
  fall on character boundaries.
- `is_alpha`, `is_digit` and `is_space` are `false` unless the string is exactly one ASCII character of that class
  (`is_space`: space and the codes 9 to 13). std has no classes beyond ASCII ([std.unicode](std.unicode.md)).
- `lower` and `upper` change ASCII letters only; every other character is kept as is. std has no case mapping beyond
  ASCII; code points are in [std.unicode](std.unicode.md).
- `to_int(s)` accepts an optional sign followed by digits only (no spaces, no `_`), and returns `None` outside the
  `Int` range. `to_int(f)` truncates toward zero and aborts on NaN, an infinity or a value outside the `Int` range.
  `to_float(s)` accepts an optional sign, digits, an optional fraction and an optional exponent (`1`, `-2.5`,
  `3e8`, `1.5E-3`). It gives `Some` only for a finite number: `inf`, `NaN` and a number too large for a `Float`
  (`1e400`) are `None`, so a value read from text is never NaN or an infinity; a number too small rounds to zero. `float_bits(x)` gives the IEEE 754 bits of `x` as an `Int`. `to_fixed(x, digits)` prints `x`
  with exactly `digits` digits after the point, rounding the exact binary value half to even (`to_fixed(2.345, 2)`
  is `"2.35"`, `to_fixed(1.005, 2)` is `"1.00"` because `1.005` is stored just below it, `to_fixed(0.125, 2)` is
  `"0.12"`); large values print every integer digit, NaN and the infinities print as `to_str` does, and `digits`
  outside `0..=20` aborts.
- `band`, `bor`, `bxor` and `bnot` work on the two's complement bits. `shl(x, n)` shifts left and drops the bits
  shifted out (`shl(1, 63)` is the most negative `Int`); `shr(x, n)` is arithmetic (copies the sign bit) and
  `ushr(x, n)` logical (fills with zeros). A shift amount outside `0..=63` aborts. `wrapping_add`, `wrapping_sub` and
  `wrapping_mul` compute modulo 2^64 and never abort (`+`, `-`, `*` abort on overflow). `count_ones(x)` counts the set
  bits (`count_ones(-1)` is 64); `leading_zeros(x)` and `trailing_zeros(x)` count the zero bits above the highest and
  below the lowest set bit, 64 for `0`. Hex `0xff` and binary `0b1010` literals are 64-bit patterns:
  `0x8000_0000_0000_0000` is the most negative `Int`. Rotate with `bor(shl(x, n), ushr(x, 64 - n))` for `n` in
  `1..=63`; keep 32-bit values with `band(x, 0xffff_ffff)`.
- `to_str` and interpolation print a `Str` as is and every other value in Zontan syntax: `1.0`, `[1, 2]`,
  `Some("a")`, `Item { name: "pen", qty: 2 }`, `NotFound("a.txt")`, `{"a": 1}` for a map; a `Str` nested inside
  another value is quoted with escapes, and `Bytes` print as their literal. A finite `Float` prints as the shortest decimal
  text that `to_float` reads back as the same value, always with a `.` and never with an exponent (`1e21` prints as
  `1000000000000000000000.0`, `1e-7` as `0.0000001`, negative zero as `-0.0`); NaN and the infinities print as `NaN`,
  `inf` and `-inf`, three texts that `to_float` does not read.
- `unreachable(reason)` aborts with `reason`; it fits any type.
