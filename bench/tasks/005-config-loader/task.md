# Config loader

Parse a `key = value` configuration file.

- Split the text into lines on `"\n"`; line numbers are 1-based. Trim each line.
- Skip empty lines and lines starting with `#`.
- Split every other line at its **first** `=`, then trim the key and the value. The value may be empty.
- A line fails as a bad line, reporting its number and its trimmed text, when it has no `=` or when its key is empty or
  contains a character outside `a-z`, `0-9`, `_` and `.`.
- A key that appears twice fails as a duplicate key, reporting the key and the line number of its second occurrence.
- Stop at the first failure.
- `load_config` reads the file at `path`, then parses it. A file that cannot be read is an I/O error.

## Interface (Zontan)

Module `config`:

```
import std.fs (read_file, FsError)

pub enum ConfigError {
    Io(FsError),
    BadLine { line: Int, text: Str },
    DuplicateKey { key: Str, line: Int },
}

pub fn parse_config(text: Str) -> Result[Map[Str, Str], ConfigError]
pub fn load_config(path: Str) -> Result[Map[Str, Str], ConfigError] uses fs
```

## Interface (Python)

File `solution.py`:

```python
class ConfigError(Exception): ...

class BadLine(ConfigError):
    def __init__(self, line: int, text: str): ...  # same-named attributes

class DuplicateKey(ConfigError):
    def __init__(self, key: str, line: int): ...  # same-named attributes

def parse_config(text: str) -> dict[str, str]: ...  # raises ConfigError
def load_config(path: str) -> dict[str, str]: ...  # a missing file raises FileNotFoundError
```
