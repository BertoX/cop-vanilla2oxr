# Call of Pripyat — vanilla → OpenXRay savegame converter

Convert a **vanilla STALKER: Call of Pripyat** save (v6) into an **OpenXRay**-compatible save (v7),
preserving your inventory, relations, map locations, and **all missions** (story + side quests).

## Requirements

- Python 3.6+
- `liblzo2` (LZO compression library)
  ```
  # Debian / Ubuntu / Arch
  sudo apt install liblzo2-2      # or: sudo pacman -S lzo
  ```

## Usage

```bash
python3 scop_vanilla_to_oxr.py <input_vanilla.scop> <output_oxr.scop>
```

### Example

```bash
python3 scop_vanilla_to_oxr.py \
    "steamuser - quicksave.scop" \
    "steamuser - quicksave-oxr.scop"
```

Then copy the output file into your OpenXRay `savedgames/` folder and load it from the main menu.

## What it converts

The `.scop` format is a LZO-compressed binary with an outer header followed by X-Ray chunks.
OpenXRay (v7) introduced several registry format changes vs. the vanilla engine (v6):

| Section | Vanilla v6 | OpenXRay v7 |
|---|---|---|
| `ALIFE_CHUNK_DATA` (0x0000) | version = 6, **size = 0** (bug) | version = 7, size = 4 |
| `CInfoPortionRegistry` | `string` per item | `string + u64 receive_time` per item |
| `CKnownContactsRegistry` | **absent** | empty map (`u32 = 0`) |
| `CEncyclopediaRegistry` | **absent** | empty map (`u32 = 0`) |
| `CGameTaskRegistry` | see below | see below |
| everything else | — | **compatible, copied verbatim** |

### GameTask format change

Vanilla `CGameTask` layout:
```
m_ID(str) · state(u32) · type(u32) · 4×timestamp(u64)
· title(str) · desc(str) · 4×vec<str>
· icon_tex(str) · map_hint(str) · map_loc(str) · map_obj_id(u16)
· priority(u32)                          ← priority is LAST
1 × g_active_task_id string after the outer map
```

OpenXRay `CGameTask` layout:
```
m_ID(str) · priority(u32)               ← priority is SECOND (moved)
· state(u32) · type(u32) · 4×timestamp(u64)
· idx(u16=0) [NEW]
· title(str) · desc(str)
· article_id(str='') [NEW] · article_key(str='') [NEW]
· 4×vec<str>
· icon_rect(Frect=16B zeros) [NEW]
· icon_tex(str)
· def_location_enabled(bool=0) [NEW]
· map_hint(str) · map_loc(str) · map_obj_id(u16)
· sub_objectives_count(u32=0) [NEW]
3 × g_active_task_id strings after the outer map (eTaskTypeCount=3)
```

## Tested on

- Vanilla STALKER: Call of Pripyat (Steam, Proton)
- OpenXRay dev branch (commit e973013, 2026)
- 21 missions (story + side quests) successfully restored

## License

MIT — see [LICENSE](LICENSE)
