# CoP vanilla → OpenXRay save converter

**Bring your STALKER: Call of Pripyat saves back to life in OpenXRay — all your quests intact.**

The [OpenXRay](https://github.com/OpenXRay/xray-16) engine uses a different save format from the vanilla game (v6 → v7). This converter lets you resume a vanilla save in the open-source engine.

---

## Features

- Full conversion of the `.scop` vanilla format (Steam/GOG) to OpenXRay
- Preserves **everything**: inventory, relations, contacts, map locations, **main and side quests**
- Zero third-party Python dependencies — only system `liblzo2`
- Fast: a 700 KB save converts in under a second
- Verified on a real playthrough with 21 active quests (story + side quests)

---

---

## Requirements

### Python converter

- Python 3.6+
- `liblzo2`

```bash
# Arch Linux / Manjaro
sudo pacman -S lzo

# Debian / Ubuntu
sudo apt install liblzo2-2

# Fedora / RHEL
sudo dnf install lzo
```

### OpenXRay engine patch (required)

The converter alone is not enough: **OpenXRay must be patched** before compiling.
A ready-to-use `.patch` file is provided in [`engine-patch/`](engine-patch/).

```bash
cd /path/to/xray-16
patch -p1 < /path/to/cop-vanilla2oxr/engine-patch/preserve-base_slot_id.patch
# or:
git apply /path/to/cop-vanilla2oxr/engine-patch/preserve-base_slot_id.patch
```

Then recompile OpenXRay normally. The patch is compatible with **Linux · Windows · macOS**, architectures **x64 and ARM64**.

> **Why?** The `base_slot_id` field of the `SInvItemPlace` bitfield is always zero in vanilla saves. Without this patch, OpenXRay cannot find the natural slot for each item and places weapons in the wrong slot. The patch has no effect on native OXR saves.
> See [`engine-patch/README.md`](engine-patch/README.md) for technical details.

> **Note:** there is an [alpha branch](https://github.com/BertoX/cop-vanilla2oxr/tree/no-engine-patch) that does not require patching or recompiling OpenXRay — it computes slot data directly from the game's `configs.db`. **Needs testing.**

---

## Installation

```bash
git clone https://github.com/BertoX/cop-vanilla2oxr.git
```

---

## Usage

```bash
cd cop-vanilla2oxr
python3 scop_vanilla_to_oxr.py <vanilla_save.scop> <output_oxr.scop>
```

Then copy the output file to the `savedgames/` folder of your OpenXRay installation and load it from the main menu.

---

## Where to find your vanilla saves

With Steam + Proton (Linux):

```
~/.local/share/Steam/steamapps/compatdata/<appid>/pfx/drive_c/users/steamuser/
    My Documents/STALKER-CoP/savedgames/
```

---

## What the converter does

The `.scop` format is an LZO1X-compressed binary containing nested X-Ray chunks. OpenXRay (v7) introduced several format changes compared to the vanilla engine (v6):

| Section | Vanilla v6 | OpenXRay v7 | Action |
|---|---|---|---|
| `ALIFE_CHUNK_DATA` (0x0000) | version=6, size=0 (engine bug) | version=7, size=4 | Fixed |
| `CInfoPortionRegistry` | `string` per item | `string + u64 receive_time` | +8 bytes per item |
| `CKnownContactsRegistry` | **absent** | empty map (`u32 = 0`) | Inserted |
| `CEncyclopediaRegistry` | **absent** | empty map (`u32 = 0`) | Inserted |
| `CGameTaskRegistry` | see below | see below | Rewritten |
| `CInventoryItem` cdata | `u16(place) + u8(EXTRA) + f32(cond) + u8(phys)` | `u8(enable_state) + u16(place) + f32(cond) + u8(phys)` | EXTRA→enable_state |
| `CEatableItem` cdata | no `remaining_uses` | `+ u8(remaining_uses)` | Add `0x01` |
| All other sections | — | **compatible** | Copied |

### CGameTask format detail

<details>
<summary>Vanilla (v6)</summary>

```
m_ID(str)
priority(u32)        ← 2nd position
type(u32) · 4×timestamp(u64)
title(str) · desc(str) · 4×vec<str>
icon_rect(16B zeros) · icon_tex(str) · def_location_enabled(u8)
map_hint(str) · map_loc(str) · map_obj_id(u16)
state(u32)           ← last position  (InProgress=0, Fail=1, Completed=2)
─────────────────────────────────────────
1 × g_active_task_id string (after the map)
```

</details>

<details>
<summary>OpenXRay (v7)</summary>

```
m_ID(str)
priority(u32)                ← same 2nd position
state(u32)                   ← moved before type  (Fail=0, InProgress=1, Completed=2)
type(u32) · 4×timestamp(u64)
idx(u16=0)                   [new]
title(str) · desc(str)
article_id(str='')           [new]
article_key(str='')          [new]
4×vec<str>
icon_rect(16B zeros)
icon_tex(str)
def_location_enabled(u8)
map_hint(str) · map_loc(str) · map_obj_id(u16)
sub_objectives_count(u32=0)  [new]
─────────────────────────────────────────
3 × g_active_task_id[eTaskTypeCount] strings (after the map)
```

> **eTaskState enum changed:** vanilla `InProgress=0` becomes OXR `Fail=0` if not remapped.
> The converter remaps 0→1 (InProgress) and 1→0 (Fail); Completed=2 is identical in both.

</details>

---

## How it was developed

1. **`.scop` format analysis** — LZO1X decompression, nested X-Ray chunk parsing
2. **OpenXRay source reading** — `InfoPortion.cpp`, `GameTask.cpp`, `alife_registry_container.cpp`, `GameTaskDefs.h`
3. **Python simulation of the OXR load sequence** to locate every format offset
4. **Identification of 7 format differences** between v6 and v7, each tested on a real playthrough
5. **Final verification**: converter output is bit-for-bit identical to the validated save

Key discovery: two entire sections (`KnownContacts`, `Encyclopedia`) do not exist in vanilla but are expected by OXR, causing a cascading offset shift across the entire registry.

---

## Tested on

- STALKER: Call of Pripyat — GOG version (Windows), running under Wine/Proton on Linux
- OpenXRay dev branch (commit e973013, 2026)
- Save with 21 active quests — main and side missions fully restored

---

## Authors

- **bert** — reverse-engineering, testing, in-game validation
- **[Claude Code](https://claude.com/code)** (Anthropic) — C++ source analysis, converter development, binary debugging

---

## License

MIT — [LICENSE](LICENSE)
