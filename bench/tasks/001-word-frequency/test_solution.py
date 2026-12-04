from solution import WordCount, top_words


def test_most_frequent_first():
    assert top_words("the cat the dog the end cat", 2) == [WordCount("the", 3), WordCount("cat", 2)]


def test_ties_are_alphabetical():
    assert top_words("b a c b a c", 3) == [WordCount("a", 2), WordCount("b", 2), WordCount("c", 2)]


def test_case_and_punctuation_are_ignored():
    assert top_words("Hello, hello! HELLO? world.", 5) == [WordCount("hello", 3), WordCount("world", 1)]


def test_digits_separate_words():
    assert top_words("abc123def abc", 5) == [WordCount("abc", 2), WordCount("def", 1)]


def test_k_of_zero_returns_nothing():
    assert top_words("a b c", 0) == []


def test_empty_text_returns_nothing():
    assert top_words("", 3) == []


def test_k_larger_than_distinct_words_returns_all():
    assert len(top_words("x y", 10)) == 2
