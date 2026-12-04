# Word report with a vendored library

Write the module `word_report`, which prints the most frequent words of a text as a two-column table. The work of
splitting, counting and laying out the table is done by a library the program already holds: the directory
`wordkit/`, next to your file, with three modules. Use it; do not reimplement it.

`report(text, limit)` counts the words of `text` with the library, ignores the stop words `the`, `a`, `an`, `and`,
`of` and `to`, keeps the `limit` most frequent of the rest and returns them as the library's table. A word is a run of
letters; case does not matter (the library lowercases), so the stop words are ignored in any case. Ties are ordered by
word, as the library does. `limit` is not negative.

## The library

The files are `wordkit/tokens.zt`, `wordkit/tally.zt` and `wordkit/table.zt`; their public items are:

```
pub fn split_words(text: Str) -> List[Str]                  // wordkit/tokens.zt, lowercase runs of letters

pub struct Tally { word: Str, count: Int }                  // wordkit/tally.zt
pub fn tally_words(text: Str) -> List[Tally]                // most frequent first, ties by word

pub fn render_table(rows: List[Tally]) -> Str               // wordkit/table.zt, one line per row: word padded to the
                                                            // widest word, two spaces, count right-aligned, "\n" each
```

## Interface (Zontan)

Module `word_report` (the file `word_report.zt` next to `wordkit/`):

```
pub fn report(text: Str, limit: Int) -> Str
```
