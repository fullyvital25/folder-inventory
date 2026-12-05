# Folder Inventory

Drop it into any folder, double-click, and get a full inventory of everything underneath:
folder sizes as an indented tree, file counts, how many of each file type
(.dwg, .rvt, .sldprt, .pdf …) exist, and totals per category for two taxonomies —
AEC (architecture/structural/MEP) and Manufacturing — per folder and in total. Read-only, no installs
beyond Python, built for non-technical users.

**End users:** see `HOW TO USE.txt`.
**Developers / Claude Code:** see `CLAUDE.md` for architecture, rules and roadmap.

## Quick start
```bash
python3 folder_inventory.py "/path/to/folder"          # or double-click a launcher
python3 folder_inventory.py "/path/to/folder" --hide-names   # IDs instead of names
python3 -m unittest discover tests                     # run tests
python3 tests/make_sample_tree.py /tmp/Firm            # fake architecture firm for demos
python3 tests/make_sample_tree.py /tmp/Mfg --mfg       # fake manufacturer
```

## What you hand to an end user
Either the kit:
`folder_inventory.py`, `Run Folder Inventory - Windows.bat`, `Run Folder Inventory - Mac.command`, `HOW TO USE.txt`
(add the `Run Folder Inventory - Hide Names - …` launchers for a copy that hides folder and file names)

…or (no Python needed) the single `TrueLinkageAI.exe` (Windows; a Mac binary too) built by the GitHub Actions
workflow in `.github/workflows/build-apps.yml`. It also builds `TrueLinkageAI - Hide Names.exe`,
which hides names with no flags or settings.

Every run writes the report folder plus a `.zip` of it to send back. Set `SEND_TO` and
`BRAND_NAME` at the top of `folder_inventory.py` to customise the console message and naming.

## Output
See `examples/` for real reports generated from the two sample trees.
