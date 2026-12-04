import base64
import hashlib
import hmac
import random
from pathlib import Path

from blackbox import Case

KEY = "manifest-secret"
OTHER_KEY = "another-secret"
LARGE_BYTES = 50 * 1024 * 1024
LARGE_ENV = {"MANIFEST_KEY": KEY}
ENV = {"MANIFEST_KEY": KEY}
TREE = {
    "a.txt": "abc",
    "sub/b.txt": "x",
    "sub/deep/c.txt": "deep file\n",
    "z.txt": "last",
}


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def entries(files):
    names = sorted(files, key=lambda name: name.encode())
    return [f"{digest(files[name])}  {name}" for name in names]


def signature(lines, key=KEY):
    message = "".join(line + "\n" for line in lines).encode()
    return "signature: " + base64.b64encode(hmac.new(key.encode(), message, hashlib.sha256).digest()).decode()


def manifest_text(files, key=KEY):
    lines = entries(files)
    return "\n".join(lines + [signature(lines, key)]) + "\n"


def tree_files(files):
    return {f"tree/{name}": text for name, text in files.items()}


def build_case(name, files, expected=None, key=KEY, dirs=None):
    return Case(name, ["build", "tree"], files=tree_files(files), dirs=dirs or ["tree"], env={"MANIFEST_KEY": key},
                stdout=expected if expected is not None else manifest_text(files, key))


def check_case(name, files, manifest, lines, problems, ok, key=KEY, extra=None):
    return Case(name, ["check", "tree", "manifest.txt"],
                files={**tree_files(files), "manifest.txt": manifest, **(extra or {})}, dirs=["tree"],
                env={"MANIFEST_KEY": key},
                stdout="".join(line + "\n" for line in lines) + f"{ok} ok, {problems} problems\n",
                exit_code=0 if problems == 0 else 1)


def bad_signature_case(name, files, manifest, key=KEY):
    return Case(name, ["check", "tree", "manifest.txt"], files={**tree_files(files), "manifest.txt": manifest},
                dirs=["tree"], env={"MANIFEST_KEY": key}, stdout="", exit_code=2, stderr_has=["bad signature"])


def usage_case(name, args, env=None, files=None):
    return Case(name, args, files=files or {"manifest.txt": manifest_text(TREE), **tree_files(TREE)}, dirs=["tree"],
                env=ENV if env is None else env, stdout="", exit_code=2, stderr_has=["usage:"])


def error_case(name, args, files=None):
    return Case(name, args, files=files or {}, env=ENV, stdout="", exit_code=2, stderr_has=["error:"])


def replace_line(manifest, index, text):
    lines = manifest.splitlines()
    lines[index] = text
    return "\n".join(lines) + "\n"


def cases():
    base = manifest_text(TREE)
    paths = sorted(TREE, key=lambda n: n.encode())
    all_ok = [f"OK {p}" for p in paths]
    changed = {**TREE, "a.txt": "abd"}
    removed = {k: v for k, v in TREE.items() if k != "sub/b.txt"}
    added = {**TREE, "new/extra.txt": "hi"}
    order_files = {"a/b": "1", "a.txt": "2", "a-b": "3", "Q": "4"}
    found = [
        build_case("worked example", {"a.txt": "abc", "sub/b.txt": "x"}),
        build_case("nested directories", TREE),
        build_case("empty directory", {}),
        build_case("directory with only empty subdirectories", {}, dirs=["tree/x/y", "tree/z"]),
        build_case("empty file", {"empty.bin": ""}),
        build_case("sort by bytes, not by directory", order_files),
        build_case("uppercase before lowercase", {"b.txt": "1", "Z.txt": "2", "a.txt": "3", "_.txt": "4"}),
        build_case("non-ascii name", {"café.txt": "é", "cafe.txt": "e"}),
        build_case("spaces in name", {"my file.txt": "x", "dir one/two words.txt": "y"}),
        build_case("another key", TREE, key=OTHER_KEY),
        build_case("multi-megabyte file", {"big.txt": "0123456789abcdef" * 200_000, "small.txt": "s"}),
        Case("path is the argument", ["build", "./tree/"], files=tree_files({"a.txt": "abc"}), env=ENV,
             stdout=manifest_text({"a.txt": "abc"})),

        check_case("all ok", TREE, base, all_ok, 0, 4),
        check_case("empty directory", {}, manifest_text({}), [], 0, 0),
        check_case("changed byte", changed, base, ["CHANGED a.txt" if p == "a.txt" else f"OK {p}" for p in paths], 1, 3),
        check_case("removed file", removed, base, ["MISSING sub/b.txt" if p == "sub/b.txt" else f"OK {p}" for p in paths],
                   1, 3),
        check_case("added file", added, base, all_ok + ["NEW new/extra.txt"], 1, 4),
        check_case("added files sorted", {**TREE, "q.txt": "1", "b.txt": "2"}, base, all_ok + ["NEW b.txt", "NEW q.txt"],
                   2, 4),
        check_case("changed, missing and new together",
                   {"a.txt": "abd", "sub/b.txt": "x", "n.txt": "1"},
                   manifest_text({"a.txt": "abc", "gone.txt": "bye", "sub/b.txt": "x"}),
                   ["CHANGED a.txt", "MISSING gone.txt", "OK sub/b.txt", "NEW n.txt"], 3, 1),
        check_case("empty file ok", {"e.txt": ""}, manifest_text({"e.txt": ""}), ["OK e.txt"], 0, 1),
        check_case("manifest without trailing newline", TREE, base.rstrip("\n"), all_ok, 0, 4),
        check_case("signature without padding", TREE, base.rstrip("\n").rstrip("=") + "\n", all_ok, 0, 4),

        bad_signature_case("tampered path line", TREE, replace_line(base, 0, base.splitlines()[0].replace("a.txt", "a.tx2"))),
        bad_signature_case("tampered digest line", TREE, replace_line(base, 1, "0" * 64 + "  sub/b.txt")),
        bad_signature_case("tampered signature", TREE, replace_line(base, 4, "signature: " + "A" * 43 + "=")),
        bad_signature_case("wrong key", TREE, base, key=OTHER_KEY),
        bad_signature_case("signature line missing", TREE, "\n".join(base.splitlines()[:-1]) + "\n"),
        bad_signature_case("empty manifest", TREE, ""),
        bad_signature_case("signature not base64", TREE, replace_line(base, 4, "signature: !!!not base64!!!")),
        bad_signature_case("signature line first", TREE, "\n".join([base.splitlines()[-1], *base.splitlines()[:-1]]) + "\n"),
        bad_signature_case("line dropped from the middle", TREE, "\n".join(base.splitlines()[:1] + base.splitlines()[2:]) + "\n"),
        Case("bad signature prints nothing on stdout", ["check", "tree", "manifest.txt"],
             files={**tree_files(changed), "manifest.txt": replace_line(base, 0, "bogus")}, dirs=["tree"], env=ENV,
             stdout="", exit_code=2, stderr_has=["bad signature"]),

        usage_case("no arguments", []),
        usage_case("unknown subcommand", ["verify", "tree"]),
        usage_case("build without directory", ["build"]),
        usage_case("build with two arguments", ["build", "tree", "extra"]),
        usage_case("check with one argument", ["check", "tree"]),
        usage_case("check with three arguments", ["check", "tree", "manifest.txt", "x"]),
        usage_case("build without key", ["build", "tree"], env={}),
        usage_case("check without key", ["check", "tree", "manifest.txt"], env={}),
        usage_case("empty key", ["build", "tree"], env={"MANIFEST_KEY": ""}),
        usage_case("usage before missing directory", ["build", "nope"], env={}),
        error_case("build of a missing directory", ["build", "nope"]),
        error_case("build of a file", ["build", "plain.txt"], files={"plain.txt": "x"}),
        error_case("check of a missing directory", ["check", "nope", "manifest.txt"], files={"manifest.txt": base}),
        Case("check with a missing manifest", ["check", "tree", "nope.txt"], files=tree_files(TREE), dirs=["tree"],
             env=ENV, stdout="", exit_code=2, stderr_has=["error:"]),
    ]
    return found


def large(workdir):
    tree = Path(workdir) / "tree"
    tree.mkdir(exist_ok=True)
    big = tree / "big.bin"
    if not big.is_file() or big.stat().st_size != LARGE_BYTES:
        block = random.Random(2500).randbytes(1 << 20)
        with big.open("wb") as handle:
            for index in range(LARGE_BYTES >> 20):
                handle.write(block[index:] + block[:index])
    (tree / "small.txt").write_text("small")
    return ["build", "tree"], None
