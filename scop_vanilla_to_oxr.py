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
  CInventoryItem cdata   : vanilla has extra u8 at byte[2]; OXR adds enable_state u8 at byte[0]
                           Vanilla:  u16(place) + u8(EXTRA) + f32(cond) + u8(phys)          [8B]
                           OXR:      u8(enable_state) + u16(place) + f32(cond) + u8(phys)   [8B]
                           Fix 1: replace byte[2] EXTRA with enable_state=2 (stNotDefitnite) at [0]
                           Fix 2: SInvItemPlace.base_slot_id (bits 10-15 of the u16) is always 0
                                  in vanilla. Computed from section name via _SECTION_BASE_SLOT table
                                  so OXR can equip items to the right slot without an engine patch.
  CEatableItem cdata     : OXR's CEatableItem::load() reads an extra u8 (remaining_uses)
                           that vanilla never saved. Affects medkits, bandages, anti-rads, food.
                           Vanilla: 8B (no remaining_uses); OXR expects 9B
                           Fix: append remaining_uses=0x01 for all eatable item sections
  Everything else        : COMPATIBLE (copied verbatim)

Vanilla CGameTask::save_task() (confirmed by byte analysis):
  m_ID(str) → priority(u32) → type(u32) → recv(u64) → fin(u64)
  → ttc(u64) → tfin(u64) → [6 unknown bytes, discarded] → title(str) → desc(str)
  → [2 unknown bytes, discarded] → 4×vec<str> → icon_rect(16B zeros) → icon_tex(str)
  → def_location_enabled(u8) → map_hint(str) → map_loc(str)
  → map_obj_id(u16) → state(u32)
  SGameTaskKey::save() writes no extra data (key == m_ID in map)
  g_active_task_id: 1 string after outer map
  NOTE: vanilla eTaskState is InProgress=0, Fail=1, Completed=2,
  vs OXR which is Fail=0, InProgress=1, Completed=2. Only Completed(2)
  maps identically. write_oxr_task() remaps 0↔1 so active vanilla tasks
  arrive as InProgress (not Fail) in OXR.

OXR CGameTask::save():
  m_ID(str) → priority(u32) → SGameTaskObjective::save():
    state(u32) → type(u32) → recv(u64) → fin(u64) → ttc(u64) → tfin(u64)
    → idx(u16=0) → title(str) → desc(str)
    → article_id(str='') → article_key(str='')
    → 4×vec<str> → icon_rect(16B zeros) → icon_tex(str)
    → def_location_enabled(u8) → map_hint(str) → map_loc(str) → map_obj_id(u16)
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
            task = {'m_id': r.r_str(), 'priority': r.r_u32(), 'typ': r.r_u32()}  # vanilla: priority first
            task['recv']  = r.r_u64()
            task['fin']   = r.r_u64()
            task['ttc']   = r.r_u64()
            task['tfin']  = r.r_u64()
            r.r_bytes(6)                              # vanilla-only: discard
            task['title'] = r.r_str()
            task['desc']  = r.r_str()
            r.r_bytes(2)                              # vanilla-only: discard
            task['vecs']       = [r.r_vec_str() for _ in range(4)]
            r.r_bytes(16)                             # icon_rect (16B zeros)
            task['icon_tex']   = r.r_str()
            task['def_loc']    = r.r_u8()             # def_location_enabled
            task['map_hint']   = r.r_str()
            task['map_loc']    = r.r_str()
            task['map_obj_id'] = r.r_u16()
            task['state']      = r.r_u32()   # vanilla: state last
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
    # Remap eTaskState: vanilla InProgress=0,Fail=1,Completed=2 → OXR Fail=0,InProgress=1,Completed=2
    vanilla_to_oxr_state = {0: 1, 1: 0, 2: 2}
    oxr_state = vanilla_to_oxr_state.get(t['state'], t['state'])
    b  = w_str(t['m_id'])
    b += w_u32(t['priority'])
    b += w_u32(oxr_state)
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
    b += b'\x00' * 16          # m_icon_rect Frect (zeros = empty)
    b += w_str(t['icon_tex'])
    b += w_u8(t['def_loc'])    # m_def_location_enabled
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


# ── Objects chunk fix ─────────────────────────────────────────────────────────

_M_SPAWN_VERSION = 0x0001  # s_flags bit: version field present in spawn packet

# SInvItemPlace bitfield (OXR, inventory_space.h):
#   bits  0-3  : type         (0=undefined, 1=slot, 2=belt, 3=ruck)
#   bits  4-9  : slot_id      (current slot)
#   bits 10-15 : base_slot_id (item's natural home slot, from its config)
#
# Vanilla saves always wrote base_slot_id=0.  OXR uses base_slot_id to know
# which slot to offer when the player equips the item.  Without the engine
# patch, it misplaces weapons.  Here we compute the correct value from the
# item's section name so the engine patch becomes unnecessary.
#
# Slot values (CoP configs, "slot" property):
#   -1 / absent → 0  (not equippable: ammo, food, artefacts, …)
#    1           → pistols / handguns   (secondary weapon)
#    2           → rifles / shotguns    (primary weapon)
#    3           → knife
#    4           → binoculars
#    6           → detectors
#    7           → outfits / armour
#    8           → helmets
#
# Unknown sections fall back to 0 (safe: same as vanilla behaviour).

_SECTION_BASE_SLOT: dict[str, int] = {
    # ── Pistols – slot 1 ──────────────────────────────────────────────────
    'wpn_pm': 1, 'wpn_pb': 1, 'wpn_fort': 1, 'wpn_hpsa': 1,
    'wpn_colt1911': 1, 'wpn_beretta': 1, 'wpn_sig220': 1, 'wpn_walther': 1,
    'wpn_usp': 1,
    # Nimble / unique variants
    'wpn_pm_actor': 1,
    'wpn_sig220_nimble': 1, 'wpn_usp_nimble': 1,
    'wpn_desert_eagle_nimble': 1,

    # ── Rifles / SMGs / Shotguns – slot 2 ────────────────────────────────
    'wpn_ak74': 2, 'wpn_ak74u': 2, 'wpn_l85': 2, 'wpn_mp5': 2,
    'wpn_groza': 2, 'wpn_fn2000': 2, 'wpn_g36': 2, 'wpn_sig550': 2,
    'wpn_svd': 2, 'wpn_svu': 2, 'wpn_vintorez': 2,
    'wpn_bm16': 2, 'wpn_toz34': 2,
    'wpn_wincheaster1300': 2, 'wpn_spas12': 2,
    'wpn_pkm': 2,
    'wpn_gauss': 2, 'pri_a17_gauss_rifle': 2,
    'wpn_protecta': 2,
    # Nimble / unique / quest variants
    'wpn_ak74u_snag': 2,
    'wpn_groza_nimble': 2, 'wpn_groza_specops': 2,
    'wpn_mp5_nimble': 2,
    'wpn_sig550_luckygun': 2,
    'wpn_pkm_zulus': 2,
    'wpn_desert_eagle': 2,          # DE is sometimes classed as rifle slot
    'wpn_svd_nimble': 2, 'wpn_svu_nimble': 2,
    'wpn_vintorez_nimble': 2,
    'wpn_spas12_nimble': 2,
    'wpn_wincheaster1300_trapper': 2,
    'wpn_g36_nimble': 2, 'wpn_fn2000_nimble': 2,
    'wpn_protecta_nimble': 2,
    'wpn_gauss_aes': 2,
    'wpn_fort_snag': 2,             # Snag's Fort (kept as rifle slot in configs)

    # ── Knife – slot 3 ───────────────────────────────────────────────────
    'wpn_knife': 3,

    # ── Binoculars – slot 4 ──────────────────────────────────────────────
    'wpn_binoc': 4,

    # ── Detectors – slot 6 ───────────────────────────────────────────────
    'detector_simple': 6, 'detector_advanced': 6,
    'detector_elite': 6, 'detector_scientific': 6,

    # ── Outfits / armour – slot 7 ────────────────────────────────────────
    'outfit_stalker_m1': 7, 'outfit_stalker_m2': 7,
    'outfit_bandit_m1': 7, 'outfit_bandit_m2': 7,
    'outfit_military_m1': 7, 'outfit_military_m2': 7,
    'outfit_freedom_m1': 7, 'outfit_freedom_m2': 7,
    'outfit_duty_m1': 7, 'outfit_duty_m2': 7,
    'outfit_exo': 7, 'outfit_seva': 7,
    'outfit_scientist': 7, 'scientific_outfit': 7,
    'outfit_tracker': 7, 'outfit_novice': 7,
    'outfit_soldier': 7, 'outfit_merc': 7,

    # ── Helmets – slot 8 ─────────────────────────────────────────────────
    'helm_respirator': 8, 'helm_hardhat': 8,
    'helm_combat': 8, 'helm_tactic': 8,
    'helm_protective': 8, 'helm_hardhat_snag': 8,
}

# Items whose OXR class inherits from CEatableItemObject (CMedkit, CAntirad, CFoodItem, CBottleItem).
# OXR's CEatableItem::load() reads an extra u8 (m_iRemainingUses) that vanilla did NOT save.
# Fix: append remaining_uses=1 (fully charged) to their converted cdata.
_EATABLE_SECTIONS = frozenset({
    'medkit', 'medkit_army', 'medkit_scientic',          # CMedkit
    'bandage',                                            # bandage
    'antirad', 'antirad_weak',                            # CAntirad
    'vodka', 'vodka_quality', 'kolbasa', 'bread',         # CFoodItem / CBottleItem
    'conserva', 'energy_drink', 'mutant_wine', 'mutant_meat', 'dry_food',
    'drug_antidot', 'drug_booster', 'drug_coagulant',     # drugs/stimulants
    'drug_radioprotector', 'drug_psi_booster', 'drug_itacid',
})


def _fix_spawn_cdata(spawn_data: bytes) -> bytes:
    """
    Convert vanilla inventory item client_data to OXR format.

    Vanilla CInventoryItem::save() writes: u16(place) + u8(EXTRA) + f32(cond) + u8(phys) + ...
    OXR     CInventoryItemObject::load():  u8(enable_state) + u16(place) + f32(cond) + u8(phys) + ...
      (OXR calls CPhysicItem::load=CPhysicsShellHolder::load first, reads u8 enable_state)

    For CEatableItemObject (medkits, food, antirad), OXR also reads u8(remaining_uses) after phys.
    Vanilla did not save remaining_uses → append 0x01 (full charge) for eatable items.

    Transformation:
      All items:    bytes([2]) + place_bytes + cdata[3:]  (replace EXTRA with enable_state)
      Eatable only: + bytes([1])                          (append remaining_uses=1)

    Only modifies objects where:
    - s_name != "actor"  (actor has a completely different client_data layout)
    - ID_Parent != 0xFFFF  (item is attached to something, i.e. in inventory)
    - client_data_size >= 8  (has at least the full 8-byte vanilla item format)
    """
    p = 0

    # msg_type u16
    p += 2

    # s_name stringZ
    end = spawn_data.index(b'\x00', p)
    s_name = spawn_data[p:end].decode('latin-1')
    p = end + 1

    if s_name == 'actor':
        return spawn_data

    # name_replace stringZ
    end = spawn_data.index(b'\x00', p)
    p = end + 1

    # gameid u8, s_RP u8, pos vec3 (12 B), ang vec3 (12 B)
    p += 2 + 12 + 12

    # RespawnTime u16, ID u16
    p += 4

    # ID_Parent u16
    id_parent = struct.unpack_from('<H', spawn_data, p)[0]; p += 2

    # Only fix items that are attached (in-inventory or in-container)
    if id_parent == 0xFFFF:
        return spawn_data

    # ID_Phantom u16, s_flags u16
    p += 2
    s_flags = struct.unpack_from('<H', spawn_data, p)[0]; p += 2

    if not (s_flags & _M_SPAWN_VERSION):
        return spawn_data

    m_wVersion = struct.unpack_from('<H', spawn_data, p)[0]; p += 2

    if m_wVersion == 0:
        return spawn_data

    # game_type if version > 120
    if m_wVersion > 120:
        p += 2

    # script_version if version > 69
    if m_wVersion > 69:
        p += 2

    # client_data present only if version > 70
    if m_wVersion <= 70:
        return spawn_data

    p_cdata_sz = p
    if m_wVersion > 93:
        cdata_sz = struct.unpack_from('<H', spawn_data, p)[0]
        cdata_sz_len = 2
    else:
        cdata_sz = spawn_data[p]
        cdata_sz_len = 1
    p += cdata_sz_len
    p_cdata = p

    if cdata_sz < 8:
        return spawn_data

    # Replace vanilla byte[2] (EXTRA u8) with enable_state=stNotDefitnite(2) at byte[0]
    cdata = spawn_data[p_cdata:p_cdata + cdata_sz]

    # Vanilla place u16 is at cdata[0:2].
    # SInvItemPlace bitfield: bits 0-3 = type, bits 4-9 = slot_id, bits 10-15 = base_slot_id.
    # Vanilla always wrote base_slot_id=0.  We reconstruct it from the section's known slot.
    #
    # Vanilla CoP stored both artefacts AND equipment (helmets, outfits) with type=eItemPlaceBelt (2).
    # OXR separates these: artefacts go to belt, equipment goes to named slots.
    # Solution: clear the place (set to eItemPlaceUndefined=0) for belt items so OXR
    # auto-places each item based on its config (artefacts→belt, helmets→slot, etc.)
    place_val  = struct.unpack_from('<H', cdata, 0)[0]
    place_type = place_val & 0xF           # bits 0-3
    slot_id    = (place_val >> 4) & 0x3F   # bits 4-9

    if place_type == 2:  # eItemPlaceBelt → clear, let OXR auto-place
        place_bytes = b'\x00\x00'
    else:
        # Compute base_slot_id: lookup table first, then fall back to current slot_id
        # (for slot items slot_id == natural slot; for ruck items slot_id is 0 so table wins).
        base_slot = _SECTION_BASE_SLOT.get(s_name, slot_id if place_type == 1 else 0)
        new_place = (place_type & 0xF) | ((slot_id & 0x3F) << 4) | ((base_slot & 0x3F) << 10)
        place_bytes = struct.pack('<H', new_place)

    new_cdata = bytes([2]) + place_bytes + cdata[3:]  # prepend enable_state, remove EXTRA

    # Eatable items: OXR reads an extra u8 (remaining_uses) that vanilla never saved.
    # Append 1 (fully charged) so OXR doesn't read garbage from the next object's bytes.
    is_eatable = s_name in _EATABLE_SECTIONS or s_name.startswith('drug_')
    if is_eatable and cdata_sz == 8:
        new_cdata += b'\x01'

    new_cdata_sz = len(new_cdata)

    result = bytearray()
    result += spawn_data[:p_cdata_sz]
    if m_wVersion > 93:
        result += struct.pack('<H', new_cdata_sz)
    else:
        result += struct.pack('<B', new_cdata_sz)
    result += new_cdata
    result += spawn_data[p_cdata + cdata_sz:]
    return bytes(result)


def fix_objects_chunk(chunk_data: bytes) -> bytes:
    """
    Process objects chunk (0x0002): convert vanilla CInventoryItem client_data to OXR format.
    For each in-inventory object (ID_Parent != 0xFFFF, not actor), replace vanilla's
    EXTRA u8 at byte[2] with OXR's enable_state at byte[0].
    """
    p = 0
    out = bytearray()

    count = struct.unpack_from('<I', chunk_data, p)[0]; p += 4
    out += struct.pack('<I', count)

    fixed = 0
    for _ in range(count):
        spawn_sz = struct.unpack_from('<H', chunk_data, p)[0]; p += 2
        spawn_data = chunk_data[p:p + spawn_sz]; p += spawn_sz
        upd_sz = struct.unpack_from('<H', chunk_data, p)[0]; p += 2
        upd_data = chunk_data[p:p + upd_sz]; p += upd_sz

        new_spawn = _fix_spawn_cdata(spawn_data)
        if new_spawn != spawn_data:
            fixed += 1

        out += struct.pack('<H', len(new_spawn))
        out += new_spawn
        out += struct.pack('<H', upd_sz)
        out += upd_data

    print(f"  {count} objects, {fixed} inventory items fixed (enable_state prepended)")
    return bytes(out)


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

        elif cid == 0x0002:
            # OBJECT_CHUNK_DATA: fix CInventoryItem client_data format
            print(f"Chunk 0x0002 (Objects): {csz} bytes → fixing inventory item cdata...")
            new_body = fix_objects_chunk(chunk_data)
            print(f"  Objects: {csz} bytes → {len(new_body)} bytes ({len(new_body)-csz:+d})")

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
