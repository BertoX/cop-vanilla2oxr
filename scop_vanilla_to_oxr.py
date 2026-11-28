#!/usr/bin/env python3 -I
"""
STALKER: Call of Pripyat — save converter: vanilla v6 → OpenXRay v7

Usage:
    python3 scop_vanilla_to_oxr.py <input.scop> <output.scop>

Confirmed format differences (from OXR source, commit 0c38a21b9 vs current):

  ALIFE_VERSION          : 6 → 7  (header + chunk 0x0000)
  CInfoPortionRegistry   : string → string + u64 receive_time
  CKnownContactsRegistry : absent in v6 → u32(0) empty in v7
  CEncyclopediaRegistry  : absent in v6 → u32(0) empty in v7
  CGameTaskRegistry      : format changed (see below)
  Everything else        : COMPATIBLE (copied verbatim)

Vanilla CGameTask::save_task():
  m_ID(str) → state(u32) → type(u32) → recv(u64) → fin(u64)
  → ttc(u64) → tfin(u64) → title(str) → desc(str)
  → 4×vec<str> → icon_tex(str)
  → map_hint(str) → map_loc(str) → map_obj_id(u16) → priority(u32)
  SGameTaskKey::save() prepends: task_id(str) [same as m_ID]
  g_active_task_id: 1 string after outer map

OXR CGameTask::save():
  m_ID(str) → priority(u32) → SGameTaskObjective::save():
    state(u32) → type(u32) → recv(u64) → fin(u64) → ttc(u64) → tfin(u64)
    → idx(u16=0) → title(str) → desc(str)
    → article_id(str='') → article_key(str='')
    → 4×vec<str> → icon_rect(16B zeros) → icon_tex(str)
    → def_location_enabled(bool=0) → map_hint(str) → map_loc(str) → map_obj_id(u16)
  → sub_count(u32=0)
  SGameTaskKey::save() just calls save_data(game_task)  [no extra task_id]
  g_active_task_id[eTaskTypeCount=3]: 3 strings after outer map
"""

import ctypes, struct, sys
from pathlib import Path


# ── LZO helpers ──────────────────────────────────────────────────────────────

def _load_lzo():
    lib = ctypes.cdll.LoadLibrary("liblzo2.so.2")
    lib.lzo1x_decompress.restype = ctypes.c_int
    lib.lzo1x_decompress.argtypes = [
        ctypes.c_char_p, ctypes.c_ulong,
        ctypes.c_char_p, ctypes.POINTER(ctypes.c_ulong),
        ctypes.c_void_p]
    lib.lzo1x_1_compress.restype = ctypes.c_int
    lib.lzo1x_1_compress.argtypes = [
        ctypes.c_char_p, ctypes.c_ulong,
        ctypes.c_char_p, ctypes.POINTER(ctypes.c_ulong),
        ctypes.c_char_p]
    return lib

LZO = _load_lzo()


def decompress_scop(path):
    raw = Path(path).read_bytes()
    magic, ver, unc_size = struct.unpack_from('<III', raw, 0)
    assert magic == 0xFFFFFFFF, f"Not a .scop file (bad magic {magic:#010x})"
    buf = ctypes.create_string_buffer(unc_size)
    ol  = ctypes.c_ulong(unc_size)
    rc  = LZO.lzo1x_decompress(raw[12:], len(raw) - 12, buf, ctypes.byref(ol), None)
    assert rc == 0, f"LZO decompress failed (rc={rc})"
    return ver, bytearray(buf.raw[:ol.value])


def compress_lzo(data: bytes) -> bytes:
    out_max = len(data) + (len(data) >> 4) + 67
    buf = ctypes.create_string_buffer(out_max)
    ol  = ctypes.c_ulong(out_max)
    wrk = ctypes.create_string_buffer(131072)  # LZO1X work memory
    rc  = LZO.lzo1x_1_compress(data, len(data), buf, ctypes.byref(ol), wrk)
    assert rc == 0, f"LZO compress failed (rc={rc})"
    return buf.raw[:ol.value]


# ── Binary reader ─────────────────────────────────────────────────────────────

class Reader:
    def __init__(self, data: bytes):
        self._d = data
        self._p = 0

    @property
    def pos(self): return self._p

    def remaining(self): return len(self._d) - self._p

    def r_u8(self):
        v = self._d[self._p]; self._p += 1; return v

    def r_u16(self):
        v, = struct.unpack_from('<H', self._d, self._p); self._p += 2; return v

    def r_u32(self):
        v, = struct.unpack_from('<I', self._d, self._p); self._p += 4; return v

    def r_u64(self):
        v, = struct.unpack_from('<Q', self._d, self._p); self._p += 8; return v

    def r_str(self):
        end = self._d.index(b'\x00', self._p)
        s = self._d[self._p:end].decode('latin-1')
        self._p = end + 1
        return s

    def r_bytes(self, n: int) -> bytes:
        v = self._d[self._p:self._p + n]; self._p += n; return bytes(v)

    def r_vec_str(self):
        count = self.r_u32()
        return [self.r_str() for _ in range(count)]


# ── Binary writer ─────────────────────────────────────────────────────────────

def w_u8(v):  return struct.pack('<B', v)
def w_u16(v): return struct.pack('<H', v)
def w_u32(v): return struct.pack('<I', v)
def w_u64(v): return struct.pack('<Q', v)
def w_str(s): return s.encode('latin-1') + b'\x00'

def w_vec_str(lst):
    return w_u32(len(lst)) + b''.join(w_str(s) for s in lst)


# ── Parse vanilla registry sections ──────────────────────────────────────────

def parse_vanilla_registry(r: Reader):
    """
    Parse the vanilla v6 registry section sequentially.
    Returns a dict with parsed data for sections that need conversion,
    and raw bytes for sections that are COMPATIBLE.
    """
    sections = {}

    # 1. InfoPortion: map<u16, vec<string>> (vanilla: string only, no timestamp)
    ip_start = r.pos
    ip_items = []
    oc = r.r_u32()
    for _ in range(oc):
        key = r.r_u16()
        ic  = r.r_u32()
        strs = [r.r_str() for _ in range(ic)]
        ip_items.append((key, strs))
    sections['infoportion'] = ip_items
    print(f"  InfoPortion: {oc} actors, {sum(len(s) for _,s in ip_items)} items")

    # 2. Relation: map<u16, RELATION_DATA> — COMPATIBLE, copy raw bytes
    rel_start = r.pos
    oc = r.r_u32()
    for _ in range(oc):
        r.r_u16()                        # actor key
        pc = r.r_u32()                   # personal count
        r.r_bytes(pc * 6)                # u16 target + s32 goodwill
        cc = r.r_u32()                   # community count
        r.r_bytes(cc * 8)                # int community_idx + s32 goodwill
    sections['relation_raw'] = r._d[rel_start:r.pos]
    print(f"  Relation: {oc} actors, {len(sections['relation_raw'])} bytes (raw)")

    # Vanilla has NO KnownContacts or Encyclopedia — will insert u32(0) for each

    # 3. GameNews: map<u16, vec<GAME_NEWS_DATA>> — COMPATIBLE, copy raw bytes
    gn_start = r.pos
    oc = r.r_u32()
    for _ in range(oc):
        r.r_u16()       # actor key
        ic = r.r_u32()  # news count
        for _ in range(ic):
            r.r_bytes(4)   # m_type (enum int)
            r.r_str()      # news_caption
            r.r_str()      # news_text
            r.r_u64()      # receive_time
            r.r_str()      # texture_name
            # optional TEXTURE_RECT_MARKER "$TEXTURE_RECT$\0" (15 bytes) + Frect (16 bytes)
            if r._d[r.pos:r.pos + 15] == b'$TEXTURE_RECT$\x00':
                r.r_bytes(15 + 16)
    sections['gamenews_raw'] = r._d[gn_start:r.pos]
    print(f"  GameNews: {oc} actors, {len(sections['gamenews_raw'])} bytes (raw)")

    # 4. SpecificCharacter: map<shared_str, int> — COMPATIBLE, copy raw bytes
    sc_start = r.pos
    oc = r.r_u32()
    for _ in range(oc):
        r.r_str()      # shared_str key
        r.r_bytes(4)   # int value
    sections['specificchar_raw'] = r._d[sc_start:r.pos]
    print(f"  SpecificChar: {oc} entries, {len(sections['specificchar_raw'])} bytes (raw)")

    # 5. MapLocation: custom save() — COMPATIBLE, copy raw bytes
    ml_start = r.pos
    oc = r.r_u32()
    for _ in range(oc):
        r.r_bytes(2)         # u16 outer key
        inner = r.r_u32()    # serializable location count
        for _ in range(inner):
            r.r_bytes(2)     # object_id (u16)
            r.r_str()        # spot_type (stringZ)
            r.r_u8()         # padding byte (always 0)
            # CMapLocation: hint(str) + flags(u32) + owner_task_id(str)
            r.r_str()
            r.r_bytes(4)
            r.r_str()
    sections['maplocation_raw'] = r._d[ml_start:r.pos]
    print(f"  MapLocation: {oc} actors, {len(sections['maplocation_raw'])} bytes (raw)")

    # 6. GameTask: vanilla format — needs full conversion
    gt_items, active_task_id = parse_vanilla_gametask(r)
    sections['gametask_items'] = gt_items
    sections['active_task_id'] = active_task_id
    total_tasks = sum(len(t) for _, t in gt_items)
    print(f"  GameTask: {len(gt_items)} npc entries, {total_tasks} tasks, "
          f"active={active_task_id!r}")

    # 7. ActorStatistic: map<u16, vStatSectionData> — COMPATIBLE, copy remaining bytes
    n = r.remaining()
    sections['actorstat_raw'] = r.r_bytes(n)
    print(f"  ActorStatistic: {n} bytes (raw)")
    return sections


def parse_vanilla_gametask(r: Reader):
    """Parse vanilla CGameTaskRegistry: outer map + 1 g_active_task_id string."""
    oc = r.r_u32()
    outer_map = []
    for _ in range(oc):
        npc_id = r.r_u16()
        ic     = r.r_u32()
        tasks  = []
        for _ in range(ic):
            task = {
                'm_id':       r.r_str(),
                'state':      r.r_u32(),
                'typ':        r.r_u32(),
                'recv':       r.r_u64(),
                'fin':        r.r_u64(),
                'ttc':        r.r_u64(),
                'tfin':       r.r_u64(),
                'title':      r.r_str(),
                'desc':       r.r_str(),
                'vecs':       [r.r_vec_str() for _ in range(4)],
                'icon_tex':   r.r_str(),
                'map_hint':   r.r_str(),
                'map_loc':    r.r_str(),
                'map_obj_id': r.r_u16(),
                'priority':   r.r_u32(),
            }
            tasks.append(task)
        outer_map.append((npc_id, tasks))
    # vanilla: 1 global active task id string
    active_task_id = r.r_str() if r.remaining() > 0 else ''
    return outer_map, active_task_id


# ── Build OXR registry sections ───────────────────────────────────────────────

def build_oxr_registry(sections: dict) -> bytes:
    out = b''

    # 1. InfoPortion: add u64 receive_time=0 after each info_id string
    items = sections['infoportion']
    out += w_u32(len(items))
    for key, strs in items:
        out += w_u16(key)
        out += w_u32(len(strs))
        for s in strs:
            out += w_str(s)
            out += w_u64(0)      # receive_time = 0

    # 2. Relation: compatible, copy verbatim
    out += sections['relation_raw']

    # 3. KnownContacts: absent in vanilla → empty map in OXR
    out += w_u32(0)

    # 4. Encyclopedia: absent in vanilla → empty map in OXR
    out += w_u32(0)

    # 5. GameNews: compatible, copy verbatim
    out += sections['gamenews_raw']

    # 6. SpecificCharacter: compatible, copy verbatim
    out += sections['specificchar_raw']

    # 7. MapLocation: compatible, copy verbatim
    out += sections['maplocation_raw']

    # 8. GameTask: convert vanilla → OXR format
    out += build_oxr_gametask(sections['gametask_items'], sections['active_task_id'])

    # 9. ActorStatistic: compatible, copy verbatim (u32=0 in vanilla = empty map)
    out += sections['actorstat_raw']

    return out


def write_oxr_task(t: dict) -> bytes:
    """
    Write one CGameTask in OXR format.
    SGameTaskKey::save → save_data(game_task) → CGameTask::save:
      m_ID(str) + priority(u32) + SGameTaskObjective::save + sub_count(u32=0)
    SGameTaskObjective::save:
      state + type + 4×u64 + idx(u16) + title + desc
      + article_id('') + article_key('') + 4×vec<str>
      + icon_rect(16B) + icon_tex + def_loc_enabled(bool) + hint + loc + obj_id(u16)
    """
    b  = w_str(t['m_id'])
    b += w_u32(t['priority'])
    b += w_u32(t['state'])
    b += w_u32(t['typ'])
    b += w_u64(t['recv'])
    b += w_u64(t['fin'])
    b += w_u64(t['ttc'])
    b += w_u64(t['tfin'])
    b += w_u16(0)              # m_idx = 0  (new in OXR)
    b += w_str(t['title'])
    b += w_str(t['desc'])
    b += w_str('')             # m_article_id  (new in OXR)
    b += w_str('')             # m_article_key (new in OXR)
    for v in t['vecs']:
        b += w_vec_str(v)
    b += b'\x00' * 16          # m_icon_rect Frect (new in OXR, zeros = empty)
    b += w_str(t['icon_tex'])
    b += w_u8(0)               # m_def_location_enabled = False (new in OXR)
    b += w_str(t['map_hint'])
    b += w_str(t['map_loc'])
    b += w_u16(t['map_obj_id'])
    b += w_u32(0)              # sub_count = 0 (new in OXR, no sub-objectives)
    return b


def build_oxr_gametask(outer_map: list, active_task_id: str) -> bytes:
    """
    Build OXR CGameTaskRegistry:
      outer map + g_active_task_id[eTaskTypeCount=3] strings.
    g_active_task_id[0] = storyline  (preserved from vanilla)
    g_active_task_id[1] = additional (empty)
    g_active_task_id[2] = insignificant (empty)
    """
    b  = w_u32(len(outer_map))
    for npc_id, tasks in outer_map:
        b += w_u16(npc_id)
        b += w_u32(len(tasks))
        for t in tasks:
            b += write_oxr_task(t)
    b += w_str(active_task_id)   # g_active_task_id[0] = storyline
    b += b'\x00'                  # g_active_task_id[1] = '' (additional)
    b += b'\x00'                  # g_active_task_id[2] = '' (insignificant)
    return b


# ── Top-level chunk conversion ────────────────────────────────────────────────

def convert_save(in_path: str, out_path: str):
    print(f"Input:  {in_path}")
    print(f"Output: {out_path}\n")

    # --- Decompress vanilla save ---
    ver, data = decompress_scop(in_path)
    print(f"Decompressed: {len(data)} bytes, ALIFE_VERSION={ver}")
    if ver != 6:
        print(f"WARNING: Expected vanilla v6, got v{ver}. Proceeding anyway.")

    # --- Parse and convert top-level chunks ---
    new_chunks = bytearray()
    p = 0
    while p + 8 <= len(data):
        cid, csz = struct.unpack_from('<II', data, p)
        chunk_data = bytes(data[p + 8: p + 8 + csz])

        if cid == 0x0000:
            # ALIFE_CHUNK_DATA: contains u32 ALIFE_VERSION → set to 7
            new_body = struct.pack('<I', 7)
            print(f"Chunk 0x0000 (ALIFE_VERSION): {struct.unpack_from('<I', chunk_data)[0] if chunk_data else 'empty'} → 7")

        elif cid == 0x0009:
            # REGISTRY_CHUNK_DATA: full conversion
            print(f"Chunk 0x0009 (Registry): {csz} bytes → converting...")
            r = Reader(chunk_data)
            sections = parse_vanilla_registry(r)
            if r.remaining() != 0:
                print(f"  WARNING: {r.remaining()} bytes left in vanilla registry after parsing!")
            new_body = build_oxr_registry(sections)
            print(f"  Registry: {csz} bytes → {len(new_body)} bytes "
                  f"(+{len(new_body)-csz})")

        else:
            # All other chunks: copy verbatim
            new_body = chunk_data
            print(f"Chunk 0x{cid:04x}: {csz} bytes (copied)")

        new_chunks += struct.pack('<II', cid, len(new_body))
        new_chunks += new_body
        p += 8 + csz

    # --- Compress and write ---
    compressed = compress_lzo(bytes(new_chunks))
    header = struct.pack('<III', 0xFFFFFFFF, 7, len(new_chunks))
    final = header + compressed

    Path(out_path).write_bytes(final)
    print(f"\nDone. Output: {len(final)} bytes → {out_path}")

    # --- Quick sanity check ---
    ver2, data2 = decompress_scop(out_path)
    assert ver2 == 7, f"Output version mismatch: {ver2}"
    assert len(data2) == len(new_chunks), "Output size mismatch"
    print(f"Verified: ALIFE_VERSION={ver2}, decompressed={len(data2)} bytes ✓")


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == '__main__':
    if len(sys.argv) != 3:
        print(__doc__)
        print(f"\nUsage: {sys.argv[0]} <input_vanilla.scop> <output_oxr.scop>")
        sys.exit(1)
    convert_save(sys.argv[1], sys.argv[2])
