# Word frequency

Return the `k` most frequent words in a text.

- A word is a maximal run of ASCII letters (`a-z`, `A-Z`). Every other character separates words.
- Words are compared case-insensitively and reported in lowercase.
- Sort by count descending, then alphabetically ascending.
- Return at most `k` entries (`k >= 0`).

Example: `top_words("The cat. The dog!", 1)` returns `[WordCount { word: "the", count: 2 }]`.

## Interface (Zontan)

Module `word_frequency`:

```
pub struct WordCount {
    word: Str,
    count: Int,
}

pub fn top_words(text: Str, k: Int) -> List[WordCount]
```

## Interface (Python)

File `solution.py`:

```python
@dataclass(frozen=True)
class WordCount:
    word: str
    count: int

def top_words(text: str, k: int) -> list[WordCount]: ...
```
