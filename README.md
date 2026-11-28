# CoP vanilla → OpenXRay save converter

**Ressuscitez vos sauvegardes STALKER: Call of Pripyat dans OpenXRay — toutes vos missions intactes.**

Le moteur OpenXRay utilise un format de sauvegarde légèrement différent du jeu vanilla (v6 → v7).
Ce convertisseur analyse les deux formats en profondeur et reconstruit chaque section du registre avec précision, sans rien perdre.

---

## Fonctionnalités

- Conversion complète du format `.scop` vanilla (Steam/GOG) vers OpenXRay
- Préserve **tout** : inventaire, relations, contacts, lieux, **quêtes principales et secondaires**
- Zéro dépendances Python tierces — uniquement `liblzo2` système
- Rapide : une sauvegarde de 700 Ko se convertit en moins d'une seconde
- Vérifié sur une vraie partie avec 21 quêtes actives (story + side quests)

---

## Prérequis

- Python 3.6+
- `liblzo2` (bibliothèque de compression LZO)

```bash
# Arch Linux / Manjaro
sudo pacman -S lzo

# Debian / Ubuntu
sudo apt install liblzo2-2

# Fedora / RHEL
sudo dnf install lzo
```

---

## Installation

Pas d'installation requise. Clonez et lancez directement :

```bash
git clone https://github.com/bertcanl/cop-vanilla2oxr.git
cd cop-vanilla2oxr
```

---

## Utilisation

```bash
python3 scop_vanilla_to_oxr.py <sauvegarde_vanilla.scop> <sortie_oxr.scop>
```

### Exemple concret

```bash
python3 scop_vanilla_to_oxr.py \
    "steamuser - quicksave.scop" \
    "steamuser - quicksave-oxr.scop"
```

Copiez ensuite le fichier de sortie dans le dossier `savedgames/` de votre installation OpenXRay et chargez-le depuis le menu principal.

---

## Où trouver vos sauvegardes vanilla

Avec Steam + Proton (Linux), les sauvegardes se trouvent typiquement ici :

```
~/.local/share/Steam/steamapps/compatdata/<appid>/pfx/drive_c/users/steamuser/
    My Documents/STALKER-CoP/savedgames/
```

---

## Ce que fait le convertisseur

Le format `.scop` est un binaire compressé LZO1X contenant des chunks X-Ray imbriqués.
OpenXRay (v7) a introduit plusieurs changements de format de registre par rapport au moteur vanilla (v6) :

| Section | Vanilla v6 | OpenXRay v7 | Action |
|---|---|---|---|
| `ALIFE_CHUNK_DATA` (0x0000) | version=6, size=0 (bug moteur) | version=7, size=4 | Corrigé |
| `CInfoPortionRegistry` | `string` par item | `string + u64 receive_time` | +8 octets par item |
| `CKnownContactsRegistry` | **absente** | map vide (`u32 = 0`) | Insérée |
| `CEncyclopediaRegistry` | **absente** | map vide (`u32 = 0`) | Insérée |
| `CGameTaskRegistry` | voir ci-dessous | voir ci-dessous | Reécrite |
| Toutes les autres sections | — | **compatibles** | Copiées |

### Détail du format CGameTask

<details>
<summary>Vanilla (v6)</summary>

```
m_ID(str)
state(u32) · type(u32) · 4×timestamp(u64)
title(str) · desc(str) · 4×vec<str>
icon_tex(str) · map_hint(str) · map_loc(str) · map_obj_id(u16)
priority(u32)   ← en dernière position
─────────────────────────────────────────
1 × g_active_task_id string (après la map)
```

</details>

<details>
<summary>OpenXRay (v7)</summary>

```
m_ID(str)
priority(u32)   ← déplacé en 2e position
state(u32) · type(u32) · 4×timestamp(u64)
idx(u16=0) [nouveau]
title(str) · desc(str)
article_id(str='') [nouveau] · article_key(str='') [nouveau]
4×vec<str>
icon_rect(Frect=16B zeros) [nouveau]
icon_tex(str)
def_location_enabled(bool=0) [nouveau]
map_hint(str) · map_loc(str) · map_obj_id(u16)
sub_objectives_count(u32=0) [nouveau]
─────────────────────────────────────────
3 × g_active_task_id[eTaskTypeCount] strings (après la map)
```

</details>

---

## Comment ça a été développé

Ce convertisseur est né d'une session de reverse-engineering binaire en profondeur :

1. **Analyse du format `.scop`** — décompression LZO1X, parsing des chunks X-Ray imbriqués
2. **Lecture des sources OpenXRay** — `InfoPortion.cpp`, `GameTask.cpp`, `alife_registry_container.cpp`, `GameTaskDefs.h`
3. **Simulation Python de la séquence de chargement** OXR pour localiser chaque décalage de format
4. **Identification de 5 différences de format** entre v6 et v7, chacune testée sur une vraie partie
5. **Vérification finale** : la sortie du convertisseur est identique bit-à-bit à la sauvegarde validée

La découverte clé : deux sections entières (`KnownContacts`, `Encyclopedia`) n'existent pas en vanilla mais sont attendues par OXR, provoquant un décalage en cascade de tout le registre.

---

## Testé sur

- STALKER: Call of Pripyat (Steam, Proton, Linux)
- OpenXRay dev branch (commit e973013, 2026)
- Sauvegarde avec 21 quêtes actives — missions principales et secondaires restaurées intégralement

---

## Auteurs

- **bert** · [Can'l](https://canl.nc) — reverse-engineering, tests, validation jeu
- **[Claude Code](https://claude.com/code)** (Anthropic) — analyse des sources C++, développement du convertisseur, débogage binaire

---

## Licence

MIT © 2026 [Can'l](https://canl.nc) — voir [LICENSE](LICENSE)
