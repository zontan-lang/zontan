# Sales rollup from a CSV file

Write a command-line program `rollup` that reads sales records from a CSV file and prints a report.

```
rollup <file>
```

## Input

`<file>` is CSV text in the RFC 4180 style:

- Fields are separated by `,`. A record ends at `\n` or `\r\n`; the last record may have no line end. A blank line
  (nothing between two line ends) is skipped.
- A field that starts with `"` is quoted: it ends at the next `"` that is not doubled, `""` inside stands for one
  `"`, and `,` and line breaks inside are data. Line breaks inside a quoted field are `\n`. Spaces are data.
- The first record is the header. It has the columns `region`, `product`, `qty` and `price` (exact names, in any
  order, among any other columns, which are ignored). If a name appears twice, the first one counts.
- Every other record is a sale. It must have as many fields as the header. `qty` is one or more digits `0-9`. `price` is
  one or more digits, a `.` and exactly two digits (`12.50`, `0.05`).

## Output

Group the sales by the exact pair (`region`, `product`); either may be empty text. For each group print one record:
region, product, the number of sales (`orders`), the sum of `qty` (`quantity`) and the revenue, the sum over its sales
of `qty` times `price`, written with exactly two decimals (`1234.50`).

Stdout is a CSV report: the header record `region,product,orders,quantity,revenue`, then one record per group, sorted
by revenue, highest first, then by region, then by product (each ascending, compared by byte order). A field is
quoted when it contains `,`, `"`, `\r` or `\n`, with `"` doubled inside, and otherwise written as it is. Every record,
the last too, ends with `\n`. A file with a header and no sales prints only the header record. Money is exact: use
integer cents, not floating point.

## Errors

Exit 1, nothing on stdout, a line on stderr starting with `error:`:

- the file cannot be read;
- the text is malformed: a quoted field is never closed, or something other than `,` or a line end follows a closing
  quote (other deviations are not tested);
- the file has no records, or the header lacks one of the four columns;
- a sale has a different number of fields than the header, a `qty` that is not digits, or a `price` that is not of the
  form above. Report the first failing record in file order.

Exit 2, nothing on stdout, a line on stderr starting with `error:`: not exactly one argument.
