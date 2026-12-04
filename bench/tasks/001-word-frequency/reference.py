import re
from collections import Counter
from dataclasses import dataclass


@dataclass(frozen=True)
class WordCount:
    word: str
    count: int


def top_words(text: str, k: int) -> list:
    counts = Counter(word.lower() for word in re.findall(r"[A-Za-z]+", text))
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return [WordCount(word, count) for word, count in ranked[:k]]
