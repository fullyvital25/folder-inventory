# Folder Inventory

Drop it into any folder, double-click, and get a full inventory of everything underneath:
folder sizes as an indented tree, file counts, how many of each file type
(.dwg, .rvt, .sldprt, .pdf …) exist, and totals per category for two taxonomies —
AEC (architecture/structural/MEP) and Manufacturing — per folder and in total. Read-only, no installs
beyond Python, built for non-technical users.

**End users** get a one-screen guide: `START HERE - Windows.txt` / `START HERE - Mac.txt` (with the apps) or `HOW TO USE.txt` (with the Python kit). Everything else is in this README.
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

…or (no Python needed) the single `CAD-Records-Inventory.exe` (Windows; a Mac binary too) built by the GitHub Actions
workflow in `.github/workflows/build-apps.yml`. It also builds `CAD-Records-Inventory - Hide Names.exe`,
which hides names with no flags or settings.

Every run writes the report folder plus a `.zip` of it to send back. Set `SEND_TO` and
`BRAND_NAME` at the top of `folder_inventory.py` to customise the console message and naming.

## Output
See `examples/` for real reports generated from the two sample trees.

## What the client gets back to you
Each run creates `CAD-Records-Inventory Report - <date time>` inside the scanned folder
(Desktop if that folder is read-only) and a `.zip` of it next to it. The client sends you the zip.

| File | What's in it |
|---|---|
| `1 - Folder Sizes.csv` | Every folder as a tree: total size, file counts, files per category, BAK files, date range |
| `2 - Category Summary.csv` | Start here. Totals per category, AEC and Manufacturing (best fit first) |
| `3 - File Types Summary.csv` | One row per file type (.dwg, .pdf …) for the whole scan |
| `4 - File Types by Folder.csv` | The folder tree with one column per file type |
| `Summary.txt` | Headline numbers in plain English |
| `Problems.csv` | Only if some files or folders couldn't be read |

The CSVs are UTF-8 with a BOM and open directly in Excel, Google Sheets, or an AI tool.

Good to know:
- Folder totals include everything inside their subfolders.
- CAD, BIM, structural, MEP, CAM and similar files are counted exactly by file type. PDFs, Word,
  Excel and emails are sorted into RFIs, specs, schedules etc. by file and folder names, so those
  counts are good estimates.
- Big drives take roughly a few minutes per million files; network drives are slower.
- Running it again is safe; old reports and zips are ignored by new scans.
- If the tool is alone in a folder (nothing to scan), it asks which folder to scan.
- On Windows, dragging a folder onto the `.bat` launcher scans that folder.

## Hiding names (for clients who don't want to share project names)
Give the client the "Hide Names" app (`CAD-Records-Inventory - Hide Names.exe`) or the
`Run Folder Inventory - Hide Names - …` launcher. Every folder and file name in the report becomes
an ID: the scanned folder is "Scanned Folder", folders are "Folder 1", "Folder 1.2", and listed
files are "Folder 1.2/File 7.dwg" (file type kept). Counts, sizes, dates and types stay real, and
the same folders always get the same IDs.

The client's report folder also gets `PRIVATE - Name Key.csv`, which maps IDs back to real names.
It is never put in the zip, and the window tells them not to send it.

## Mac notes
The Mac app only runs on Apple-chip Macs (M1 or newer) and is not signed, so the first launch
needs System Settings → Privacy & Security → "Open Anyway". Unzip `CAD-Records-Inventory for Mac.zip`
before handing it over (or hand over that zip). For Intel Macs use the Python kit.
