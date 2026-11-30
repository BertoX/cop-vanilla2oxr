# Engine patch — `preserve-base_slot_id`

## Pourquoi ce patch est nécessaire

Dans STALKER vanilla, le champ `m_ItemCurrPlace` sauvegardé est un `u16` dont les 6 bits de poids
fort (champ `base_slot_id`) sont toujours **zéro** : vanilla ne les utilisait pas.

OpenXRay utilise `base_slot_id` pour placer automatiquement les items quand leur position est
indéfinie (`eItemPlaceUndefined`). Sans ce patch, tous les items aurait `base_slot_id = 0` après
chargement d'une save vanilla convertie, et les armes ne se retrouveraient pas dans leurs
emplacements naturels (pistolet, fusil, grenade).

Le patch est minimal et **sans effet sur les saves OXR natives** : pour ces dernières, la valeur
dans le fichier et celle issue de la config sont identiques — préserver l'une ou l'autre ne change
rien.

## Application

### Linux / macOS

```bash
cd /chemin/vers/xray-16
patch -p1 < preserve-base_slot_id.patch
```

### Windows (Git Bash / WSL)

```bash
cd C:/chemin/vers/xray-16
patch -p1 < preserve-base_slot_id.patch
```

### Via git

```bash
git apply preserve-base_slot_id.patch
```

Recompilez ensuite le moteur normalement. Le patch touche un seul fichier
(`src/xrGame/inventory_item.cpp`) et est compatible x64 et ARM.

## Compatibilité

| Plateforme | Architecture | Statut |
|------------|-------------|--------|
| Linux      | x64         | ✓ Testé |
| Linux      | ARM64       | ✓ Compilable (OpenXRay supporte ARM) |
| Windows    | x64         | ✓ Compatible (MSVC / MinGW) |
| Windows    | ARM64       | ✓ Compatible (MSVC ARM64) |
| macOS      | x64 / ARM64 | ✓ Compatible (OpenXRay supporte Apple Silicon) |
