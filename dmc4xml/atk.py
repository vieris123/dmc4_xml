"""DMC4 DX9 attack data (`.atk` = rAttackStatusData, `ATK\\0`): byte-exact reader and writer, plain Python. One
`kAttackStatus` per entry: what a hit does (damage, levels, hit stop, reactions, hit mark / sound, style points, DT
gain, flags, knock direction, element). The game's loader (0x464930) keeps the file in memory and uses each 0x58-byte
entry in place; its writer (0x464A90) writes the header and `memcpy`s the entries (Vibed/RE/resource_loaders_writers.md).
A hitbox group takes entry k of the character's `.atk` (`collision/pl000.atk` ...) through the `.rCollisionIdxData`
rows; dmc4_hook's MoveDef `<shell atk= entry=>` copies one into its capsule.

- header 8: `ATK\\0`, u16 version (0 in all 61 DX9 files), u16 entry count. Special Edition files are version 8 with
  0x6C-byte entries (DX9's
  entry + five SE members): read() refuses them, read_se() converts them.
- entry 0x58 (`kAttackStatus`, dmc4_hook sdk/uCollisionMgr.hpp): char mAsName[16]; s32 mAttackID; f32 mDamageValue;
  s32 mAttackLv, mAttackLvI, mAttackLvB, mRangeType, mHitStopTimer, mDamageType, mDamageTypeI, mDamageTypeB,
  mHitmarkAngle, mHitSE; f32 mStylishPoint, mStylishTimer, mDTAdd; s32 mAttackFlag, mBlownAngleType, mElementType.
- the "ATKX" block (2026-12-04, Vibed/RE/blown_speed_rate.md), optional, right after the last entry: char[4] `ATKX`,
  u16 version 1, u16 count (= the header's), u32 record size (0x14), then one record per entry in entry order: f32
  mSlowRate (1.0), s32 mSlowTimer (0), s32 mClothDam (0), f32 mBlownSpdYRate (1.0), u8 mEm12NoCounter (0), 3 pad =
  SE's entry +0x58..+0x6B as they are. The DX9 loader walks only the header's count of entries, so the game ignores
  it; dmc4_hook sdk/BlownRate reads mBlownSpdYRate from it. No block = every entry at the defaults. The members are
  entry fields (SE_FIELDS: slow_rate ... em12_no_counter); write() adds the block when the file had one or an entry
  is off the defaults, so DX9 files stay byte-identical.
- anything after the last entry (and the block) is kept as `trailer`.

Values are kept as the raw 32-bit words (floats too, so NaN payloads survive); the field properties convert. The
name keeps its 16 raw bytes (bytes after the terminating NUL are kept until the name is assigned).

    a = atk.read(data); data == atk.write(a)
    e = a.entries[14]; e.name, e.damage, e.blown_angle_type
    a.entries.append(atk.Entry(name="my_kick", damage=120.0, attack_lv=2))
"""
import struct

MAGIC = b"ATK\0"
HEADER = struct.Struct("<4sHH")
ENTRY = struct.Struct("<16s18I")
ENTRY_SIZE = ENTRY.size            # 0x58

# (name, kind) of the 18 words after the name, in file order; kind f = f32, i = s32
FIELDS = (
    ("attack_id", "i"), ("damage", "f"), ("attack_lv", "i"), ("attack_lv_i", "i"), ("attack_lv_b", "i"),
    ("range_type", "i"), ("hit_stop", "i"), ("damage_type", "i"), ("damage_type_i", "i"), ("damage_type_b", "i"),
    ("hitmark_angle", "i"), ("hit_se", "i"), ("stylish_point", "f"), ("stylish_timer", "f"), ("dt_add", "f"),
    ("attack_flag", "i"), ("blown_angle_type", "i"), ("element", "i"),
)
GAME_NAMES = {   # the kAttackStatus member of each field
    "attack_id": "mAttackID", "damage": "mDamageValue", "attack_lv": "mAttackLv", "attack_lv_i": "mAttackLvI",
    "attack_lv_b": "mAttackLvB", "range_type": "mRangeType", "hit_stop": "mHitStopTimer",
    "damage_type": "mDamageType", "damage_type_i": "mDamageTypeI", "damage_type_b": "mDamageTypeB",
    "hitmark_angle": "mHitmarkAngle", "hit_se": "mHitSE", "stylish_point": "mStylishPoint",
    "stylish_timer": "mStylishTimer", "dt_add": "mDTAdd", "attack_flag": "mAttackFlag",
    "blown_angle_type": "mBlownAngleType", "element": "mElementType",
}


class AtkError(ValueError):
    pass


def _word_of(kind, value):
    if kind == "f":
        return struct.unpack("<I", struct.pack("<f", value))[0]
    return value & 0xFFFFFFFF


def _value_of(kind, word):
    if kind == "f":
        return struct.unpack("<f", struct.pack("<I", word))[0]
    return word - 0x100000000 if word & 0x80000000 else word


def _field(index, kind):
    return property(lambda self: _value_of(kind, self.words[index]),
                    lambda self, v: self.words.__setitem__(index, _word_of(kind, v)))


class Entry:
    """One kAttackStatus. Keyword arguments set fields by name (see FIELDS and SE_FIELDS); the rest are 0, the SE
    members their defaults. `ext_raw` = the entry's ATKX record as stored (the SE members, then whatever a longer
    record holds)"""
    __slots__ = ("name_raw", "words", "ext_raw")

    def __init__(self, name="", **fields):
        self.words = [0] * len(FIELDS)
        self.name_raw = b"\0" * 16
        self.ext_raw = EXT_DEFAULT
        self.name = name
        for key, value in fields.items():
            if key not in _INDEX and key not in _EXT_INDEX:
                raise AtkError(f"no field {key!r} (fields: {', '.join(n for n, _ in FIELDS + EXT_FIELDS)})")
            setattr(self, key, value)

    @property
    def name(self):
        return self.name_raw.split(b"\0", 1)[0].decode("latin-1")

    @name.setter
    def name(self, value):
        raw = value.encode("latin-1")
        if len(raw) > 15:
            raise AtkError(f"name {value!r} is longer than 15 characters")
        self.name_raw = raw.ljust(16, b"\0")

    def fields(self):
        """{field name: value} in file order"""
        return {n: getattr(self, n) for n, _ in FIELDS}

    def extras(self):
        """{SE member: value}: the ATKX record's fields"""
        return {n: getattr(self, n) for n, _, _ in EXT_FIELDS}

    def extras_default(self):
        """True when every SE member is at its default (no ATKX block needed for this entry)"""
        return all(getattr(self, n) == SE_DEFAULTS[n] for n, _, _ in EXT_FIELDS)

    def copy(self):
        e = Entry.__new__(Entry)
        e.name_raw, e.words, e.ext_raw = self.name_raw, list(self.words), self.ext_raw
        return e

    def __repr__(self):
        return f"Entry({self.name!r}, " + ", ".join(f"{k}={v!r}" for k, v in self.fields().items()) + ")"


_INDEX = {}
for _i, (_n, _k) in enumerate(FIELDS):
    setattr(Entry, _n, _field(_i, _k))
    _INDEX[_n] = _i

# the ATKX block: SE's five members per entry, kept in the DX9 file after the entries
EXT_MAGIC = b"ATKX"
EXT_VERSION = 1
EXT_HEADER = struct.Struct("<4sHHI")
EXT_RECORD_SIZE = 0x14
# (name, struct format, offset in the record)
EXT_FIELDS = (("slow_rate", "<f", 0), ("slow_timer", "<i", 4), ("cloth_dam", "<i", 8), ("blown_spd_y_rate", "<f", 12),
              ("em12_no_counter", "<B", 16))
EXT_DEFAULT = struct.pack("<fiifB3x", 1.0, 0, 0, 1.0, 0)
_EXT_INDEX = {n: (f, o) for n, f, o in EXT_FIELDS}


def _ext_field(fmt, offset):
    size = struct.calcsize(fmt)

    def get(self):
        raw = self.ext_raw
        if len(raw) < offset + size:   # a shorter record than ours: the rest is at its default
            raw = raw + EXT_DEFAULT[len(raw):]
        return struct.unpack_from(fmt, raw, offset)[0]

    def put(self, value):
        raw = bytearray(self.ext_raw)
        if len(raw) < EXT_RECORD_SIZE:
            raw += EXT_DEFAULT[len(raw):]
        if fmt == "<B":
            value = int(value) & 0xFF
        elif fmt == "<i":
            value = int(value)
        struct.pack_into(fmt, raw, offset, value)
        self.ext_raw = bytes(raw)
    return property(get, put)


for _n, _f, _o in EXT_FIELDS:
    setattr(Entry, _n, _ext_field(_f, _o))


class Atk:
    """`ext` = (version, record size) of the file's ATKX block, None when it has none"""
    def __init__(self, entries=None, unk=0, trailer=b"", ext=None):
        self.entries = entries if entries is not None else []
        self.unk, self.trailer, self.ext = unk, trailer, ext

    def needs_ext(self):
        """True when write() adds the ATKX block: the file had one, or an entry's SE members are off their defaults"""
        return self.ext is not None or not all(e.extras_default() for e in self.entries)

    def find(self, name):
        """Index of the first entry with that name, or -1"""
        return next((i for i, e in enumerate(self.entries) if e.name == name), -1)


def read(data):
    if len(data) < HEADER.size:
        raise AtkError("file too short for the header")
    magic, unk, count = HEADER.unpack_from(data, 0)
    if magic != MAGIC:
        raise AtkError(f"not an .atk file (magic {magic!r})")
    if unk != 0:
        raise AtkError(f"version {unk}: not a DX9 .atk (Special Edition files are version 8, with 0x6C-byte "
                       "entries: read_se converts them)")
    end = HEADER.size + count * ENTRY_SIZE
    if end > len(data):
        raise AtkError(f"{count} entries need {end} bytes, the file has {len(data)}")
    entries = []
    for i in range(count):
        values = ENTRY.unpack_from(data, HEADER.size + i * ENTRY_SIZE)
        e = Entry.__new__(Entry)
        e.name_raw, e.words, e.ext_raw = values[0], list(values[1:]), EXT_DEFAULT
        entries.append(e)
    ext, end = _read_ext(data, end, entries)
    return Atk(entries, unk, bytes(data[end:]), ext)


def _read_ext(data, at, entries):
    """((version, record size), end) of an ATKX block at `at` filling the entries' records, or (None, at) when there's
    none (or it doesn't match the entries: then it stays in the trailer, byte for byte)"""
    if data[at:at + 4] != EXT_MAGIC or len(data) < at + EXT_HEADER.size:
        return None, at
    _magic, version, count, size = EXT_HEADER.unpack_from(data, at)
    end = at + EXT_HEADER.size + count * size
    if count != len(entries) or size == 0 or end > len(data):
        return None, at
    for i, e in enumerate(entries):
        start = at + EXT_HEADER.size + i * size
        e.ext_raw = bytes(data[start:start + size])
    return (version, size), end


SE_VERSION = 8
SE_ENTRY = struct.Struct("<16s18IfIIfI")   # 0x6C: the DX9 entry, then SE's five members
SE_FIELDS = ("slow_rate", "slow_timer", "cloth_dam", "blown_spd_y_rate", "em12_no_counter")   # the members' order
SE_GAME_NAMES = {"slow_rate": "mSlowRate", "slow_timer": "mSlowTimer", "cloth_dam": "mClothDam",
                 "blown_spd_y_rate": "mBlownSpdYRate", "em12_no_counter": "mEm12NoCounter"}
SE_DEFAULTS = {"slow_rate": 1.0, "slow_timer": 0, "cloth_dam": 0, "blown_spd_y_rate": 1.0, "em12_no_counter": 0}


def read_se(data):
    """A Special Edition `.atk` (version 8, 0x6C-byte entries) as a DX9 one: (Atk, [per entry: {SE field: value}]).

    SE's entry is DX9's 0x58 bytes followed by five members (names from the SE PDB, after mElementType): mSlowRate
    f32, mSlowTimer s32, mClothDam s32, mBlownSpdYRate f32, mEm12NoCounter u8 (+ 3 padding bytes). They become each
    entry's ATKX record (the SE bytes as they are), so write() keeps them in the DX9 file's ATKX block; they're also
    returned as dicts for reporting. Checked 2026-12-04 on SE Dante against DX9 Dante (the
    same attacks): all 311 entries hold DX9's 18 words exactly. SE Dante's and SE Nero's extras are the defaults
    (SE_DEFAULTS); SE Vergil's vary (slow 0.5 / 25 frames, cloth damage 150 / 300 ...)."""
    if len(data) < HEADER.size:
        raise AtkError("file too short for the header")
    magic, version, count = HEADER.unpack_from(data, 0)
    if magic != MAGIC:
        raise AtkError(f"not an .atk file (magic {magic!r})")
    if version != SE_VERSION:
        raise AtkError(f"version {version}: not a Special Edition .atk (version {SE_VERSION})")
    end = HEADER.size + count * SE_ENTRY.size
    if end > len(data):
        raise AtkError(f"{count} SE entries need {end} bytes, the file has {len(data)}")
    entries, extras = [], []
    for i in range(count):
        values = SE_ENTRY.unpack_from(data, HEADER.size + i * SE_ENTRY.size)
        e = Entry.__new__(Entry)
        e.name_raw, e.words = values[0], list(values[1:19])
        start = HEADER.size + i * SE_ENTRY.size + ENTRY_SIZE
        e.ext_raw = bytes(data[start:start + EXT_RECORD_SIZE])   # SE's +0x58..+0x6B: the ATKX record as it is
        slow_rate, slow_timer, cloth, spd_y, em12 = values[19:]
        entries.append(e)
        extras.append({"slow_rate": slow_rate, "slow_timer": _value_of("i", slow_timer),
                       "cloth_dam": _value_of("i", cloth), "blown_spd_y_rate": spd_y, "em12_no_counter": em12 & 0xFF})
    return Atk(entries, 0, bytes(data[end:])), extras


def write(atk):
    if len(atk.entries) > 0xFFFF:
        raise AtkError(f"{len(atk.entries)} entries, 65535 at most")
    out = [HEADER.pack(MAGIC, atk.unk, len(atk.entries))]
    out += [ENTRY.pack(e.name_raw, *e.words) for e in atk.entries]
    if atk.needs_ext():
        version, size = atk.ext if atk.ext is not None else (EXT_VERSION, EXT_RECORD_SIZE)
        size = max(size, max((len(e.ext_raw) for e in atk.entries), default=EXT_RECORD_SIZE))
        out.append(EXT_HEADER.pack(EXT_MAGIC, version, len(atk.entries), size))
        for e in atk.entries:
            record = e.ext_raw if len(e.ext_raw) >= EXT_RECORD_SIZE else e.ext_raw + EXT_DEFAULT[len(e.ext_raw):]
            out.append(record.ljust(size, b"\0"))
    out.append(atk.trailer)
    return b"".join(out)
