"""Special Edition collision data as DX9's: dmc4xml `atk.read_se` and `col.read_se`.

    python tests/test_se_collision.py

1. SE Dante against DX9 Dante (the same attacks and hitboxes; arctool\\SE Dante, arctool\\uPlayerDante-vanilla):
   every converted `.atk` entry has DX9's name and 18 words, every converted `.col` DX9's groups and shape words
   (pos0.w / pos1.w, padding, aside), and the written files read back with the DX9 readers.
2. Every SE `.atk` / `.col` of the SE player arcs on disk (SE Dante, uPlayerNero-SE, uPlayerVergil) converts and reads
   back; the SE-only attack members that differ from the defaults are counted.
SE arcs name these files by their class hash: `.342366F0` = rAttackStatusData, `.5B9071CF` = rCollisionShape.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from dmc4xml import atk, col  # noqa: E402

ARCTOOL = r"E:\DMC mod stuffs\arctool"
SE_DANTE = os.path.join(ARCTOOL, "SE Dante", "uPlayerDante", "Collision")
DX9_DANTE = os.path.join(ARCTOOL, "uPlayerDante-vanilla", "Collision")
SE_ARCS = [os.path.join(ARCTOOL, "SE Dante"), os.path.join(ARCTOOL, "uPlayerNero-SE"), os.path.join(ARCTOOL, "uPlayerVergil")]
ATK_EXT, COL_EXT = ".342366f0", ".5b9071cf"
# data SE changed, not the format: (file, group, shape, differing words)
KNOWN = {("wp005.5b9071cf", 0, 0, (3,))}   # a Rebellion hitbox radius: 25 in SE, 75 in DX9


def read(path):
    with open(path, "rb") as f:
        return f.read()


def main():
    failures = []
    if not os.path.isdir(SE_DANTE):
        print(f"skipped: {SE_DANTE} isn't there")
        return 0
    entries = shapes = 0
    for name in sorted(os.listdir(SE_DANTE)):
        stem, ext = os.path.splitext(name)
        se = read(os.path.join(SE_DANTE, name))
        if ext.lower() == ATK_EXT:
            dx_path = os.path.join(DX9_DANTE, stem + ".atk")
            converted, _extras = atk.read_se(se)
            dx = atk.read(read(dx_path))
            bad = [i for i, (a, b) in enumerate(zip(converted.entries, dx.entries))
                   if a.name != b.name or a.words != b.words]
            if len(converted.entries) != len(dx.entries) or bad:
                failures.append(f"{name}: entries differ from DX9's ({len(converted.entries)} / {len(dx.entries)}, {bad[:5]})")
            if atk.read(atk.write(converted)).entries[-1].words != converted.entries[-1].words:
                failures.append(f"{name}: the written DX9 file doesn't read back")
            entries += len(converted.entries)
        elif ext.lower() == COL_EXT:
            dx_path = os.path.join(DX9_DANTE, stem + ".col")
            converted, _names = col.read_se(se)
            dx = col.read(read(dx_path))
            for g, (ga, gb) in enumerate(zip(converted.groups, dx.groups)):
                if (ga.kind, ga.flags, ga.pad, len(ga.shapes)) != (gb.kind, gb.flags, gb.pad, len(gb.shapes)):
                    failures.append(f"{name}: group {g} differs")
                for s, (sa, sb) in enumerate(zip(ga.shapes, gb.shapes)):
                    wa, wb = list(sa.words()), list(sb.words())
                    wa[7] = wb[7] = wa[11] = wb[11] = 0
                    if wa != wb and (name.lower(), g, s, tuple(k for k in range(16) if wa[k] != wb[k])) not in KNOWN:
                        failures.append(f"{name}: group {g} shape {s} differs")
                shapes += len(ga.shapes)
            if len(converted.groups) != len(dx.groups):
                failures.append(f"{name}: {len(converted.groups)} groups, DX9 {len(dx.groups)}")
            if col.write(col.read(col.write(converted))) != col.write(converted):
                failures.append(f"{name}: the written DX9 file doesn't read back")
    print(f"SE Dante against DX9 Dante: {entries} attack entries, {shapes} shapes")

    counts = {"atk": 0, "col": 0}
    varying = {}
    for root in SE_ARCS:
        for folder, _, names in os.walk(root):
            for name in names:
                ext = os.path.splitext(name)[1].lower()
                path = os.path.join(folder, name)
                data = read(path) if ext in (ATK_EXT, COL_EXT, ".atk", ".col") else b""
                if ext == ".atk" and data[4:6] == bytes((atk.SE_VERSION, 0)):   # newer arctools: native extensions
                    ext = ATK_EXT
                if ext == ".col" and col.layout(data) == "se":
                    ext = COL_EXT
                try:
                    if ext == ATK_EXT:
                        converted, extras = atk.read_se(data)
                        written = atk.write(converted)
                        back = atk.read(written)
                        counts["atk"] += 1
                        # the SE members travel in the ATKX block: SE's bytes +0x58..+0x6B as they are, read back
                        count = len(converted.entries)
                        se_records = [data[8 + i * 0x6C + 0x58: 8 + i * 0x6C + 0x6C] for i in range(count)]
                        default = all(e == {k: atk.SE_DEFAULTS[k] for k in atk.SE_FIELDS} for e in extras)
                        if default != (back.ext is None) or (not default and (
                                [e.ext_raw for e in back.entries] != se_records
                                or [e.extras() for e in back.entries] != extras or atk.write(back) != written)):
                            failures.append(f"{path}: the SE members don't round-trip through the ATKX block")
                        if default and len(written) != 8 + count * atk.ENTRY_SIZE:
                            failures.append(f"{path}: an all-default file got an ATKX block")
                        for e in extras:
                            for k, v in e.items():
                                if v != atk.SE_DEFAULTS[k]:
                                    varying[k] = varying.get(k, 0) + 1
                    elif ext == COL_EXT:
                        converted, _names = col.read_se(data)
                        col.read(col.write(converted))
                        counts["col"] += 1
                except (atk.AtkError, col.ColError) as err:
                    failures.append(f"{path}: {err}")
    print(f"SE player arcs: {counts['atk']} .atk and {counts['col']} .col converted; SE-only attack members off "
          f"their defaults: {varying or 'none'}")
    failures += ext_checks()
    for f in failures:
        print("FAIL", f)
    print("all ok" if not failures else f"{len(failures)} failure(s)")
    return 1 if failures else 0


def ext_checks():
    """the ATKX block on a made-up file: written only when needed, other record sizes read, a damaged block kept"""
    out = []
    a = atk.Atk([atk.Entry("one", damage=10.0), atk.Entry("two", damage=20.0)])
    plain = atk.write(a)
    if len(plain) != 8 + 2 * atk.ENTRY_SIZE or atk.read(plain).ext is not None:
        out.append("an all-default file got an ATKX block")
    a.entries[1].blown_spd_y_rate = 0.7
    a.entries[0].em12_no_counter = 1
    data = atk.write(a)
    b = atk.read(data)
    if b.ext != (atk.EXT_VERSION, atk.EXT_RECORD_SIZE) or len(data) != len(plain) + 12 + 2 * 0x14 \
            or abs(b.entries[1].blown_spd_y_rate - 0.7) > 1e-6 or b.entries[0].em12_no_counter != 1 \
            or b.entries[0].slow_rate != 1.0 or atk.write(b) != data:
        out.append("a non-default member doesn't round-trip through the ATKX block")
    # a reader takes the fields it knows: a longer record keeps its extra bytes, a shorter one reads the rest as defaults
    longer = bytearray(plain) + atk.EXT_HEADER.pack(b"ATKX", 1, 2, 0x18) + (atk.EXT_DEFAULT + b"\x11" * 4) * 2
    c = atk.read(bytes(longer))
    if c.ext != (1, 0x18) or atk.write(c) != bytes(longer) or c.entries[0].extras_default() is False:
        out.append("a longer ATKX record doesn't round-trip")
    shorter = bytes(plain) + atk.EXT_HEADER.pack(b"ATKX", 1, 2, 0x10) + atk.EXT_DEFAULT[:0x10] * 2
    d = atk.read(shorter)
    if d.ext != (1, 0x10) or d.entries[1].em12_no_counter != 0 or d.entries[1].blown_spd_y_rate != 1.0:
        out.append("a shorter ATKX record doesn't read")
    damaged = bytes(plain) + atk.EXT_HEADER.pack(b"ATKX", 1, 5, 0x14)   # count isn't the entries': not a block
    e = atk.read(damaged)
    if e.ext is not None or atk.write(e) != damaged:
        out.append("a block that doesn't match the entries isn't kept as the trailer")
    print("ATKX block:", "ok" if not out else out)
    return out


if __name__ == "__main__":
    sys.exit(main())
