import string

KEY_CHARS = set(string.ascii_lowercase + string.digits + "_.")


class ConfigError(Exception):
    pass


class BadLine(ConfigError):
    def __init__(self, line: int, text: str):
        super().__init__(line, text)
        self.line = line
        self.text = text


class DuplicateKey(ConfigError):
    def __init__(self, key: str, line: int):
        super().__init__(key, line)
        self.key = key
        self.line = line


def parse_config(text: str) -> dict:
    settings = {}
    for line_number, raw in enumerate(text.split("\n"), start=1):
        line = raw.strip()
        if line == "" or line.startswith("#"):
            continue
        key, has_equals, value = line.partition("=")
        key = key.strip()
        if not has_equals or key == "" or not set(key) <= KEY_CHARS:
            raise BadLine(line_number, line)
        if key in settings:
            raise DuplicateKey(key, line_number)
        settings[key] = value.strip()
    return settings


def load_config(path: str) -> dict:
    with open(path, encoding="utf-8") as config_file:
        return parse_config(config_file.read())
