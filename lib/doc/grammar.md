# Grammar

Names: `NAME` is a value or function name, `TYPE_NAME` a type, variant or constant name, `NL` a newline that ends
a statement (`zontan doc spec`, §2). Expressions follow the precedence table of §5.

```
file        = "module" NAME NL { import NL } { item NL }
import      = "import" NAME { "." NAME } "(" imported { "," imported } [ "," ] ")"
imported    = ( NAME [ "as" NAME ] | TYPE_NAME [ "as" TYPE_NAME ] )
item        = [ "pub" ] ( fn_decl | struct_decl | enum_decl | const_decl ) | test_decl
fn_decl     = "fn" NAME [ type_params ] "(" [ params ] ")" "->" type [ uses ] { contract } block
type_params = "[" TYPE_NAME { "," TYPE_NAME } "]"
params      = param { "," param } [ "," ]
param       = NAME ":" [ "mut" ] type
uses        = "uses" NAME { "," NAME }
contract    = ( "requires" | "ensures" ) expr
struct_decl = "struct" TYPE_NAME [ type_params ] "{" fields "}"
fields      = NAME ":" type { "," NAME ":" type } [ "," ]
enum_decl   = "enum" TYPE_NAME [ type_params ] "{" variant { "," variant } [ "," ] "}"
variant     = TYPE_NAME [ "(" type { "," type } ")" | "{" fields "}" ]
const_decl  = "const" TYPE_NAME ":" type "=" expr
test_decl   = "test" STRING [ uses ] block
type        = TYPE_NAME [ "[" type { "," type } "]" ] | "fn" "(" [ type { "," type } ] ")" "->" type
block       = "{" { stmt NL } [ expr ] "}"
stmt        = "let" [ "mut" ] NAME [ ":" type ] "=" expr
            | place ( "=" | "+=" | "-=" | "*=" | "/=" | "%=" ) expr
            | "for" NAME "in" expr block
            | "while" expr block
            | "break" | "continue" | "return" [ expr ]
            | "assert" expr
            | expr
place       = NAME { "." NAME | "[" expr "]" }
call        = expr "(" [ arg { "," arg } [ "," ] ] ")"
arg         = "mut" NAME { "." NAME } | expr
```
