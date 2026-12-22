# Folder Inventory — project guide for Claude Code

## What this is
A drop-in tool that inventories a folder tree (typically an architecture / engineering
firm's project drive) and produces Excel-friendly CSV reports:
folder sizes as an indented tree, file counts, counts per file type (.dwg, .rvt, .sldprt,
.pdf, …) and counts per buyer-facing category (AEC and Manufacturing taxonomies) —
per folder and in total.

**End users are non-technical** (architects, office managers). They double-click a file.
Anything that requires a terminal, flags, or reading an error trace is a failure.

## Hard rules
1. **Read-only.** The scanner must never write, move, rename, or delete anything inside the
   scanned tree, except creating its own report folder and its `.zip` at the top level. Never open file
   contents; metadata (`stat`) only. This matters: scans run on client file servers.
2. **Standard library only** (Python 3.8+). No pip installs — so it runs on any office PC
   that has Python, and so PyInstaller builds stay small and simple.
3. **Single script.** All logic lives in `folder_inventory.py`. Launchers only find Python
   and call it.
4. **Never crash on bad files.** Permission errors, broken links, long paths, odd names →
   record in `Problems.csv` and keep going.
5. **Plain-English output.** Column headers, console messages and `Summary.txt` must be
   understandable by someone who has never opened a terminal.
   End-user guides (`HOW TO USE.txt`, `START HERE - Windows.txt`, `START HERE - Mac.txt`) must fit
   on one screen (a test caps them at 25 lines): numbered steps, no jargon, no file lists, only
   what that download contains. Detail for the operator goes in README.md.
6. Keep tests green: `python3 -m unittest discover tests`. Add a test for every behaviour change.

## Layout
```
folder_inventory.py                  the whole tool (scan → roll up → write reports)
Run Folder Inventory - Windows.bat   double-click launcher (also accepts a dragged folder)
Run Folder Inventory - Mac.command   double-click launcher (must stay chmod +x, LF endings)
Run Folder Inventory - Hide Names - Windows.bat / - Mac.command   same, plus --hide-names
.gitattributes                       pins CRLF for .bat and LF for .command
HOW TO USE.txt                       one-screen guide for the Python kit (.bat/.command)
START HERE - Windows.txt / - Mac.txt one-screen guide shipped with the packaged apps
tests/test_folder_inventory.py       unittest suite
tests/make_sample_tree.py            builds a fake architecture firm (sparse files) for demos
examples/                            real reports from the two sample trees (AEC firm, manufacturer)
.github/workflows/build-apps.yml     builds a no-Python-needed .exe (Windows) and Mac binary
```
The `.bat` files must keep **CRLF** line endings; the `.command` files must keep **LF**.
Launchers pass a folder only when one was dragged onto them (so the folder picker can work),
and put their own file name in `FOLDER_INVENTORY_LAUNCHER` (for the "Hide Names" trigger).

## Settings (top of folder_inventory.py)
- `BRAND_NAME` ("CAD-Records-Inventory") — console banner, Summary.txt title, report folder name
  (`REPORT_PREFIX = "<BRAND_NAME> Report"`) and packaged app name (`APP_NAME`: text before the first comma, keeping letters, digits and hyphens → `CAD-Records-Inventory`;
  the workflow reads it).
- `HIDE_NAMES_DEFAULT` — False. Hide mode is on if this is True, or `--hide-names`, or the
  launcher / packaged app file name matches `hide[ _-]*names` (any case): `launched_as_hide_names()`.
- `SEND_TO` — if set, console ends with "Done! Please send this file to <SEND_TO>: <zip>".

## How it works (folder_inventory.py)
1. **Entry** `main()` — target = CLI arg, else the folder the script/exe sits in
   (`tool_dir()`; handles PyInstaller's `sys.frozen`) if it has real content
   (`folder_has_content()`), else a tkinter "Choose a folder to scan" dialog (`choose_folder()`;
   missing tkinter or Cancel → plain message, exit 0). When scanning its own folder, the
   tool's own files (`own_file_names()` = `TOOL_FILE_NAMES` + running script/exe name) are skipped.
   Old report folders and zips (`is_report_item()`: `REPORT_PREFIX*`, or any
   `* Report - YYYY-MM-DD HHMM[.zip]` so a rebrand still skips them) at the top level are always skipped.
2. **Scan** `scan()` — iterative depth-first walk with `os.scandir` (fast: one directory
   listing per folder, `stat` comes from the listing on Windows). Children sorted
   alphabetically (case-insensitive, ties by exact name), so the list `result.folders` is already
   in tree order and IDs are stable. Each folder gets `hidden_id` ("1.2" → `id_name` "Folder 1.2";
   scanned folder → "Scanned Folder"); non-folder items are numbered per folder ("File 7").
   `largest_files` and `problems` keep both the real path and the hidden path
   ("Folder 1.2/File 7.dwg", real extension). OS error text uses `strerror` only (no paths). Per folder it
   records direct file count/bytes, `Counter`s of files and bytes per extension, oldest/newest
   modified time. Builds the tree label (`├──`, `└──`, `│`) as it goes.
   - Symlinks and Windows junctions are **not followed** (avoids loops/double counting);
     OneDrive/cloud placeholder folders **are** scanned.
   - Windows long paths: `to_fs_path()` adds the `\\?\` prefix.
3. **Roll up** `roll_up()` — walk `folders` backwards (children before parents) and add each
   folder's totals into its parent. After this, `files`, `bytes`, `ext_files`, `ext_bytes`,
   `oldest`, `newest` mean "including everything below".
4. **Report** `write_reports()` → report folder `<BRAND_NAME> Report - YYYY-MM-DD HHMM`
   inside the scanned folder (fallback: Desktop, then home if read-only).
   CSVs are written as UTF-8 **with BOM** so Excel shows tree lines and accents.
   Writers take `hide`; with it every folder/file name goes through `label()/shown_path()/
   shown_name()` or the hidden path. Then `make_zip()` writes `<report folder>.zip` next to it
   (files under a folder of the same name) — never the name key. Zip failure doesn't crash.
   At the end the folder holding the zip is opened with the zip selected.

## Outputs (the contract — change deliberately)
| File | One row per | Key columns |
|---|---|---|
| `1 - Folder Sizes.csv` | folder (tree order) | Level, Folder (tree view), Total Size, Total Size (MB), % of Total Size, Total Files, Total Subfolders, Files/Size Directly In This Folder, Number of File Types, one "(files)" column per category of the chosen taxonomy, BAK Files (earlier DWG saves), Oldest/Newest File Date, Folder Path, Notes |
| `2 - Category Summary.csv` | category, for BOTH taxonomies (best fit first) | Taxonomy ("AEC" / "Manufacturing", best fit gets " (best fit)"), Category, What's Included, Number of Files, Total Size, % of All Files, % of Total Size; each taxonomy ends with "Number of BAK files" and "Number of files (total)" rows |
| `3 - File Types Summary.csv` | extension | File Type, What It Is, Number of Files, Total Size, % of Total Size, % of All Files, Folders Containing This Type, AEC Category, Manufacturing Category (shows a split like "Change Records (6); Drawings (PDF) (1)" when name rules divide one extension), Oldest/Newest File Date |
| `4 - File Types by Folder.csv` | folder | per-extension count columns (engineering-native types always included, then most common others up to `--type-columns`, default 40), All Other Types |
| `Summary.txt` | — | headline totals (files, size, BAK count), both category tables, top 25 types, largest folders/files, notes |
| `Problems.csv` | unreadable item | Path, Problem (only written when needed) |
| `PRIVATE - Name Key.csv` | folder, and each file listed by ID | ID, Real Name, Real Path (hide mode only; never zipped) |
| `<report folder>.zip` | — | next to the report folder: the files above except the name key |

Hide mode replaces names in ALL outputs and the console (tree view, Folder Path, Summary.txt
scanned folder / largest folders / largest files / report folder, Problems.csv). Counts, sizes,
dates, extensions and categories stay real. Summary.txt keeps the long taxonomy names.
Counts in sentences use `count()` / `plural()` ("1 file", "2 files").

Folder totals are always recursive. "Size" is logical file size, not allocated "size on disk".

## Taxonomies (what the buyer-facing categories are)
Every file gets one category in EACH taxonomy (`CATEGORIES` in the script; labels and
"what's included" text must match the lists below — they come from the data-buyer spec):

**AEC:** 2D CAD Drawings · BIM and 3D Models · Coordination Models · Structural Analysis and
Detailing · MEP and Building Performance · PDF and Scanned Drawings · Specs, Calcs and Reports ·
Change and Project Records · Schedules and Quantities · Photos, Renders and Scans · Other

**Manufacturing:** 2D CAD Drawings · 3D CAD Models · Neutral 3D Files · CAM and CNC ·
Electronics · Simulation · Drawings (PDF) · Scanned Drawings · Engineering Documents ·
Change Records · Spreadsheets · Images and Video · Other

Plus two metrics for each: Number of BAK files (earlier DWG saves) and Number of files (total).

The folder-level CSVs use the **best-fit** taxonomy: `detect_profile()` counts files whose type
is flagged `aec` (Revit, Navisworks, ETABS, …) vs `mfg` (SolidWorks, G-code, Gerber, …) in the
table's `signal` column. `--profile aec|mfg` overrides. `2 - Category Summary.csv` always has both.

## How files are classified
1. **By extension** — `FILE_TYPE_TABLE` (a pipe-separated text table near the top):
   `extensions | what it is | AEC category | Manufacturing category | signal`.
   Parsed and validated at import (`_parse_table`); a typo in a category key raises an error.
   Unknown extensions → Other. Extensions are lower-cased; Creo version suffixes are handled
   (`bracket.prt.12` → `.prt`); anything not matching `^[a-z0-9$_~+-]{1,15}$` → "(no extension)".
   Shared extensions are resolved per taxonomy (e.g. `.inp` = eQuest in AEC, Abaqus in mfg).
2. **By name** — `NAME_RULES` for PDF, Word, Excel, email and TIFF only. An extension can't
   tell an RFI from a drawing set, so regexes check the file name, then its own folder name,
   then the parent folder name (not higher — project names like "Energy Center" would
   mis-tag everything). First matching rule wins; each rule lists which file types it may
   re-classify. Names are normalized (lower-case, `_ - . ( ) [ ]` → spaces) before matching.
   - AEC order: change records → schedules → scans/as-builts → MEP → specs/calcs/reports
   - Mfg order: change records (ECO/ECN/markups/minutes) → scans → engineering documents
   - Defaults when no rule matches: AEC PDF → PDF and Scanned Drawings, Word → Specs,
     Excel → Schedules, email → Change and Project Records, TIFF → Photos; Mfg PDF →
     Drawings (PDF), Word → Engineering Documents, Excel → Spreadsheets, TIFF → Images.
   These document categories are **estimates** and Summary.txt says so. Never open file
   contents to improve them without an explicit opt-in flag (rule 1).
3. Known limits: SDS/2 and Tekla models are folders of files (only `.kss`/`.db1` are
   recognised); Onshape is cloud-only (only its exports appear); NX drawings live inside `.prt`.

To add a type: one line in `FILE_TYPE_TABLE` + a case in `tests/test_folder_inventory.py`
(`ClassificationTests.test_native_formats`). To add a keyword: edit `NAME_RULES` + a test.

## CLI (for power users / testing; launchers use the defaults)
```
python3 folder_inventory.py [FOLDER] [--out DIR] [--profile auto|aec|mfg] [--max-depth N] [--type-columns N]
                            [--hide-names] [--no-open] [--pause] [--quiet]
```
`--max-depth` limits which folders are LISTED; totals still include everything.

## Dev workflow
- Tests: `python3 -m unittest discover tests` (also check 3.8: `uv run --no-project --python 3.8 python -m unittest discover tests`)
- Demo: `python3 tests/make_sample_tree.py /tmp/Firm && python3 folder_inventory.py /tmp/Firm --no-open`
  (manufacturer sample: add `--mfg` to the first command)
- Refresh `examples/` after any output change (copy the generated report folder contents).
- Standalone apps: push a tag `v*` (or run the workflow manually) → GitHub Actions builds
  `<APP_NAME>.exe` and a Mac binary with PyInstaller, plus `<APP_NAME> - Hide Names` copies;
  download from the run's Artifacts.
  Local Windows build: `py -m pip install pyinstaller && py -m PyInstaller --onefile --name CAD-Records-Inventory folder_inventory.py` (name = `APP_NAME`).

## Roadmap (pick up from here)
1. **Ship the .exe** — test the GitHub Actions build on a real Windows PC; end users then get
   ONE file to drop in a folder, no Python needed. Consider code-signing to avoid SmartScreen.
2. **Smarter document classification (opt-in)** — e.g. `--read-pdfs` to check whether a PDF has
   a text layer (vector drawing vs scan) and read title blocks. Off by default (rule 1).
3. ~~`--hide-names`~~ — done (v1.2.0).
4. **Excel workbook output** (`.xlsx`, one tab per report, frozen header, autofilter,
   collapsible row groups for the tree). Would need `openpyxl` → only in the packaged app.
5. **Size on disk** (allocated size): `st_blocks*512` on Mac/Linux; on Windows
   `GetCompressedFileSizeW` + cluster rounding via `ctypes`.
6. **Files by year** — count of files per modified-year per category (useful for showing
   data coverage over time).
7. **Duplicate detection** — same name + size first, optional hash for candidates only.
8. **HTML dashboard** (`Report.html`) with a collapsible tree and charts, no dependencies.
9. ~~Folder picker~~ — done (v1.2.0). Not yet tried by hand on Windows / the packaged apps.
