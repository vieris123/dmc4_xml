"""Round-trip test for the dmc4xml `.atk` (rAttackStatusData) codec.

    python tests/test_atk.py [extracted game folder ...] [--show FILE]

Every DX9 `ATK\\0` file (`.atk`, or an old arctool's `.rAttackStatusData`) under the given folders (default:
E:\\DMC mod stuffs\\arctool) must come back byte-identical through read -> write (Special Edition files are reported
as unsupported); an entry rebuilt field by field from its values must equal the original, and a file with an entry
appended must read back with it. `--show collision\\pl000.atk` prints a file's entries.
"""
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from dmc4xml import atk  # noqa: E402

DEFAULT_ROOT = r"E:\DMC mod stuffs\arctool"


def find(roots):
    seen = set()
    for root in roots:
        for folder, _, names in os.walk(root):
            for name in names:
                ext = name.rsplit(".", 1)[-1].lower()
                if ext not in ("atk", "rattackstatusdata"):   # the names extraction tools give it
                    continue
                path = os.path.join(folder, name)
                with open(path, "rb") as f:
                    if f.read(4) != atk.MAGIC:
                        continue
                    f.seek(0)
                    data = f.read()
                digest = hashlib.md5(data).digest()
                if digest in seen:
                    continue
                seen.add(digest)
                yield path, data


def check(data):
    a = atk.read(data)
    problems = []
    if atk.write(a) != data:
        problems.append("round trip differs")
    for i, e in enumerate(a.entries):
        rebuilt = atk.Entry(e.name, **e.fields())
        if e.name_raw.split(b"\0", 1)[0] == e.name_raw.rstrip(b"\0"):
            rebuilt.name_raw = e.name_raw
        if rebuilt.words != e.words:
            problems.append(f"entry {i} ({e.name}) doesn't rebuild from its fields")
            break
    added = atk.Entry("albam_test", damage=123.5, attack_lv=2, blown_angle_type=1, hit_se=-1)
    a.entries.append(added)
    b = atk.read(atk.write(a))
    if len(b.entries) != len(a.entries) or b.entries[-1].fields() != added.fields() or b.trailer != a.trailer:
        problems.append("an appended entry doesn't read back")
    return a, problems


def main(argv):
    roots, shows = [], []
    it = iter(argv)
    for arg in it:
        if arg == "--show":
            shows.append(next(it).lower().replace("/", "\\"))
        else:
            roots.append(arg)
    roots = roots or [DEFAULT_ROOT]
    failures = count = 0
    for path, data in find(roots):
        count += 1
        try:
            a, problems = check(data)
        except atk.AtkError as err:
            print(f"unsupported {path}: {err}")
            count -= 1
            continue
        if problems:
            failures += 1
            print(f"FAIL {path}: {'; '.join(problems)}")
        if any(path.lower().replace("/", "\\").endswith(s) for s in shows):
            print(f"{path}: {len(a.entries) - 1} entries, unk {a.unk}, trailer {len(a.trailer)} B")
            for i, e in enumerate(a.entries[:-1]):
                print(f"  {i:3} {e.name:<16} " + " ".join(f"{k}={v:g}" if isinstance(v, float) else f"{k}={v}"
                                                         for k, v in e.fields().items()))
    print(f"{count} files, " + ("all byte-identical" if not failures else f"{failures} failure(s)"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
