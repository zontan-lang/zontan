import os
import stat
import sys

OTHER_GROUP = "other"
ASCII_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")


def fail(message):
    print(message, file=sys.stderr)
    sys.exit(2)


def split_name(name):
    dot = name.rfind(".")
    if dot <= 0 or dot == len(name) - 1:
        return OTHER_GROUP, name, ""
    return name[dot + 1:].translate(ASCII_LOWER), name[:dot], name[dot:]


def free_name(folder, name, stem, suffix):
    if not os.path.lexists(os.path.join(folder, name)):
        return name
    n = 2
    while os.path.lexists(os.path.join(folder, f"{stem}-{n}{suffix}")):
        n += 1
    return f"{stem}-{n}{suffix}"


def main():
    if len(sys.argv) != 2:
        fail("usage: sortdir <dir>")
    root = sys.argv[1]
    if not os.path.isdir(root):
        fail(f"error: {root}: not a directory")
    moved = removed = 0
    for name in sorted(os.listdir(root), key=os.fsencode):
        path = os.path.join(root, name)
        info = os.lstat(path)
        if not stat.S_ISREG(info.st_mode):
            continue
        if info.st_size == 0:
            os.remove(path)
            print(f"REMOVED {name}")
            removed += 1
            continue
        group, stem, suffix = split_name(name)
        folder = os.path.join(root, group)
        os.makedirs(folder, exist_ok=True)
        target = free_name(folder, name, stem, suffix)
        os.rename(path, os.path.join(folder, target))
        print(f"MOVED {name} -> {group}/{target}")
        moved += 1
    print(f"{moved} moved, {removed} removed")


main()
