import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from blackbox import Case

HEADER = "region,product,orders,quantity,revenue\n"
SALES = "region,product,qty,price\nnorth,pen,3,1.50\nsouth,pen,2,1.50\nnorth,ink,1,12.00\nnorth,pen,4,1.50\n"


def ran(name, text, stdout, args=None):
    return Case(name, args if args is not None else ["sales.csv"], files={"sales.csv": text}, stdout=stdout)


def failed(name, text, code=1, args=None):
    return Case(name, args if args is not None else ["sales.csv"], files={"sales.csv": text}, stdout="",
                exit_code=code, stderr_has=["error:"])


def cases():
    return [
        ran("plain", SALES, HEADER + "north,ink,1,1,12.00\nnorth,pen,2,7,10.50\nsouth,pen,1,2,3.00\n"),
        ran("columns in any order with extras", "price,note,qty,product,region\n2.25,x,4,tea,east\n0.10,y,1,tea,east\n",
            HEADER + "east,tea,2,5,9.10\n"),
        ran("header only", "region,product,qty,price\n", HEADER),
        ran("header without line end", "region,product,qty,price", HEADER),
        ran("no final line end", "region,product,qty,price\na,b,1,1.00", HEADER + "a,b,1,1,1.00\n"),
        ran("crlf and blank lines", "region,product,qty,price\r\n\r\na,b,1,1.00\r\n\r\na,b,2,1.00\r\n\r\n",
            HEADER + "a,b,2,3,3.00\n"),
        ran("quoted fields", 'region,product,qty,price\n"north, west","say ""hi""",2,3.00\n"north, west","say ""hi""",1,0.05\n',
            HEADER + '"north, west","say ""hi""",2,3,6.05\n'),
        ran("line break in a quoted field", 'region,product,qty,price\n"a\nb",c,1,1.00\n',
            HEADER + '"a\nb",c,1,1,1.00\n'),
        ran("quoted header names", '"region","product","qty","price"\na,b,1,2.00\n', HEADER + "a,b,1,1,2.00\n"),
        ran("empty region and product", "region,product,qty,price\n,,2,1.00\n,,1,1.00\n", HEADER + ",,2,3,3.00\n"),
        ran("spaces are data", "region,product,qty,price\na ,b ,1,1.00\na,b,1,1.00\n",
            HEADER + "a,b,1,1,1.00\na ,b ,1,1,1.00\n"),
        ran("order: revenue, then region, then product",
            "region,product,qty,price\nb,x,1,5.00\na,y,1,5.00\na,x,1,5.00\nz,z,1,9.00\nc,c,1,1.00\n",
            HEADER + "z,z,1,1,9.00\na,x,1,1,5.00\na,y,1,1,5.00\nb,x,1,1,5.00\nc,c,1,1,1.00\n"),
        ran("byte order of text", "region,product,qty,price\nb,x,1,1.00\nB,x,1,1.00\n\u00e9,x,1,1.00\ne,x,1,1.00\n",
            HEADER + "B,x,1,1,1.00\nb,x,1,1,1.00\ne,x,1,1,1.00\n\u00e9,x,1,1,1.00\n"),
        ran("exact money", "region,product,qty,price\na,b,3,0.10\na,b,3,0.20\na,b,1,0.07\n", HEADER + "a,b,3,7,0.97\n"),
        ran("large sums", "region,product,qty,price\na,b,1000000,99999.99\na,b,1000000,99999.99\n",
            HEADER + "a,b,2,2000000,199999980000.00\n"),
        ran("duplicate column: first counts", "region,qty,product,qty,price\na,2,b,9,1.00\n", HEADER + "a,b,1,2,2.00\n"),
        ran("zero quantity", "region,product,qty,price\na,b,0,5.00\n", HEADER + "a,b,1,0,0.00\n"),
        failed("file missing", "", args=["nothing.csv"]),
        failed("unterminated quote", 'region,product,qty,price\na,"b,1,1.00\n'),
        failed("text after a closing quote", 'region,product,qty,price\na,"b"x,1,1.00\n'),
        failed("empty file", ""),
        failed("only blank lines", "\n\n"),
        failed("missing column", "region,product,qty\na,b,1\n"),
        failed("header names are exact", "Region,product,qty,price\na,b,1,1.00\n"),
        failed("short row", "region,product,qty,price\na,b,1\n"),
        failed("long row", "region,product,qty,price\na,b,1,1.00,x\n"),
        failed("quantity not digits", "region,product,qty,price\na,b,1.5,1.00\n"),
        failed("negative quantity", "region,product,qty,price\na,b,-1,1.00\n"),
        failed("empty quantity", "region,product,qty,price\na,b,,1.00\n"),
        failed("price without cents", "region,product,qty,price\na,b,1,5\n"),
        failed("price with one decimal", "region,product,qty,price\na,b,1,5.5\n"),
        failed("price with three decimals", "region,product,qty,price\na,b,1,5.500\n"),
        failed("price with a sign", "region,product,qty,price\na,b,1,-5.00\n"),
        failed("bad row after good rows", "region,product,qty,price\na,b,1,1.00\na,b,x,1.00\n"),
        failed("no argument", SALES, code=2, args=[]),
        failed("two arguments", SALES, code=2, args=["sales.csv", "sales.csv"]),
    ]
