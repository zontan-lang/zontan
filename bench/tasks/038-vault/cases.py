import hashlib
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import blackbox
from blackbox import Case, run

REQUIRES = ["cryptography"]
PASSWORD = "correct horse"
AAD = b"vault v1"
OVERHEAD = 44
PLAINS = {
    "empty": b"",
    "one byte": b"x",
    "text": b"meet at noon\n" * 3,
    "block edges": bytes(range(256)) * 3,
    "large binary": random.Random(38).randbytes(300_000),
}


def sealed_ahead(password, plain, salt, nonce):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    key = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 100000, 32)
    return salt + nonce + AESGCM(key).encrypt(nonce, plain, AAD)


def opened_independently(password, locked):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    key = hashlib.pbkdf2_hmac("sha256", password.encode(), locked[:16], 100000, 32)
    return AESGCM(key).decrypt(locked[16:28], locked[28:], AAD)


def attempt(command, directory, name, args, files):
    case = Case(name, args, files=files)
    blackbox.stage(directory, case)
    result = run(command, args, directory)
    if result is None:
        return None, f"case {name!r}: did not finish within {blackbox.CASE_TIMEOUT_SECONDS} s"
    return result, None


def expect(name, result, code, error=False):
    problems = []
    if result.returncode != code:
        problems.append(f"exit code {result.returncode}, expected {code}")
    if result.stdout != "":
        problems.append(f"stdout is not empty: {blackbox.clip(result.stdout)!r}")
    if error and "error:" not in result.stderr:
        problems.append("stderr has no line starting with `error:`")
    if not problems:
        return []
    return [f"case {name!r}:\n" + "\n".join(f"- {p}" for p in problems) + f"\nstderr:\n{blackbox.clip(result.stderr)}"]


def lock_cases(command, workdir):
    failures = []
    for label, plain in PLAINS.items():
        name = f"lock {label}, opened by an independent decryptor"
        directory = workdir / f"lock-{label.replace(' ', '-')}"
        result, problem = attempt(command, directory, name, ["lock", "in", "out", PASSWORD], {"in": plain})
        if problem:
            failures.append(problem)
            continue
        failures += expect(name, result, 0)
        target = directory / "out"
        if not target.is_file():
            failures.append(f"case {name!r}: out was not written")
            continue
        locked = target.read_bytes()
        if len(locked) != len(plain) + OVERHEAD:
            failures.append(f"case {name!r}: out is {len(locked)} bytes, expected {len(plain) + OVERHEAD}")
            continue
        try:
            if opened_independently(PASSWORD, locked) != plain:
                failures.append(f"case {name!r}: an independent AES-GCM decryptor got other bytes")
        except Exception:
            failures.append(f"case {name!r}: an independent AES-256-GCM / PBKDF2 decryptor rejected out")
    return failures


def fresh_randomness(command, workdir):
    name = "two locks of one file differ in salt and nonce"
    outputs = []
    for index in range(2):
        directory = workdir / f"fresh-{index}"
        result, problem = attempt(command, directory, name, ["lock", "in", "out", PASSWORD], {"in": b"same"})
        if problem:
            return [problem]
        outputs.append((directory / "out").read_bytes() if (directory / "out").is_file() else b"")
    first, second = outputs
    if len(first) < OVERHEAD or len(second) < OVERHEAD:
        return [f"case {name!r}: out missing or too short"]
    problems = []
    if first[:16] == second[:16]:
        problems.append("the salt is the same")
    if first[16:28] == second[16:28]:
        problems.append("the nonce is the same")
    return [f"case {name!r}: " + ", ".join(problems)] if problems else []


def unlock_cases(command, workdir):
    failures = []
    rng = random.Random(7)
    for label, plain in PLAINS.items():
        locked = sealed_ahead(PASSWORD, plain, rng.randbytes(16), rng.randbytes(12))
        name = f"unlock a file sealed ahead: {label}"
        directory = workdir / f"unlock-{label.replace(' ', '-')}"
        result, problem = attempt(command, directory, name, ["unlock", "in", "out", PASSWORD], {"in": locked})
        if problem:
            failures.append(problem)
            continue
        failures += expect(name, result, 0)
        target = directory / "out"
        if not target.is_file() or target.read_bytes() != plain:
            failures.append(f"case {name!r}: out does not hold the original bytes")
    return failures


def unlock_unicode_password(command, workdir):
    password = "pässwörd ✓"
    locked = sealed_ahead(password, b"secret", b"S" * 16, b"N" * 12)
    name = "unlock with a non-ASCII password"
    directory = workdir / "unicode"
    result, problem = attempt(command, directory, name, ["unlock", "in", "out", password], {"in": locked})
    if problem:
        return [problem]
    failures = expect(name, result, 0)
    if not (directory / "out").is_file() or (directory / "out").read_bytes() != b"secret":
        failures.append(f"case {name!r}: out does not hold the original bytes")
    return failures


def refusals(command, workdir):
    failures = []
    locked = bytearray(sealed_ahead(PASSWORD, b"attack at dawn", b"s" * 16, b"n" * 12))
    refused = [("wrong password", PASSWORD + "x", bytes(locked)), ("empty password", "", bytes(locked))]
    for position in (0, 15, 16, 27, 28, 35, len(locked) - 17, len(locked) - 16, len(locked) - 1):
        damaged = bytearray(locked)
        damaged[position] ^= 0x01
        refused.append((f"byte {position} changed", PASSWORD, bytes(damaged)))
    for size in (0, 1, 15, 16, 43):
        refused.append((f"only {size} bytes", PASSWORD, bytes(locked[:size])))
    refused.append(("one byte appended", PASSWORD, bytes(locked) + b"\x00"))
    refused.append(("last byte removed", PASSWORD, bytes(locked[:-1])))
    for index, (label, password, data) in enumerate(refused):
        name = f"unlock refuses: {label}"
        directory = workdir / f"refuse-{index}"
        result, problem = attempt(command, directory, name, ["unlock", "in", "out", password], {"in": data})
        if problem:
            failures.append(problem)
            continue
        failures += expect(name, result, 1, error=True)
        if (directory / "out").exists():
            failures.append(f"case {name!r}: out was created")
    name = "a refused unlock leaves an existing out alone"
    directory = workdir / "refuse-existing"
    result, problem = attempt(command, directory, name, ["unlock", "in", "out", "nope"],
                              {"in": bytes(locked), "out": b"keep me"})
    if problem:
        failures.append(problem)
    else:
        failures += expect(name, result, 1, error=True)
        if (directory / "out").read_bytes() != b"keep me":
            failures.append(f"case {name!r}: out was changed")
    return failures


def usage_cases(command, workdir):
    failures = []
    scenarios = [
        ("no arguments", [], {}),
        ("unknown command", ["seal", "in", "out", PASSWORD], {"in": b"x"}),
        ("missing password", ["lock", "in", "out"], {"in": b"x"}),
        ("extra argument", ["lock", "in", "out", PASSWORD, "more"], {"in": b"x"}),
        ("lock of a missing file", ["lock", "nothing", "out", PASSWORD], {}),
        ("unlock of a missing file", ["unlock", "nothing", "out", PASSWORD], {}),
        ("out in a missing directory", ["lock", "in", "no/such/dir/out", PASSWORD], {"in": b"x"}),
    ]
    for index, (label, args, files) in enumerate(scenarios):
        name = f"error: {label}"
        result, problem = attempt(command, workdir / f"usage-{index}", name, args, files)
        failures += [problem] if problem else expect(name, result, 2, error=True)
    return failures


def round_trip(command, workdir):
    name = "lock then unlock gives the original"
    directory = workdir / "round-trip"
    plain = PLAINS["large binary"]
    first, problem = attempt(command, directory, name, ["lock", "in", "mid", PASSWORD], {"in": plain})
    if problem:
        return [problem]
    second = run(command, ["unlock", "mid", "back", PASSWORD], directory)
    if second is None:
        return [f"case {name!r}: unlock did not finish"]
    failures = expect(name, first, 0) + expect(name, second, 0)
    if not (directory / "back").is_file() or (directory / "back").read_bytes() != plain:
        failures.append(f"case {name!r}: the unlocked file differs from the original")
    return failures


def check(command, workdir):
    return (lock_cases(command, workdir) + fresh_randomness(command, workdir) + unlock_cases(command, workdir)
            + unlock_unicode_password(command, workdir) + refusals(command, workdir) + usage_cases(command, workdir)
            + round_trip(command, workdir))
