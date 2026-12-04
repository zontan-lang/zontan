from solution import (
    BadAmount,
    BadQuote,
    CsvError,
    MissingColumn,
    RaggedRow,
    ReportError,
    UnterminatedQuote,
    parse_csv,
    summarize,
)


def error_of(function, text):
    try:
        function(text)
    except (CsvError, ReportError) as err:
        return err
    raise AssertionError(f"expected an error for {text!r}")


def quote_error(text):
    err = error_of(parse_csv, text)
    if type(err) is UnterminatedQuote:
        return ("unterminated", err.line)
    assert type(err) is BadQuote, repr(err)
    return ("bad", err.line, err.col)


def missing_column(text):
    err = error_of(summarize, text)
    assert type(err) is MissingColumn, repr(err)
    return err.name


def ragged_row(text):
    err = error_of(summarize, text)
    assert type(err) is RaggedRow, repr(err)
    return err.row


def bad_amount(text):
    err = error_of(summarize, text)
    assert type(err) is BadAmount, repr(err)
    return (err.row, err.text)


def test_plain_records():
    assert parse_csv("a,b\n1,2\n") == [["a", "b"], ["1", "2"]]
    assert parse_csv("") == []
    assert parse_csv("x") == [["x"]]
    assert parse_csv("\n") == [[""]]
    assert parse_csv("a,,c\n\n") == [["a", "", "c"], [""]]
    assert parse_csv(",") == [["", ""]]


def test_quoted_fields():
    assert parse_csv('"a,b","say ""hi"""\n"line1\nline2",x') == [["a,b", 'say "hi"'], ["line1\nline2", "x"]]
    assert parse_csv('"",""') == [["", ""]]
    assert parse_csv('"end"\n') == [["end"]]


def test_quote_errors():
    assert quote_error('a,b\n"open,x\ny') == ("unterminated", 2)
    assert quote_error('ab"c') == ("bad", 1, 3)
    assert quote_error('ok\n"q"x,1') == ("bad", 2, 4)
    assert quote_error('"multi\nline" ,1') == ("bad", 2, 6)
    assert quote_error('a"b,"unterminated') == ("bad", 1, 2)


def test_totals_ordered_by_sum_then_region():
    report = summarize("region,amount\nnorth,10\nsouth,5\nnorth,-3\neast,7\n")
    assert report == [("east", 1, 7), ("north", 2, 7), ("south", 1, 5)]


def test_columns_in_any_position_with_quoted_values():
    text = 'id,amount,region,note\n1,100,"west, coast",x\n2,50,"west, coast","a,b"\n3,1,,y'
    assert summarize(text) == [("west, coast", 2, 150), ("", 1, 1)]
    assert summarize("region,amount") == []
    assert summarize("region,amount,region\nn,4,s") == [("n", 1, 4)]


def test_missing_columns():
    assert missing_column("") == "region"
    assert missing_column("amount,region2\nx,1") == "region"
    assert missing_column("region,total\n") == "amount"


def test_ragged_rows():
    assert ragged_row("region,amount\nn,1\nn,2,3") == 3
    assert ragged_row("region,amount\nn,x,extra") == 2
    assert ragged_row("region,amount\nn") == 2


def test_bad_amounts():
    assert bad_amount("region,amount\nn,1\ns,+5") == (3, "+5")
    assert bad_amount("region,amount\nn, 5") == (2, " 5")
    assert bad_amount("region,amount\nn,") == (2, "")
    assert bad_amount("region,amount\nn,-") == (2, "-")
    assert bad_amount("region,amount\nn,1_0") == (2, "1_0")
    assert bad_amount("region,amount\nn,1.5") == (2, "1.5")


def test_rows_count_records_not_lines():
    assert bad_amount('region,amount\n"a\nb",1\nc,zz') == (3, "zz")


def test_csv_errors_are_raised_as_is():
    err = error_of(summarize, 'region,amount\n"n,1')
    assert type(err) is UnterminatedQuote and err.line == 2
