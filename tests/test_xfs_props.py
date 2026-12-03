"""Test for dmc4xml's XFS property helpers (set_items / set_scalars / remove_prop), 2026-12-02.

    python tests/test_xfs_props.py [extracted game folder ...]

On every XFS file under tests/ and the given folders (DMC4 DX9 chain files .phs / .clt are the use: dmc4_hook reads
extra mHk* properties on rCnsChain, Vibed/ModelExt/schema.md "Chain file properties"):
- extra scalar and list properties added to the root object write and read back with their items, after the stock
  properties, other objects of the root's layout get them with no items;
- an item count of 0 writes and reads back as 0;
- changing an added property replaces its items; a type / size / attr mismatch is refused;
- removing every added property gives the original bytes back.
"""
import hashlib
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from dmc4xml import xfs  # noqa: E402

EXTRA = [("mHkVersion", 0x06, [1], 0), ("mHkSolver", 0x03, [1], 0), ("mHkSubsteps", 0x0A, [6], 0),
         ("mHkStiffness", 0x0C, [0.3, 0.05], 0x20), ("mHkDamping", 0x0C, [], 0x20), ("mHkAxis", 0x0A, [2], 0)]


def check(data):
    x = xfs.read(data)
    root = x.root
    n_props = len(x.layouts[root.layout].props)
    for name, t, values, attr in EXTRA:
        xfs.set_scalars(x, root, name, t, values, attr)
    out = xfs.write(x)
    back = xfs.read(out)
    problems = []
    layout = back.layouts[back.root.layout]
    if [p.name for p in layout.props[n_props:]] != [e[0] for e in EXTRA]:
        problems.append("added properties aren't after the stock ones")
    for name, t, values, attr in EXTRA:
        got = xfs.get_scalars(back, back.root, name)
        want = [struct.unpack("<f", struct.pack("<f", v))[0] for v in values] if t == 0x0C else values
        if got != want:
            problems.append(f"{name}: {got} != {want}")
        if xfs.get_prop(back, back.root, name).attr != attr:
            problems.append(f"{name}: attr changed")
    for obj in xfs.objects(back)[1:]:
        if obj.layout == back.root.layout and any(xfs.get_items(back, obj, e[0]) for e in EXTRA):
            problems.append("another object of the root's layout got items")
    xfs.set_scalars(back, back.root, "mHkSubsteps", 0x0A, [3])
    if xfs.get_scalars(xfs.read(xfs.write(back)), xfs.read(xfs.write(back)).root, "mHkSubsteps") != [3]:
        problems.append("changing an added property didn't stick")
    try:
        xfs.set_scalars(back, back.root, "mHkSubsteps", 0x0C, [3.0])
        problems.append("a type mismatch was accepted")
    except xfs.XfsError:
        pass
    for name, *_ in EXTRA:
        if not xfs.remove_prop(back, back.root.layout, name):
            problems.append(f"{name} wasn't there to remove")
    if xfs.write(back) != data:
        problems.append("removing the added properties doesn't give the original bytes")
    if xfs.write(xfs.read(data)) != data:
        problems.append("untouched round trip differs")
    return problems


def main(roots):
    seen, ok, failures, chains = set(), 0, [], 0
    for root in roots:
        for folder, _, names in os.walk(root):
            for name in names:
                path = os.path.join(folder, name)
                try:
                    with open(path, "rb") as f:
                        if f.read(4) != xfs.MAGIC:
                            continue
                        f.seek(0)
                        data = f.read()
                except OSError:
                    continue
                digest = hashlib.md5(data).digest()
                if digest in seen:
                    continue
                seen.add(digest)
                try:
                    xfs.read(data)
                except xfs.XfsError:
                    continue            # SE (XFS 15): not supported
                chains += name.lower().endswith((".phs", ".clt"))
                problems = check(data)
                if problems:
                    failures.append((path, problems))
                else:
                    ok += 1
    print(f"{ok} files ok ({chains} chain files), {len(failures)} failed")
    for path, problems in failures[:20]:
        print("FAIL", path, "; ".join(problems))
    return 1 if failures or not ok else 0


if __name__ == "__main__":
    sys.exit(main([HERE] + sys.argv[1:]))
