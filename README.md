# CoP vanilla → OpenXRay save converter

**🇫🇷 Ressuscitez vos sauvegardes STALKER: Call of Pripyat dans OpenXRay — toutes vos missions intactes.**

**🇬🇧 Bring your STALKER: Call of Pripyat saves back to life in OpenXRay — all your quests intact.**

Le moteur [OpenXRay](https://github.com/OpenXRay/xray-16) utilise un format de sauvegarde différent du jeu vanilla (v6 → v7). Ce convertisseur permet de reprendre une sauvegarde du jeu original dans le moteur open source.

The [OpenXRay](https://github.com/OpenXRay/xray-16) engine uses a different save format from the vanilla game (v6 → v7). This converter lets you resume a vanilla save in the open-source engine.

---

## 🇫🇷 Fonctionnalités · 🇬🇧 Features

🇫🇷
- Conversion complète du format `.scop` vanilla (Steam/GOG) vers OpenXRay
- Préserve **tout** : inventaire, relations, contacts, lieux, **quêtes principales et secondaires**
- Zéro dépendances Python tierces — uniquement `liblzo2` système
- Rapide : une sauvegarde de 700 Ko se convertit en moins d'une seconde
- Vérifié sur une vraie partie avec 21 quêtes actives (story + side quests)

🇬🇧
- Full conversion of the `.scop` vanilla format (Steam/GOG) to OpenXRay
- Preserves **everything**: inventory, relations, contacts, map locations, **main and side quests**
- Zero third-party Python dependencies — only system `liblzo2`
- Fast: a 700 KB save converts in under a second
- Verified on a real playthrough with 21 active quests (story + side quests)

---

## 🇫🇷 Prérequis · 🇬🇧 Requirements

### 🇫🇷 Convertisseur Python · 🇬🇧 Python converter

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

### 🇫🇷 Patch moteur OpenXRay (obligatoire) · 🇬🇧 OpenXRay engine patch (required)

🇫🇷 Le convertisseur seul ne suffit pas : **OpenXRay doit être patché** avant de compiler.
Un fichier `.patch` prêt à l'emploi est fourni dans [`engine-patch/`](engine-patch/).

🇬🇧 The converter alone is not enough: **OpenXRay must be patched** before compiling.
A ready-to-use `.patch` file is provided in [`engine-patch/`](engine-patch/).

```bash
cd /path/to/xray-16
patch -p1 < /path/to/cop-vanilla2oxr/engine-patch/preserve-base_slot_id.patch
# or:
git apply /path/to/cop-vanilla2oxr/engine-patch/preserve-base_slot_id.patch
```

🇫🇷 Recompilez ensuite OpenXRay normalement. Le patch est compatible **Linux · Windows · macOS**, architectures **x64 et ARM64**.

🇬🇧 Then recompile OpenXRay normally. The patch is compatible with **Linux · Windows · macOS**, architectures **x64 and ARM64**.

> 🇫🇷 **Pourquoi ?** Le champ `base_slot_id` du bitfield `SInvItemPlace` est toujours zéro dans les sauvegardes vanilla. Sans ce patch, OpenXRay ne peut pas retrouver le slot naturel de chaque item et place les armes dans le mauvais emplacement. Le patch est sans effet sur les sauvegardes OXR natives.
>
> 🇬🇧 **Why?** The `base_slot_id` field of the `SInvItemPlace` bitfield is always zero in vanilla saves. Without this patch, OpenXRay cannot find the natural slot for each item and places weapons in the wrong slot. The patch has no effect on native OXR saves.
>
> 🇫🇷 Voir [`engine-patch/README.md`](engine-patch/README.md) pour le détail technique.
> 🇬🇧 See [`engine-patch/README.md`](engine-patch/README.md) for technical details.

---

## 🇫🇷 Installation · 🇬🇧 Installation

```bash
git clone https://github.com/BertoX/cop-vanilla2oxr.git
```

---

## 🇫🇷 Utilisation · 🇬🇧 Usage

```bash
cd cop-vanilla2oxr
python3 scop_vanilla_to_oxr.py <vanilla_save.scop> <output_oxr.scop>
```

🇫🇷 Copiez ensuite le fichier de sortie dans le dossier `savedgames/` de votre installation OpenXRay et chargez-le depuis le menu principal.

🇬🇧 Then copy the output file to the `savedgames/` folder of your OpenXRay installation and load it from the main menu.

---

## 🇫🇷 Où trouver vos sauvegardes vanilla · 🇬🇧 Where to find your vanilla saves

🇫🇷 Avec Steam + Proton (Linux) :

🇬🇧 With Steam + Proton (Linux):

```
~/.local/share/Steam/steamapps/compatdata/<appid>/pfx/drive_c/users/steamuser/
    My Documents/STALKER-CoP/savedgames/
```

---

## 🇫🇷 Ce que fait le convertisseur · 🇬🇧 What the converter does

🇫🇷 Le format `.scop` est un binaire compressé LZO1X contenant des chunks X-Ray imbriqués. OpenXRay (v7) a introduit plusieurs changements de format par rapport au moteur vanilla (v6) :

🇬🇧 The `.scop` format is an LZO1X-compressed binary containing nested X-Ray chunks. OpenXRay (v7) introduced several format changes compared to the vanilla engine (v6):

| Section | Vanilla v6 | OpenXRay v7 | 🇫🇷 Action | 🇬🇧 Action |
|---|---|---|---|---|
| `ALIFE_CHUNK_DATA` (0x0000) | version=6, size=0 (engine bug) | version=7, size=4 | Corrigé | Fixed |
| `CInfoPortionRegistry` | `string` per item | `string + u64 receive_time` | +8 octets par item | +8 bytes per item |
| `CKnownContactsRegistry` | **absent** | empty map (`u32 = 0`) | Insérée | Inserted |
| `CEncyclopediaRegistry` | **absent** | empty map (`u32 = 0`) | Insérée | Inserted |
| `CGameTaskRegistry` | see below | see below | Réécrite | Rewritten |
| `CInventoryItem` cdata | `u16(place) + u8(EXTRA) + f32(cond) + u8(phys)` | `u8(enable_state) + u16(place) + f32(cond) + u8(phys)` | EXTRA→enable_state | EXTRA→enable_state |
| `CEatableItem` cdata | no `remaining_uses` | `+ u8(remaining_uses)` | Ajout `0x01` | Add `0x01` |
| 🇫🇷 Toutes les autres sections · 🇬🇧 All other sections | — | **compatible** | Copiées | Copied |

### 🇫🇷 Détail du format CGameTask · 🇬🇧 CGameTask format detail

<details>
<summary>Vanilla (v6)</summary>

```
m_ID(str)
state(u32) · type(u32) · 4×timestamp(u64)
title(str) · desc(str) · 4×vec<str>
icon_tex(str) · map_hint(str) · map_loc(str) · map_obj_id(u16)
priority(u32)   ← last position
```

</details>

<details>
<summary>OpenXRay (v7)</summary>

```
m_ID(str)
priority(u32)   ← moved to 2nd position
state(u32) · type(u32) · 4×timestamp(u64)
idx(u16=0)             [new]
title(str) · desc(str)
article_id(str='')     [new]
article_key(str='')    [new]
4×vec<str>
icon_rect(Frect=16B)   [new]
icon_tex(str)
def_location_enabled(bool=0) [new]
map_hint(str) · map_loc(str) · map_obj_id(u16)
sub_objectives_count(u32=0)  [new]
```

</details>

---

## 🇫🇷 Comment ça a été développé · 🇬🇧 How it was developed

🇫🇷
1. **Analyse du format `.scop`** — décompression LZO1X, parsing des chunks X-Ray imbriqués
2. **Lecture des sources OpenXRay** — `InfoPortion.cpp`, `GameTask.cpp`, `alife_registry_container.cpp`, `GameTaskDefs.h`
3. **Simulation Python de la séquence de chargement** OXR pour localiser chaque décalage de format
4. **Identification de 5 différences de format** entre v6 et v7, chacune testée sur une vraie partie
5. **Vérification finale** : la sortie du convertisseur est identique bit-à-bit à la sauvegarde validée

La découverte clé : deux sections entières (`KnownContacts`, `Encyclopedia`) n'existent pas en vanilla mais sont attendues par OXR, provoquant un décalage en cascade de tout le registre.

🇬🇧
1. **`.scop` format analysis** — LZO1X decompression, nested X-Ray chunk parsing
2. **OpenXRay source reading** — `InfoPortion.cpp`, `GameTask.cpp`, `alife_registry_container.cpp`, `GameTaskDefs.h`
3. **Python simulation of the OXR load sequence** to locate every format offset
4. **Identification of 5 format differences** between v6 and v7, each tested on a real playthrough
5. **Final verification**: converter output is bit-for-bit identical to the validated save

Key discovery: two entire sections (`KnownContacts`, `Encyclopedia`) do not exist in vanilla but are expected by OXR, causing a cascading offset shift across the entire registry.

---

## 🇫🇷 Testé sur · 🇬🇧 Tested on

- STALKER: Call of Pripyat — GOG version (Windows), running under Wine/Proton on Linux
- OpenXRay dev branch (commit e973013, 2026)
- 🇫🇷 Sauvegarde avec 21 quêtes actives — missions principales et secondaires restaurées intégralement
- 🇬🇧 Save with 21 active quests — main and side missions fully restored

---

## 🇫🇷 Auteurs · 🇬🇧 Authors

- **bert** — 🇫🇷 reverse-engineering, tests, validation jeu · 🇬🇧 reverse-engineering, testing, in-game validation
- **[Claude Code](https://claude.com/code)** (Anthropic) — 🇫🇷 analyse des sources C++, développement du convertisseur, débogage binaire · 🇬🇧 C++ source analysis, converter development, binary debugging

---

## Licence · License

MIT — [LICENSE](LICENSE)
