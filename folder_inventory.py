#!/usr/bin/env python3
"""
Folder Inventory
================
Scans a folder and everything inside it (all subfolders, any depth) and writes
an easy-to-read report into a new folder called
"<BRAND_NAME> Report - <date time>" (BRAND_NAME is set below),
plus a zip of it next to it that is ready to send:

  1 - Folder Sizes.csv           every folder as an indented tree: total size, file
                                 counts, files per category, BAK count, date range
  2 - Category Summary.csv       files and size per category, for BOTH taxonomies:
                                 AEC (architecture/structural/MEP) and Manufacturing
  3 - File Types Summary.csv     every file extension found (.dwg, .rvt, .sldprt ...)
  4 - File Types by Folder.csv   the folder tree with one column per file type
  Summary.txt                    the headline numbers in plain English
  Problems.csv                   anything that could not be read (only if needed)
  PRIVATE - Name Key.csv         only with --hide-names: IDs -> real names (never zipped)

The tool is READ-ONLY: it never opens, moves, changes or deletes anything it scans.
It only reads names, sizes and dates.

How to run
----------
* Easiest: double-click the launcher for your computer. It scans the folder the
  launcher is sitting in.
* Windows: you can also drag any folder onto the launcher to scan that folder.
* If the tool is in a folder on its own, it asks which folder to scan.
* --hide-names (or a launcher/app named "... Hide Names ...") replaces every folder
  and file name with an ID such as "Folder 1.2", so the report can be shared.
* Command line:  python3 folder_inventory.py [FOLDER] [options]   (see --help)

Needs Python 3.8 or newer and nothing else (standard library only).
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import heapq
import os
import re
import subprocess
import sys
import time
import zipfile
from collections import Counter, defaultdict

# ---------------------------------------------------------------------------
# SETTINGS - safe to edit
# ---------------------------------------------------------------------------
# Name shown in the console, Summary.txt, the report folder and the packaged app.
BRAND_NAME = "CAD-Records-Inventory"
# True = always replace folder and file names with IDs ("Folder 1.2") in the reports.
# It is also switched on by --hide-names, or when the launcher / app file name
# contains "Hide Names" (e.g. "FolderInventory - Hide Names.exe").
HIDE_NAMES_DEFAULT = False
# Who the zipped report should be sent to, e.g. "reports@example.com". Empty = don't say.
SEND_TO = ""
# ---------------------------------------------------------------------------

TOOL_VERSION = "1.2.0"
REPORT_PREFIX = f"{BRAND_NAME} Report"
# Packaged app file name: the brand up to its first comma, keeping only letters, digits
# and hyphens ("CAD-Records-Inventory").
APP_NAME = re.sub(r"[^A-Za-z0-9-]+", "", BRAND_NAME.split(",")[0]).strip("-") or "FolderInventory"
NAME_KEY_FILE = "PRIVATE - Name Key.csv"
# Report folders/zips from earlier runs, even ones made under a different BRAND_NAME.
_OLD_REPORT_RE = re.compile(r" Report - \d{4}-\d{2}-\d{2} \d{4}( \(\d+\))?(\.zip)?$")
_HIDE_NAMES_RE = re.compile(r"hide[\s_-]*names", re.IGNORECASE)
LAUNCHER_ENV = "FOLDER_INVENTORY_LAUNCHER"  # launchers put their own file name here

# Files that make up the tool itself. (Older app names are listed too, so a client who
# still has one next to a newer copy doesn't see it counted.) They are skipped when the tool scans the
# folder it is sitting in, so they don't show up in the counts.
TOOL_FILE_NAMES = {
    "folder_inventory.py",
    "Run Folder Inventory - Windows.bat",
    "Run Folder Inventory - Mac.command",
    "Run Folder Inventory - Hide Names - Windows.bat",
    "Run Folder Inventory - Hide Names - Mac.command",
    "HOW TO USE.txt",
    "START HERE - Windows.txt",
    "START HERE - Mac.txt",
    APP_NAME + ".exe",
    APP_NAME,
    APP_NAME + " - Hide Names.exe",
    APP_NAME + " - Hide Names",
    "FolderInventory.exe", "FolderInventory", "FolderInventory - Hide Names.exe",
    "FolderInventory - Hide Names",
    "TrueLinkageAI.exe", "TrueLinkageAI", "TrueLinkageAI - Hide Names.exe",
    "TrueLinkageAI - Hide Names",
}
# Files the operating system leaves lying around; they don't count as "real content"
# when deciding whether to show the folder picker.
OS_CLUTTER = {".ds_store", "desktop.ini", "thumbs.db", "icon\r"}

NO_EXT = "(no extension)"

# ---------------------------------------------------------------------------
# TAXONOMIES
# Every file is put in one category of EACH taxonomy. The folder-level CSVs use
# the taxonomy that fits the scanned data best (auto-detected, or --profile).
# (key, label, what's included)
# ---------------------------------------------------------------------------
PROFILES = ("aec", "mfg")
PROFILE_NAMES = {
    "aec": "AEC (architecture, structural, MEP, construction)",
    "mfg": "Manufacturing (mechanical, electronics, CAM, simulation)",
}
PROFILE_SHORT = {"aec": "AEC", "mfg": "Manufacturing"}
CATEGORIES = {
    "aec": [
        ("cad2d", "2D CAD Drawings", "DWG, DXF, DGN"),
        ("bim", "BIM and 3D Models", "Revit, ArchiCAD, Vectorworks, IFC, SketchUp, Rhino"),
        ("coord", "Coordination Models", "Navisworks (NWD, NWC, NWF), Solibri"),
        ("struct", "Structural Analysis and Detailing", "ETABS, SAP2000, STAAD, RISA, RAM, Tekla, SDS/2"),
        ("mep", "MEP and Building Performance", "HVAC, electrical, lighting, energy, fire protection, fire alarm, lifts"),
        ("pdf", "PDF and Scanned Drawings", "Drawing sets, scans of paper drawings, as-builts"),
        ("specs", "Specs, Calcs and Reports", "Specifications, design calculations, code and inspection reports"),
        ("change", "Change and Project Records", "RFIs, submittals, shop drawings, change orders, project emails with attachments"),
        ("sched", "Schedules and Quantities", "Door, window, finish and equipment schedules; BOQ and quantity takeoffs"),
        ("media", "Photos, Renders and Scans", "Renders, site photos, video, laser scans and point clouds"),
        ("other", "Other", "Anything not listed above"),
    ],
    "mfg": [
        ("cad2d", "2D CAD Drawings", "DWG, DXF, native drawing files (SolidWorks, Inventor, NX, Creo, CATIA)"),
        ("cad3d", "3D CAD Models", "SolidWorks, Inventor, NX, Creo, CATIA, Fusion, Solid Edge, Onshape"),
        ("neutral", "Neutral 3D Files", "STEP, IGES, Parasolid, STL"),
        ("cam", "CAM and CNC", "G-code, NC programs, CAM files"),
        ("elec", "Electronics", "Altium, KiCad, Eagle, Gerber"),
        ("sim", "Simulation", "Ansys, Abaqus"),
        ("pdf", "Drawings (PDF)", "Drawing sheets exported to PDF"),
        ("scan", "Scanned Drawings", "Scans of paper drawings"),
        ("docs", "Engineering Documents", "Specifications, calculations, test and inspection reports, work instructions (PDF, Word)"),
        ("change", "Change Records", "ECOs, ECNs, design review markups, meeting minutes"),
        ("sheet", "Spreadsheets", "BOMs, data exports"),
        ("media", "Images and Video", "Renders, photos, video"),
        ("other", "Other", "Anything not listed above"),
    ],
}
CAT_LABEL = {p: {k: label for k, label, _ in cats} for p, cats in CATEGORIES.items()}
CAT_ORDER = {p: [k for k, _, _ in cats] for p, cats in CATEGORIES.items()}
# Categories that are "documents/media" rather than engineering-native formats.
GENERIC_CATS = {
    "aec": {"pdf", "specs", "change", "sched", "media", "other"},
    "mfg": {"pdf", "scan", "docs", "change", "sheet", "media", "other"},
}

# ---------------------------------------------------------------------------
# FILE-TYPE TABLE. Edit freely, one line per file type (or several, comma-separated):
#   extensions | what it is | AEC category | Manufacturing category | signal
# Category keys are the first items in CATEGORIES above. "signal" (optional) is
# aec or mfg: files of that type vote for which taxonomy the scan is shown in.
# Extensions not listed here go to "other" in both taxonomies.
# ---------------------------------------------------------------------------
FILE_TYPE_TABLE = r"""
# --- 2D CAD drawings --------------------------------------------------------
dwg            | AutoCAD drawing                          | cad2d  | cad2d
dxf            | CAD drawing exchange format              | cad2d  | cad2d
dgn            | MicroStation drawing                     | cad2d  | cad2d   | aec
dwf, dwfx      | Autodesk Design Web Format drawing       | cad2d  | cad2d
dwt            | AutoCAD drawing template                 | cad2d  | cad2d
dws            | AutoCAD drawing standards                | cad2d  | cad2d
dst            | AutoCAD sheet set                        | cad2d  | cad2d
slddrw         | SolidWorks drawing                       | cad2d  | cad2d   | mfg
idw            | Inventor drawing                         | cad2d  | cad2d   | mfg
dft            | Solid Edge drawing                       | cad2d  | cad2d   | mfg
drw            | Creo drawing                             | cad2d  | cad2d   | mfg
catdrawing     | CATIA drawing                            | cad2d  | cad2d   | mfg
# CAD support files (not drawings)
ctb, stb       | AutoCAD plot style (support file)        | other  | other
pc3, pmp       | AutoCAD plotter config (support file)    | other  | other
lin, pat, shx  | CAD linetype/hatch/font (support file)   | other  | other
lsp, cuix      | AutoCAD customization (support file)     | other  | other
cel            | MicroStation cell library                | other  | other

# --- BIM and 3D (AEC) -------------------------------------------------------
rvt            | Revit project                            | bim    | cad3d   | aec
rfa            | Revit family                             | bim    | cad3d   | aec
rte, rft       | Revit template                           | bim    | other   | aec
pln, pla       | ArchiCAD project                         | bim    | cad3d   | aec
tpl            | ArchiCAD template                        | bim    | other   | aec
vwx            | Vectorworks drawing                      | bim    | cad3d   | aec
ifc, ifczip, ifcxml | IFC open BIM model                  | bim    | neutral | aec
skp            | SketchUp model                           | bim    | cad3d   | aec
3dm            | Rhino model                              | bim    | cad3d
gh, ghx        | Grasshopper definition                   | bim    | cad3d
max            | 3ds Max scene                            | bim    | media
blend          | Blender scene                            | bim    | media
c4d            | Cinema 4D scene                          | bim    | media
3ds, fbx, obj, dae | 3D mesh model                        | bim    | neutral
mtl            | OBJ material library                     | bim    | neutral
glb, gltf, usd, usdz | 3D scene / web 3D model            | bim    | neutral
adsk           | Autodesk exchange file                   | bim    | neutral

# --- Coordination ------------------------------------------------------------
nwd            | Navisworks published model               | coord  | other   | aec
nwc            | Navisworks cache model                   | coord  | other   | aec
nwf            | Navisworks file set                      | coord  | other   | aec
smc            | Solibri model checker project            | coord  | other   | aec
bcf, bcfzip    | BIM Collaboration Format issues          | coord  | other   | aec

# --- Structural analysis and detailing ---------------------------------------
edb            | ETABS model                              | struct | other   | aec
e2k            | ETABS text model                         | struct | other   | aec
sdb            | SAP2000 model                            | struct | other   | aec
s2k            | SAP2000 text model                       | struct | other   | aec
fdb            | CSI SAFE model                           | struct | other   | aec
bdb            | CSiBridge model                          | struct | other   | aec
std            | STAAD.Pro model                          | struct | other   | aec
anl            | STAAD.Pro analysis output                | struct | other   | aec
r3d            | RISA-3D model                            | struct | other   | aec
rfl            | RISAFloor model                          | struct | other   | aec
rss            | RAM Structural System model              | struct | other   | aec
cpt            | RAM Concept model                        | struct | other   | aec
db1            | Tekla Structures model database          | struct | other   | aec
tsmd           | Tekla Structural Designer model          | struct | other   | aec
ted            | Tekla Tedds calculation                  | struct | other   | aec
kss            | Steel detailing exchange (KISS: SDS/2, Tekla) | struct | other | aec
rtd            | Autodesk Robot structural model          | struct | other   | aec
esa            | SCIA Engineer model                      | struct | other   | aec
rf5, rf6       | Dlubal RFEM model                        | struct | other   | aec
ideacon        | IDEA StatiCa connection                  | struct | other   | aec
ec6            | ENERCALC calculation                     | struct | other   | aec

# --- MEP and building performance --------------------------------------------
idf            | EnergyPlus energy model                  | mep    | sim     | aec
epw            | Weather file for energy modeling         | mep    | other   | aec
inp            | eQuest/DOE-2 input (AEC) or Abaqus input (mfg) | mep | sim
pd2            | eQuest project                           | mep    | other   | aec
gbxml          | Green Building XML energy model          | mep    | other   | aec
e3a            | Carrier HAP project archive              | mep    | other   | aec
trc            | Trane TRACE load/energy model            | mep    | other   | aec
dlx, evo       | DIALux lighting project                  | mep    | other   | aec
agi            | AGi32 lighting calculation               | mep    | other   | aec
ies, ldt       | Photometric light data                   | mep    | other   | aec

# --- Mechanical 3D CAD (manufacturing) ---------------------------------------
sldprt         | SolidWorks part                          | bim    | cad3d   | mfg
sldasm         | SolidWorks assembly                      | bim    | cad3d   | mfg
ipt            | Inventor part                            | bim    | cad3d   | mfg
iam            | Inventor assembly                        | bim    | cad3d   | mfg
ipn            | Inventor presentation                    | bim    | cad3d   | mfg
prt            | NX or Creo part                          | bim    | cad3d   | mfg
asm            | Creo or Solid Edge assembly              | bim    | cad3d   | mfg
par, psm, pwd  | Solid Edge part / sheet metal / weldment | bim    | cad3d   | mfg
catpart        | CATIA part                               | bim    | cad3d   | mfg
catproduct     | CATIA assembly                           | bim    | cad3d   | mfg
cgr            | CATIA graphical representation           | bim    | cad3d   | mfg
f3d, f3z       | Autodesk Fusion design                   | bim    | cad3d   | mfg
3dxml          | CATIA/3DEXPERIENCE 3D XML                | bim    | neutral | mfg

# --- Neutral 3D -----------------------------------------------------------------
step, stp      | STEP 3D model                            | bim    | neutral
iges, igs      | IGES 3D model                            | bim    | neutral
x_t, x_b       | Parasolid 3D model                       | bim    | neutral
sat, sab       | ACIS 3D model                            | bim    | neutral
jt             | JT 3D model                              | bim    | neutral
stl            | STL mesh (3D printing)                   | bim    | neutral
3mf            | 3MF 3D printing model                    | bim    | neutral

# --- CAM and CNC ---------------------------------------------------------------
nc, cnc, ngc   | NC / CNC program                         | other  | cam     | mfg
gcode, tap     | G-code program                           | other  | cam     | mfg
mpf, spf       | Siemens Sinumerik NC program             | other  | cam     | mfg
eia            | NC program (EIA format)                  | other  | cam     | mfg
nci            | Mastercam toolpath data                  | other  | cam     | mfg
mcam, emcam    | Mastercam file                           | other  | cam     | mfg
mcx, mcx-7, mcx-8, mcx-9 | Mastercam file (older)         | other  | cam     | mfg
cls, apt       | CAM cutter location / APT toolpath       | other  | cam     | mfg
esp            | ESPRIT CAM file                          | other  | cam     | mfg

# --- Electronics ----------------------------------------------------------------
schdoc, pcbdoc | Altium schematic / PCB                   | other  | elec    | mfg
prjpcb, outjob | Altium project / output job              | other  | elec    | mfg
schlib, pcblib | Altium library                           | other  | elec    | mfg
kicad_pcb, kicad_sch, kicad_pro, kicad_mod, kicad_sym | KiCad design | other | elec | mfg
sch, brd, lbr  | Eagle schematic / board / library        | other  | elec    | mfg
dsn, opj       | OrCAD design / project                   | other  | elec    | mfg
gbr, ger       | Gerber PCB manufacturing file            | other  | elec    | mfg
gtl, gbl, gto, gbo, gts, gbs, gtp, gbp, gko, gm1 | Gerber PCB layer | other | elec | mfg
drl, xln       | PCB drill file                           | other  | elec    | mfg

# --- Simulation -----------------------------------------------------------------
wbpj, wbpz     | Ansys Workbench project                  | other  | sim     | mfg
mechdat, agdb  | Ansys Mechanical / DesignModeler         | other  | sim     | mfg
cdb, rst, rth  | Ansys model / results                    | other  | sim     | mfg
cas            | Ansys Fluent case                        | other  | sim     | mfg
cae, odb, jnl  | Abaqus model / results / journal         | other  | sim     | mfg
mph            | COMSOL model                             | other  | sim     | mfg
bdf, nas, op2  | Nastran model / results                  | other  | sim     | mfg
fem, hm        | HyperMesh / OptiStruct model             | other  | sim     | mfg

# --- PDF and scans ------------------------------------------------------------
pdf            | PDF document                             | pdf    | pdf
cal, cg4       | CALS raster (scanned drawing)            | pdf    | scan

# --- Documents, calcs, email, spreadsheets ------------------------------------
doc, docx      | Word document                            | specs  | docs
dot, dotx      | Word template                            | specs  | docs
rtf, odt, pages | Text document                           | specs  | docs
xmcd, mcdx     | Mathcad calculation                      | specs  | docs
msg, eml       | Email message                            | change | other
pst, ost, mbox | Mailbox archive                          | change | other
xls, xlsx, xlsm, xlsb | Excel workbook                    | sched  | sheet
csv, ods, numbers | Spreadsheet / data export             | sched  | sheet
mpp            | Microsoft Project schedule               | sched  | other
xer            | Primavera P6 schedule                    | sched  | other
txt, md        | Plain text                               | other  | other
ppt, pptx, key, odp | Presentation                        | other  | other
one, vsd, vsdx | OneNote / Visio file                     | other  | other
htm, html, xml, json | Web page / data file               | other  | other

# --- Photos, renders, video, laser scans --------------------------------------
jpg, jpeg      | JPEG image                               | media  | media
png, gif, bmp, webp | Image                               | media  | media
heic           | iPhone photo                             | media  | media
tif, tiff      | TIFF image (often renders or scans)      | media  | media
raw, cr2, nef, dng | Camera raw photo                     | media  | media
psd            | Photoshop image                          | media  | media
ai, eps, svg   | Vector artwork                           | media  | media
hdr, exr       | HDR / render image                       | media  | media
vrscene, vrmat, vrmesh | V-Ray render scene/material      | media  | media
tm             | Twinmotion project                       | media  | media
ls             | Lumion scene                             | media  | media
mp4, mov, avi, wmv, mkv, m4v, webm | Video                | media  | media
rcp, rcs       | Autodesk ReCap point cloud               | media  | other
e57, las, laz, pts, ptx, pod, fls | Laser scan / point cloud | media | other

# --- Other known types ----------------------------------------------------------
bak            | Backup (usually an earlier DWG save)     | other  | other
sv$, ac$       | AutoCAD autosave / temp                  | other  | other
dwl, dwl2      | AutoCAD lock file                        | other  | other
tmp, temp, old, log, slog, lck | Temp / log / lock file   | other  | other
zip, rar, 7z, tar, gz, tgz, bz2, xz, iso | Archive        | other  | other
indd, idml     | InDesign document                        | other  | other
mp3, wav, m4a, aac, wma, flac | Audio                     | other  | other
shp, dbf, prj, kml, kmz, geojson, gpx, mxd, aprx, qgz | GIS / mapping | other | other
exe, msi, dll, bat, cmd, ps1, py, command, app, dmg, pkg | Program / script | other | other
ini, db, lnk, url | Settings / thumbnail cache / shortcut | other  | other
"""


def _parse_table(text: str) -> dict:
    info = {}
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 4:
            raise ValueError(f"FILE_TYPE_TABLE line {n} needs 4 columns: {raw!r}")
        exts, desc, aec, mfg = parts[:4]
        signal = parts[4] if len(parts) > 4 else ""
        if aec not in CAT_LABEL["aec"] or mfg not in CAT_LABEL["mfg"] or signal not in ("", "aec", "mfg"):
            raise ValueError(f"FILE_TYPE_TABLE line {n} has an unknown category or signal: {raw!r}")
        for ext in exts.split(","):
            ext = ext.strip().lower().lstrip(".")
            if ext:
                info.setdefault(ext, {"desc": desc, "aec": aec, "mfg": mfg, "signal": signal})
    return info


EXT_INFO = _parse_table(FILE_TYPE_TABLE)

# ---------------------------------------------------------------------------
# NAME RULES. PDFs, Word, Excel, email and TIFFs can't be classified by extension
# alone (an RFI and a drawing set are both PDFs). These rules look at the file
# name, then the names of its own folder and the folder above it.
# (category, pattern, file types the rule may re-classify). First match wins.
# Names are lower-cased and _ - . ( ) [ ] become spaces before matching.
# ---------------------------------------------------------------------------
_PDF = {"pdf"}
_WORD = {"doc", "docx", "dot", "dotx", "rtf", "odt", "pages", "txt"}
_XL = {"xls", "xlsx", "xlsm", "xlsb", "csv", "ods", "numbers"}
_MAIL = {"msg", "eml"}
_TIF = {"tif", "tiff"}
_SCAN_RE = (r"\bscan(s|ned)?\b|\bas ?builts?\b|\brecord (drawings?|sets?)\b|"
            r"\bmicrofi(che|lm)\b|\baperture cards?\b|\blegacy drawings?\b")
NAME_RULES = {
    "aec": [
        ("change", r"\brfis?\b|\brequest for information\b|\bsubmittals?\b|\bshop (dwgs?|drawings?)\b|"
                   r"\bchange orders?\b|\bco ?# ?\d|\bco \d|\bpcos?\b|\bccds?\b|\basis?\b|\bbulletins?\b|"
                   r"\btransmittals?\b|\bminutes\b|\bfield reports?\b|\bpunch ?lists?\b|\bcorrespondence\b",
         _PDF | _WORD | _XL | _MAIL),
        ("sched", r"\bschedules?\b|\bboq\b|\bbill of quantit|\btake ?offs?\b|\bquantit(y|ies)\b|\bqto\b|"
                  r"\bestimates?\b|\bcost (plans?|reports?|estimates?)\b",
         _PDF | _WORD | _XL),
        ("pdf", _SCAN_RE, _PDF | _TIF),
        ("mep", r"\bmep\b|\bhvac\b|\bmechanical\b|\belectrical\b|\bplumbing\b|\blighting\b|\bphotometrics?\b|"
                r"\benergy\b|\bfire (alarm|protection|sprinklers?)\b|\bsprinklers?\b|\belevators?\b|\blifts?\b|"
                r"\btitle ?24\b|\bcomcheck\b|\bload calcs?\b",
         _PDF | _WORD | _XL),
        ("specs", r"\bspecs?\b|\bspecifications?\b|\bproject manuals?\b|\bcalcs?\b|\bcalculations?\b|"
                  r"\breports?\b|\binspections?\b|\bcode (analysis|review|reports?|study)\b|\bgeotech|"
                  r"\bsoils?\b|\bnarratives?\b|\bbasis of design\b",
         _PDF | _WORD | _XL),
    ],
    "mfg": [
        ("change", r"\becos?\b|\becns?\b|\becrs?\b|\bdcns?\b|\bengineering changes?\b|"
                   r"\bchange (orders?|notices?|requests?)\b|\bmark ?ups?\b|\bred ?lines?\b|"
                   r"\bdesign reviews?\b|\bminutes\b|\bdeviations?\b|\bwaivers?\b",
         _PDF | _WORD | _XL | _MAIL),
        ("scan", _SCAN_RE, _PDF | _TIF),
        ("docs", r"\bspecs?\b|\bspecifications?\b|\bcalcs?\b|\bcalculations?\b|\btest(s|ing)?\b|"
                 r"\binspections?\b|\bwork instructions?\b|\bwi\b|\bprocedures?\b|\bsops?\b|"
                 r"\bfirst article\b|\bfai\b|\bppap\b|\breports?\b|\bmanuals?\b|\bdata ?sheets?\b|"
                 r"\bfmea\b|\bcontrol plans?\b",
         _PDF | _WORD),
    ],
}
_COMPILED_RULES = {p: [(cat, re.compile(rx), exts) for cat, rx, exts in rules]
                   for p, rules in NAME_RULES.items()}
_RULE_EXTS = {p: {cat: exts for cat, _, exts in rules} for p, rules in NAME_RULES.items()}
_NAME_RULE_EXTS = set().union(*(exts for rules in NAME_RULES.values() for _, _, exts in rules))
_NORMALIZE = re.compile(r"[_\-.()\[\]]+")

_EXT_RE = re.compile(r"^[a-z0-9$_~+-]{1,15}$")
IO_REPARSE_TAG_MOUNT_POINT = 0xA0000003  # Windows junction / mounted folder


def normalize_name(name: str) -> str:
    return _NORMALIZE.sub(" ", name.lower())


def match_rules(profile: str, normalized: str) -> tuple:
    return tuple(cat for cat, rx, _ in _COMPILED_RULES[profile] if rx.search(normalized))


def ext_of(name: str) -> str:
    """Lower-case extension without the dot, or NO_EXT.
    Creo-style version numbers are handled: 'bracket.prt.12' -> 'prt'."""
    stem, ext = os.path.splitext(name)
    ext = ext[1:].lower()
    if ext.isdigit():
        inner = os.path.splitext(stem)[1][1:].lower()
        if inner in EXT_INFO:
            return inner
    if not ext or not _EXT_RE.match(ext):
        return NO_EXT
    return ext


def ext_label(ext: str) -> str:
    return ext if ext == NO_EXT else "." + ext


def default_category(profile: str, ext: str) -> str:
    info = EXT_INFO.get(ext)
    return info[profile] if info else "other"


def description_of(ext: str) -> str:
    if ext == NO_EXT:
        return "Files without an extension"
    info = EXT_INFO.get(ext)
    return info["desc"] if info else ""


def classify(profile: str, ext: str, normalized_stem: str | None, folder_hints: tuple) -> str:
    """Category of one file in one taxonomy: name rules first (file name, then folder
    names), else the default for its extension."""
    if ext in _NAME_RULE_EXTS:
        allowed = _RULE_EXTS[profile]
        if normalized_stem is not None:
            for cat in match_rules(profile, normalized_stem):
                if ext in allowed[cat]:
                    return cat
        for cat in folder_hints:
            if ext in allowed[cat]:
                return cat
    return default_category(profile, ext)


def human_size(n: float) -> str:
    """1536 -> '1.5 KB'. Uses 1024 steps, like Windows Explorer."""
    units = ["bytes", "KB", "MB", "GB", "TB", "PB"]
    size = float(n)
    for unit in units:
        if size < 1024 or unit == units[-1]:
            if unit == "bytes":
                return f"{int(size):,} bytes"
            return f"{size:,.1f} {unit}"
        size /= 1024
    return f"{n} bytes"  # unreachable


def mb(n: int) -> str:
    return f"{n / (1024 * 1024):.2f}"


def pct(part: float, whole: float) -> str:
    return f"{(part / whole * 100):.1f}" if whole else "0.0"


def plural(n: int, word: str, many: str | None = None) -> str:
    """plural(1, 'file') -> 'file', plural(2, 'file') -> 'files'."""
    return word if n == 1 else (many or word + "s")


def count(n: int, word: str, many: str | None = None) -> str:
    """count(1, 'file') -> '1 file', count(1200, 'file') -> '1,200 files'."""
    return f"{n:,} {plural(n, word, many)}"


def is_report_item(name: str) -> bool:
    """A report folder or zip made by an earlier run (skipped when scanning)."""
    return name.startswith(REPORT_PREFIX) or bool(_OLD_REPORT_RE.search(name))


def date_str(ts: float | None) -> str:
    if ts is None:
        return ""
    try:
        return dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%d")
    except (OverflowError, OSError, ValueError):
        return ""


# ---------------------------------------------------------------------------
# Scanning
# ---------------------------------------------------------------------------
class FolderStats:
    __slots__ = (
        "rel_path", "name", "depth", "parent", "tree_prefix", "hidden_id", "own_hints", "hints",
        "direct_files", "direct_bytes", "subfolders",
        "files", "bytes", "all_subfolders",
        "ext_files", "ext_bytes", "cat_files", "cat_bytes", "oldest", "newest", "note",
    )

    def __init__(self, rel_path: str, name: str, depth: int, parent: int, tree_prefix: str,
                 hidden_id: str = ""):
        self.rel_path = rel_path
        self.name = name
        self.depth = depth
        self.parent = parent
        self.tree_prefix = tree_prefix  # the "│   ├── " part of the tree view
        # Position in the tree, used instead of the name in --hide-names mode:
        # "" = scanned folder, "1" = first folder inside it, "1.2" = its second subfolder.
        self.hidden_id = hidden_id
        self.own_hints = {p: () for p in PROFILES}  # name-rule matches of this folder's name
        self.hints = {p: () for p in PROFILES}      # own + parent folder matches
        self.direct_files = 0
        self.direct_bytes = 0
        self.subfolders = 0
        # The fields below start as "directly in this folder" and become
        # "including everything below" after roll_up().
        self.files = 0
        self.bytes = 0
        self.all_subfolders = 0
        self.ext_files: Counter = Counter()
        self.ext_bytes: Counter = Counter()
        self.cat_files: Counter = Counter()  # key: (profile, category)
        self.cat_bytes: Counter = Counter()
        self.oldest: float | None = None
        self.newest: float | None = None
        self.note = ""

    @property
    def tree_label(self) -> str:
        return self.tree_prefix + self.name

    @property
    def id_name(self) -> str:
        """'Scanned Folder', 'Folder 1', 'Folder 1.2' ..."""
        return f"Folder {self.hidden_id}" if self.hidden_id else HIDDEN_ROOT

    def label(self, hide: bool) -> str:
        """Tree-view label, with the real name or the ID."""
        return self.tree_prefix + (self.id_name if hide else self.name)

    def shown_name(self, hide: bool) -> str:
        return self.id_name if hide else self.name

    def shown_path(self, hide: bool) -> str:
        if not self.rel_path:
            return "(scanned folder)"
        return self.id_name if hide else self.rel_path


HIDDEN_ROOT = "Scanned Folder"


def hidden_file_id(folder: FolderStats, file_no: int, ext: str) -> str:
    """'Folder 1.2/File 7.dwg' - keeps the real extension, hides the name."""
    suffix = "" if ext == NO_EXT else "." + ext
    return f"{folder.id_name}/File {file_no}{suffix}"


class ScanResult:
    def __init__(self, root: str):
        self.root = root
        self.folders: list[FolderStats] = []       # depth-first, tree order
        # (real relative path, problem, path with names hidden)
        self.problems: list[tuple[str, str, str]] = []
        self.skipped_links = 0
        self.ext_folders: Counter = Counter()      # ext -> folders that directly hold it
        self.ext_cat: Counter = Counter()          # (profile, ext, category) -> files
        self.ext_oldest: dict[str, float] = {}
        self.ext_newest: dict[str, float] = {}
        # min-heap of (size, real relative path, path with names hidden)
        self.largest_files: list[tuple[int, str, str]] = []
        self.seconds = 0.0

    @property
    def total(self) -> FolderStats:
        return self.folders[0]


class Progress:
    def __init__(self, enabled: bool = True):
        self.enabled = enabled and sys.stdout is not None
        self.last = 0.0

    def update(self, folders: int, files: int, size: int, force: bool = False) -> None:
        if not self.enabled:
            return
        now = time.monotonic()
        if not force and now - self.last < 0.5:
            return
        self.last = now
        msg = (f"  Scanned {count(folders, 'folder')}, {count(files, 'file')}, "
               f"{human_size(size)} so far...")
        sys.stdout.write("\r" + msg.ljust(78))
        sys.stdout.flush()

    def done(self) -> None:
        if self.enabled:
            sys.stdout.write("\n")
            sys.stdout.flush()


def _error_text(exc: OSError) -> str:
    """The reason only ('Permission denied'), never the path, so hidden names stay hidden."""
    return exc.strerror or type(exc).__name__


def to_fs_path(path: str) -> str:
    """Absolute path; on Windows add the \\\\?\\ prefix so paths over 260 characters work."""
    path = os.path.abspath(path)
    if os.name == "nt" and not path.startswith("\\\\?\\"):
        if path.startswith("\\\\"):
            return "\\\\?\\UNC\\" + path[2:]
        return "\\\\?\\" + path
    return path


def _is_linked_folder(entry: os.DirEntry) -> bool:
    """True for symlinks and Windows junctions, which are skipped to avoid double counting
    and endless loops. Cloud placeholder folders (OneDrive etc.) are NOT skipped."""
    try:
        if entry.is_symlink():
            return True
        is_junction = getattr(entry, "is_junction", None)  # Python 3.12+
        if is_junction is not None and is_junction():
            return True
        if os.name == "nt":
            st = entry.stat(follow_symlinks=False)
            return getattr(st, "st_reparse_tag", 0) == IO_REPARSE_TAG_MOUNT_POINT
    except OSError:
        return False
    return False


def scan(root: str, skip_names: set[str] | None = None, progress: Progress | None = None,
         keep_largest: int = 25) -> ScanResult:
    """Walk `root` depth-first (alphabetical) and collect per-folder stats.
    `skip_names` are file/folder names ignored at the top level only."""
    skip_names = skip_names or set()
    progress = progress or Progress(enabled=False)
    started = time.monotonic()
    result = ScanResult(os.path.abspath(root))
    root_name = os.path.basename(result.root.rstrip("\\/")) or result.root
    total_files = 0
    total_bytes = 0

    # stack items: (fs_path, rel_path, name, depth, parent_index, tree_prefix, child_prefix, hidden_id)
    stack = [(to_fs_path(root), "", root_name, 0, -1, "", "", "")]
    while stack:
        fs_path, rel, name, depth, parent, tree_prefix, child_prefix, hidden_id = stack.pop()
        folder = FolderStats(rel, name, depth, parent, tree_prefix, hidden_id)
        index = len(result.folders)
        result.folders.append(folder)
        if depth > 0:  # the scanned folder's own name (e.g. a firm name) is not a hint
            norm = normalize_name(name)
            parent_own = result.folders[parent].own_hints
            for p in PROFILES:
                folder.own_hints[p] = match_rules(p, norm)
                folder.hints[p] = folder.own_hints[p] + parent_own[p]

        try:
            with os.scandir(fs_path) as it:
                entries = list(it)
        except OSError as exc:
            folder.note = f"Could not open: {_error_text(exc)}"
            result.problems.append((rel or ".", folder.note, folder.id_name))
            continue

        # Alphabetical (ties broken by exact name) so the same tree always gives the
        # same folder and file IDs.
        entries.sort(key=lambda e: (e.name.lower(), e.name))
        subdirs = []
        file_no = 0
        for entry in entries:
            if depth == 0 and (entry.name in skip_names or is_report_item(entry.name)):
                continue
            rel_child = entry.name if not rel else rel + os.sep + entry.name
            ext = ext_of(entry.name)
            numbered = False
            try:
                if entry.is_dir(follow_symlinks=False):
                    if _is_linked_folder(entry):
                        result.skipped_links += 1
                    else:
                        subdirs.append(entry)
                    continue
                file_no += 1  # numbers every non-folder item: "File 7" in hide-names mode
                numbered = True
                if entry.is_symlink():
                    result.skipped_links += 1
                    continue
                st = entry.stat(follow_symlinks=False)
            except OSError as exc:
                if not numbered:
                    file_no += 1
                result.problems.append((rel_child, f"Could not read: {_error_text(exc)}",
                                        hidden_file_id(folder, file_no, ext)))
                continue

            size = st.st_size
            mtime = st.st_mtime
            folder.direct_files += 1
            folder.direct_bytes += size
            folder.ext_files[ext] += 1
            folder.ext_bytes[ext] += size

            stem = normalize_name(os.path.splitext(entry.name)[0]) if ext in _NAME_RULE_EXTS else None
            for p in PROFILES:
                cat = classify(p, ext, stem, folder.hints[p])
                folder.cat_files[(p, cat)] += 1
                folder.cat_bytes[(p, cat)] += size
                result.ext_cat[(p, ext, cat)] += 1

            if mtime > 0:
                if folder.oldest is None or mtime < folder.oldest:
                    folder.oldest = mtime
                if folder.newest is None or mtime > folder.newest:
                    folder.newest = mtime
                if ext not in result.ext_oldest or mtime < result.ext_oldest[ext]:
                    result.ext_oldest[ext] = mtime
                if ext not in result.ext_newest or mtime > result.ext_newest[ext]:
                    result.ext_newest[ext] = mtime
            if keep_largest:
                item = (size, rel_child, hidden_file_id(folder, file_no, ext))
                if len(result.largest_files) < keep_largest:
                    heapq.heappush(result.largest_files, item)
                elif size > result.largest_files[0][0]:
                    heapq.heapreplace(result.largest_files, item)

        folder.files = folder.direct_files
        folder.bytes = folder.direct_bytes
        folder.subfolders = len(subdirs)
        for ext in folder.ext_files:
            result.ext_folders[ext] += 1
        total_files += folder.direct_files
        total_bytes += folder.direct_bytes
        progress.update(len(result.folders), total_files, total_bytes)

        last = len(subdirs) - 1  # already alphabetical (entries were sorted)
        # Push in reverse so the alphabetically-first child is processed next.
        for i in range(last, -1, -1):
            entry = subdirs[i]
            is_last = i == last
            child_tree_prefix = child_prefix + ("└── " if is_last else "├── ")
            grandchild_prefix = child_prefix + ("    " if is_last else "│   ")
            child_rel = entry.name if not rel else rel + os.sep + entry.name
            child_id = f"{hidden_id}.{i + 1}" if hidden_id else str(i + 1)
            stack.append((entry.path, child_rel, entry.name, depth + 1, index,
                          child_tree_prefix, grandchild_prefix, child_id))

    progress.update(len(result.folders), total_files, total_bytes, force=True)
    progress.done()
    roll_up(result)
    result.seconds = time.monotonic() - started
    return result


def roll_up(result: ScanResult) -> None:
    """Add each folder's totals into its parent. Folders are in depth-first order,
    so walking the list backwards always handles children before parents."""
    folders = result.folders
    for folder in reversed(folders):
        if folder.parent < 0:
            continue
        parent = folders[folder.parent]
        parent.files += folder.files
        parent.bytes += folder.bytes
        parent.all_subfolders += folder.all_subfolders + 1
        parent.ext_files.update(folder.ext_files)
        parent.ext_bytes.update(folder.ext_bytes)
        parent.cat_files.update(folder.cat_files)
        parent.cat_bytes.update(folder.cat_bytes)
        if folder.oldest is not None and (parent.oldest is None or folder.oldest < parent.oldest):
            parent.oldest = folder.oldest
        if folder.newest is not None and (parent.newest is None or folder.newest > parent.newest):
            parent.newest = folder.newest


def detect_profile(result: ScanResult) -> tuple[str, Counter]:
    """Pick the taxonomy that fits: count files whose type is specific to AEC
    (Revit, Navisworks, ETABS ...) vs manufacturing (SolidWorks, G-code, Gerber ...)."""
    votes = Counter()
    for ext, n in result.total.ext_files.items():
        signal = EXT_INFO.get(ext, {}).get("signal")
        if signal:
            votes[signal] += n
    return ("mfg" if votes["mfg"] > votes["aec"] else "aec"), votes


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------
def _open_csv(path: str):
    # utf-8-sig adds a BOM so Excel shows accents and tree lines correctly.
    return open(path, "w", newline="", encoding="utf-8-sig")


def _cat_sort_key(profile: str, ext: str, total: FolderStats):
    return (CAT_ORDER[profile].index(default_category(profile, ext)), -total.ext_files[ext], ext)


def ordered_extensions(result: ScanResult, profile: str) -> list[str]:
    total = result.total
    return sorted(total.ext_files, key=lambda e: _cat_sort_key(profile, e, total))


def write_folder_sizes(result: ScanResult, path: str, profile: str, max_depth: int | None,
                       hide: bool = False) -> int:
    total = result.total
    cats = CATEGORIES[profile]
    header = [
        "Level", "Folder (tree view)", "Total Size", "Total Size (MB)", "% of Total Size",
        "Total Files", "Total Subfolders", "Files Directly In This Folder",
        "Size Directly In This Folder (MB)", "Number of File Types",
    ] + [f"{label} (files)" for _, label, _ in cats] + [
        "BAK Files (earlier DWG saves)", "Oldest File Date", "Newest File Date",
        "Folder Path", "Notes",
    ]
    rows = 0
    with _open_csv(path) as fh:
        w = csv.writer(fh)
        w.writerow(header)
        for f in result.folders:
            if max_depth is not None and f.depth > max_depth:
                continue
            w.writerow([
                f.depth, f.label(hide), human_size(f.bytes), mb(f.bytes), pct(f.bytes, total.bytes),
                f.files, f.all_subfolders, f.direct_files, mb(f.direct_bytes), len(f.ext_files),
            ] + [f.cat_files.get((profile, key), 0) for key, _, _ in cats] + [
                f.ext_files.get("bak", 0), date_str(f.oldest), date_str(f.newest),
                f.shown_path(hide), f.note,
            ])
            rows += 1
    return rows


def category_rows(result: ScanResult, profile: str) -> list[list]:
    total = result.total
    rows = []
    for key, label, included in CATEGORIES[profile]:
        n = total.cat_files.get((profile, key), 0)
        size = total.cat_bytes.get((profile, key), 0)
        rows.append([label, included, n, human_size(size), mb(size), pct(n, total.files),
                     pct(size, total.bytes)])
    bak_n, bak_size = total.ext_files.get("bak", 0), total.ext_bytes.get("bak", 0)
    rows.append(["Number of BAK files", "Earlier DWG saves (.bak) - also counted under Other",
                 bak_n, human_size(bak_size), mb(bak_size), pct(bak_n, total.files),
                 pct(bak_size, total.bytes)])
    rows.append(["Number of files (total)", "Every file found", total.files,
                 human_size(total.bytes), mb(total.bytes), "100.0", "100.0"])
    return rows


def write_category_summary(result: ScanResult, path: str, profile: str) -> None:
    order = [profile] + [p for p in PROFILES if p != profile]
    with _open_csv(path) as fh:
        w = csv.writer(fh)
        w.writerow(["Taxonomy", "Category", "What's Included", "Number of Files", "Total Size",
                    "Total Size (MB)", "% of All Files", "% of Total Size"])
        for p in order:
            name = PROFILE_SHORT[p] + (" (best fit)" if p == profile else "")
            for row in category_rows(result, p):
                w.writerow([name] + row)


def _category_breakdown(result: ScanResult, profile: str, ext: str) -> str:
    counts = Counter({cat: n for (p, e, cat), n in result.ext_cat.items() if p == profile and e == ext})
    if len(counts) == 1:
        return CAT_LABEL[profile][next(iter(counts))]
    return "; ".join(f"{CAT_LABEL[profile][c]} ({n:,})" for c, n in counts.most_common())


def write_type_summary(result: ScanResult, path: str, profile: str) -> int:
    total = result.total
    header = [
        "File Type", "What It Is", "Number of Files", "Total Size", "Total Size (MB)",
        "% of Total Size", "% of All Files", "Folders Containing This Type",
        "AEC Category", "Manufacturing Category", "Oldest File Date", "Newest File Date",
    ]
    exts = ordered_extensions(result, profile)
    with _open_csv(path) as fh:
        w = csv.writer(fh)
        w.writerow(header)
        for ext in exts:
            n = total.ext_files[ext]
            size = total.ext_bytes[ext]
            w.writerow([
                ext_label(ext), description_of(ext), n, human_size(size), mb(size),
                pct(size, total.bytes), pct(n, total.files), result.ext_folders[ext],
                _category_breakdown(result, "aec", ext), _category_breakdown(result, "mfg", ext),
                date_str(result.ext_oldest.get(ext)), date_str(result.ext_newest.get(ext)),
            ])
    return len(exts)


def choose_matrix_columns(result: ScanResult, profile: str, limit: int) -> list[str]:
    """Engineering-native file types first (always), then the most common others, up to `limit`."""
    total = result.total
    exts = ordered_extensions(result, profile)
    generic = GENERIC_CATS[profile]
    native = [e for e in exts if default_category(profile, e) not in generic]
    others = sorted((e for e in exts if default_category(profile, e) in generic),
                    key=lambda e: (-total.ext_files[e], e))
    chosen = native + others[: max(0, limit - len(native))]
    return sorted(chosen, key=lambda e: _cat_sort_key(profile, e, total))


def write_types_by_folder(result: ScanResult, path: str, profile: str, max_depth: int | None,
                          limit: int, hide: bool = False) -> int:
    cols = choose_matrix_columns(result, profile, limit)
    col_set = set(cols)
    header = ["Level", "Folder (tree view)", "Total Files"] + [ext_label(e) for e in cols] + [
        "All Other Types", "Folder Path"]
    with _open_csv(path) as fh:
        w = csv.writer(fh)
        w.writerow(header)
        for f in result.folders:
            if max_depth is not None and f.depth > max_depth:
                continue
            other = sum(n for e, n in f.ext_files.items() if e not in col_set)
            w.writerow([f.depth, f.label(hide), f.files] + [f.ext_files.get(e, 0) for e in cols] +
                       [other, f.shown_path(hide)])
    return len(cols)


def write_problems(result: ScanResult, path: str, hide: bool = False) -> None:
    with _open_csv(path) as fh:
        w = csv.writer(fh)
        w.writerow(["Path", "Problem"])
        for real, problem, hidden in result.problems:
            w.writerow([hidden if hide else real, problem])


def write_name_key(result: ScanResult, path: str) -> int:
    """PRIVATE file mapping every ID used in the reports back to the real name and path."""
    rows = []
    for f in result.folders:
        real_path = os.path.join(result.root, f.rel_path) if f.rel_path else result.root
        rows.append([f.id_name, f.name, real_path])
    folder_ids = {f.id_name for f in result.folders}
    listed = {}  # files shown individually (largest files, problems): ID -> real relative path
    for _, real, hidden in result.largest_files:
        listed[hidden] = real
    for real, _, hidden in result.problems:
        if hidden not in folder_ids:  # unreadable folders are already in the list above
            listed[hidden] = real
    for hidden in sorted(listed):
        real = listed[hidden]
        rows.append([hidden, os.path.basename(real), os.path.join(result.root, real)])
    with _open_csv(path) as fh:
        w = csv.writer(fh)
        w.writerow(["ID", "Real Name", "Real Path"])
        w.writerows(rows)
    return len(rows)


def build_summary(result: ScanResult, report_dir: str, profile: str, votes: Counter,
                  auto: bool, hide: bool = False) -> str:
    total = result.total
    lines = []
    add = lines.append
    add(f"{BRAND_NAME.upper()} - SUMMARY")
    add("=" * 72)
    add(f"Scanned folder : {HIDDEN_ROOT + ' (name hidden)' if hide else result.root}")
    add(f"Scanned on     : {dt.datetime.now().strftime('%Y-%m-%d %H:%M')}")
    add(f"Time taken     : {result.seconds:,.1f} seconds")
    add("")
    add(f"Number of files (total)       : {total.files:,}")
    add(f"Total size                    : {human_size(total.bytes)}  ({total.bytes:,} bytes)")
    add(f"Total subfolders              : {total.all_subfolders:,}")
    add(f"Number of BAK files           : {total.ext_files.get('bak', 0):,}  (earlier DWG saves)")
    add(f"Different file types          : {len(total.ext_files):,}")
    if total.oldest is not None:
        add(f"File dates (last modified)    : {date_str(total.oldest)} to {date_str(total.newest)}")
    how = "auto-detected" if auto else "chosen with --profile"
    add(f"Best-fit taxonomy ({how}): {PROFILE_NAMES[profile]}")
    add(f"  (AEC-specific files: {votes['aec']:,}   manufacturing-specific files: {votes['mfg']:,})")
    add("")

    for p in [profile] + [x for x in PROFILES if x != profile]:
        add(f"FILES BY CATEGORY - {PROFILE_NAMES[p].upper()}")
        add("-" * 72)
        for row in category_rows(result, p)[:-2]:
            label, _, n, size_h = row[0], row[1], row[2], row[3]
            add(f"  {label:<36} {n:>12,} {plural(n, 'file'):<5}   {size_h:>12}")
        add("")

    add("TOP 25 FILE TYPES (by number of files)")
    add("-" * 72)
    for ext in sorted(total.ext_files, key=lambda e: (-total.ext_files[e], e))[:25]:
        n = total.ext_files[ext]
        add(f"  {ext_label(ext):<16} {n:>12,} {plural(n, 'file'):<5}   "
            f"{human_size(total.ext_bytes[ext]):>12}   {description_of(ext)}")
    add("")

    level1 = [f for f in result.folders if f.depth == 1]
    if level1:
        add("LARGEST FOLDERS DIRECTLY INSIDE THE SCANNED FOLDER")
        add("-" * 72)
        for f in sorted(level1, key=lambda f: -f.bytes)[:15]:
            add(f"  {human_size(f.bytes):>12}  {pct(f.bytes, total.bytes):>5}%  "
                f"{f.files:>10,} {plural(f.files, 'file'):<5}   {f.shown_name(hide)}")
        add("")

    if result.largest_files:
        add("LARGEST INDIVIDUAL FILES")
        add("-" * 72)
        for size, rel, hidden in sorted(result.largest_files, reverse=True)[:15]:
            add(f"  {human_size(size):>12}   {hidden if hide else rel}")
        add("")

    add("NOTES")
    add("-" * 72)
    if hide:
        add("* Names hidden: folder and file names replaced with IDs (e.g. 'Folder 1.2',")
        add("  'Folder 1.2/File 7.dwg'). Counts, sizes, dates and file types are real.")
    add("* Folder totals include everything inside their subfolders.")
    add("* CAD, BIM, structural, MEP, CAM, electronics and simulation files are")
    add("  classified by file type, which is exact.")
    add("* PDFs, Word, Excel, emails and TIFFs are sorted into RFIs, specs, schedules,")
    add("  change records, scans etc. by their FILE AND FOLDER NAMES (e.g. 'RFI-012.pdf',")
    add("  a 'Submittals' folder). File contents are never opened, so treat those")
    add("  document categories as good estimates, not exact counts.")
    add("* SDS/2 and Tekla keep models as folders of many files; their exchange files")
    add("  (.kss, .db1) are counted, but a model may appear as several files.")
    add("* Sizes are actual file sizes. Windows' 'Size on disk' can be slightly larger.")
    if result.skipped_links:
        n = result.skipped_links
        add(f"* {count(n, 'shortcut/link', 'shortcuts/links')} to other locations "
            f"{plural(n, 'was', 'were')} skipped so")
        add("  nothing is counted twice.")
    if result.problems:
        n = len(result.problems)
        add(f"* {count(n, 'item')} could not be read (usually no permission).")
        add("  See 'Problems.csv'. Totals above do not include them.")
    else:
        add("* Everything was read successfully.")
    add("")
    add(f"Report folder: {os.path.basename(report_dir) if hide else report_dir}")
    add(f"{BRAND_NAME} v{TOOL_VERSION}")
    return "\n".join(lines) + "\n"


def make_report_dir(scan_root: str, out_parent: str | None) -> str:
    stamp = dt.datetime.now().strftime("%Y-%m-%d %H%M")
    name = f"{REPORT_PREFIX} - {stamp}"
    candidates = [out_parent] if out_parent else [
        scan_root,
        os.path.join(os.path.expanduser("~"), "Desktop"),
        os.path.expanduser("~"),
    ]
    last_error = None
    for parent in candidates:
        target = os.path.join(parent, name)
        n = 2
        while os.path.exists(target):
            target = os.path.join(parent, f"{name} ({n})")
            n += 1
        try:
            os.makedirs(target)
            return target
        except OSError as exc:
            last_error = exc
    raise OSError(f"Could not create a report folder anywhere: {last_error}")


def make_zip(report_dir: str, files: list) -> str:
    """Zip the given report files into '<report folder name>.zip' next to the report folder.
    The files sit inside a folder of the same name in the zip."""
    base = os.path.basename(report_dir.rstrip("\\/"))
    zip_path = os.path.join(os.path.dirname(report_dir.rstrip("\\/")), base + ".zip")
    try:
        import zlib  # noqa: F401  (compression needs it; it is almost always there)
        compression = zipfile.ZIP_DEFLATED
    except ImportError:
        compression = zipfile.ZIP_STORED
    try:
        with zipfile.ZipFile(zip_path, "w", compression) as zf:
            for path in files:
                zf.write(path, arcname=base + "/" + os.path.basename(path))
    except Exception:
        try:
            os.remove(zip_path)  # don't leave half a zip behind
        except OSError:
            pass
        raise
    return zip_path


def write_reports(result: ScanResult, report_dir: str, max_depth: int | None = None,
                  type_columns: int = 40, profile: str = "auto",
                  hide_names: bool = False, make_zip_file: bool = True) -> dict:
    """Write every report into report_dir, then zip them. Returns the paths written
    (keys: folders, categories, types, matrix, summary, problems?, key?, zip) plus
    'profile' (the taxonomy used) and 'zip_error' (why the zip failed, or "")."""
    detected, votes = detect_profile(result)
    chosen = detected if profile == "auto" else profile
    hide = hide_names
    paths = {
        "folders": os.path.join(report_dir, "1 - Folder Sizes.csv"),
        "categories": os.path.join(report_dir, "2 - Category Summary.csv"),
        "types": os.path.join(report_dir, "3 - File Types Summary.csv"),
        "matrix": os.path.join(report_dir, "4 - File Types by Folder.csv"),
        "summary": os.path.join(report_dir, "Summary.txt"),
    }
    write_folder_sizes(result, paths["folders"], chosen, max_depth, hide)
    write_category_summary(result, paths["categories"], chosen)
    write_type_summary(result, paths["types"], chosen)
    write_types_by_folder(result, paths["matrix"], chosen, max_depth, type_columns, hide)
    if result.problems:
        paths["problems"] = os.path.join(report_dir, "Problems.csv")
        write_problems(result, paths["problems"], hide)
    summary = build_summary(result, report_dir, chosen, votes, profile == "auto", hide)
    with open(paths["summary"], "w", encoding="utf-8-sig") as fh:
        fh.write(summary)
    shareable = [paths[k] for k in ("folders", "categories", "types", "matrix", "summary",
                                    "problems") if k in paths]
    if hide:
        paths["key"] = os.path.join(report_dir, NAME_KEY_FILE)
        write_name_key(result, paths["key"])
    paths["profile"] = chosen
    paths["zip"] = ""
    paths["zip_error"] = ""
    if make_zip_file:
        try:
            paths["zip"] = make_zip(report_dir, shareable)  # never includes the name key
        except Exception as exc:
            paths["zip_error"] = str(exc) if not hide else type(exc).__name__
    return paths


# ---------------------------------------------------------------------------
# Command line / double-click entry point
# ---------------------------------------------------------------------------
def tool_dir() -> str:
    if getattr(sys, "frozen", False):  # packaged .exe / Mac app
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def open_in_file_browser(path: str) -> None:
    try:
        if os.name == "nt":
            os.startfile(path)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
    except Exception:
        pass


def reveal_in_file_browser(path: str) -> None:
    """Open the folder that contains `path`, with the file selected where the OS allows."""
    try:
        if os.name == "nt":
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", path])
        else:
            open_in_file_browser(os.path.dirname(path))
    except Exception:
        open_in_file_browser(os.path.dirname(path))


def own_file_names() -> set:
    """The tool's own files, including this script / app under whatever name it was given."""
    names = set(TOOL_FILE_NAMES)
    names.add(os.path.basename(os.path.abspath(__file__)))
    if getattr(sys, "frozen", False):
        names.add(os.path.basename(sys.executable))
    launcher = os.environ.get(LAUNCHER_ENV, "")
    if launcher:
        names.add(os.path.basename(launcher))
    return names


def launched_as_hide_names() -> bool:
    """True when the launcher or packaged app was named with "Hide Names" (any case,
    also "hide-names" / "hide_names"), e.g. "FolderInventory - Hide Names.exe"."""
    names = [os.environ.get(LAUNCHER_ENV, "")]
    if sys.argv and sys.argv[0]:
        names.append(sys.argv[0])
    if getattr(sys, "frozen", False):
        names.append(sys.executable)
    return any(_HIDE_NAMES_RE.search(os.path.basename(n)) for n in names if n)


def folder_has_content(path: str, own_files: set) -> bool:
    """False when the folder holds nothing but the tool itself (plus old reports and
    files the operating system leaves around), i.e. there is nothing worth scanning."""
    try:
        with os.scandir(path) as it:
            for entry in it:
                name = entry.name
                if (name in own_files or is_report_item(name) or name.lower() in OS_CLUTTER
                        or name.startswith(".")):
                    continue
                return True
    except OSError:
        return True  # can't tell: behave as before and scan it
    return False


def choose_folder() -> tuple:
    """Show a "Choose a folder to scan" window. Returns (folder, reason) where folder is
    "" when nothing was chosen and reason is "cancelled" or "no-window"."""
    try:
        import tkinter
        from tkinter import filedialog
    except Exception:
        return "", "no-window"
    try:
        window = tkinter.Tk()
        window.withdraw()
        try:
            window.attributes("-topmost", True)  # don't open behind the console window
        except Exception:
            pass
        folder = filedialog.askdirectory(title="Choose a folder to scan", mustexist=True,
                                         parent=window)
        window.destroy()
    except Exception:
        return "", "no-window"
    if not folder:
        return "", "cancelled"
    return os.path.abspath(folder), ""


def _make_console_safe() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")  # type: ignore[union-attr]
        except Exception:
            pass


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="folder_inventory",
        description=f"{BRAND_NAME}: inventory a folder and all its subfolders: sizes, file counts and file types.",
    )
    p.add_argument("folder", nargs="?",
                   help="Folder to scan. Default: the folder this tool is sitting in.")
    p.add_argument("--out", help="Where to put the report folder. Default: inside the scanned "
                                 "folder (or your Desktop if that is read-only).")
    p.add_argument("--profile", choices=["auto", "aec", "mfg"], default="auto",
                   help="Category set for the folder reports: aec (architecture/structural/MEP), "
                        "mfg (manufacturing) or auto (default: picked from the files found). "
                        "Both are always in '2 - Category Summary.csv'.")
    p.add_argument("--max-depth", type=int, default=None,
                   help="Only LIST folders down to this level (0 = scanned folder). "
                        "Totals still include everything.")
    p.add_argument("--type-columns", type=int, default=40,
                   help="Max file-type columns in '4 - File Types by Folder.csv' (default 40). "
                        "Engineering file types are always included.")
    p.add_argument("--hide-names", action="store_true",
                   help="Replace every folder and file name in the reports with an ID "
                        "('Folder 1.2', 'Folder 1.2/File 7.dwg'). A private key file maps IDs "
                        "back to names; it is never put in the zip. Also switched on when the "
                        "launcher or app file name contains 'Hide Names'.")
    p.add_argument("--no-open", action="store_true",
                   help="Don't open the folder holding the report at the end.")
    p.add_argument("--pause", action="store_true",
                   help="Wait for Enter before closing (on by default for the packaged app).")
    p.add_argument("--quiet", action="store_true", help="No progress output.")
    p.add_argument("--version", action="version", version=f"%(prog)s {TOOL_VERSION}")
    return p.parse_args(argv)


def _pause(enabled: bool) -> None:
    if enabled:
        try:
            input("\nPress Enter to close this window...")
        except (EOFError, KeyboardInterrupt):
            pass


def _problem_text(exc: BaseException, hide: bool) -> str:
    if hide:  # error messages can contain paths
        return (exc.strerror if isinstance(exc, OSError) and exc.strerror else type(exc).__name__)
    return str(exc)


def main(argv: list[str] | None = None) -> int:
    _make_console_safe()
    args = parse_args(argv)
    pause = args.pause or getattr(sys, "frozen", False)
    hide = args.hide_names or HIDE_NAMES_DEFAULT or launched_as_hide_names()
    here = tool_dir()
    own_files = own_file_names()

    if args.folder:
        root = os.path.abspath(args.folder.strip().strip('"'))
    elif folder_has_content(here, own_files):
        root = here  # dropped into a folder: scan that folder, as always
    else:
        # The tool is on its own (e.g. a freshly downloaded app): ask which folder to scan.
        chosen, why = choose_folder()
        if not chosen:
            print()
            if why == "cancelled":
                print("  No folder was chosen, so nothing was scanned.")
            else:
                print("  Nothing to scan here: this folder only holds the tool itself.")
            print("  To scan a folder, copy the tool into that folder and double-click it again")
            print("  (on Windows you can also drag the folder onto the launcher).")
            _pause(pause)
            return 0
        root = chosen

    if not os.path.isdir(root):
        print("\nThat is not a folder I can open" + ("." if hide else f":\n  {root}"))
        _pause(pause)
        return 2

    skip = own_files if os.path.normcase(root) == os.path.normcase(here) else set()
    if not args.quiet:
        print()
        print(f"  {BRAND_NAME.upper()}")
        print("  " + "-" * 40)
        print(f"  Scanning: {HIDDEN_ROOT + ' (names hidden)' if hide else root}")
        print("  (Read-only: nothing is opened, changed or moved.)")
        print()

    try:
        result = scan(root, skip, Progress(enabled=not args.quiet))
        report_dir = make_report_dir(root, args.out)
        paths = write_reports(result, report_dir, args.max_depth, args.type_columns, args.profile,
                              hide_names=hide)
    except KeyboardInterrupt:
        print("\n\nStopped. No report was written.")
        _pause(pause)
        return 130
    except Exception as exc:  # keep the window readable for non-technical users
        print(f"\n\nSomething went wrong: {_problem_text(exc, hide)}")
        _pause(pause)
        return 1

    zip_path = paths["zip"]
    if not args.quiet:
        total = result.total
        print()
        print(f"  Done in {result.seconds:,.1f} seconds.")
        print(f"  Total size : {human_size(total.bytes)}")
        print(f"  Files      : {total.files:,}")
        print(f"  Subfolders : {total.all_subfolders:,}")
        print(f"  File types : {len(total.ext_files):,}")
        print(f"  Categories : {PROFILE_NAMES[paths['profile']]}")
        if hide:
            print("  Names      : hidden (folders and files are shown as IDs)")
        if result.problems:
            print(f"  Could not read {count(len(result.problems), 'item')} (see Problems.csv)")
        print()
        print("  Your report is in:")
        print(f"  {os.path.basename(report_dir) if hide else report_dir}")
        for key in ("folders", "categories", "types", "matrix", "summary"):
            print(f"    - {os.path.basename(paths[key])}")
        if hide:
            print()
            print("  Name key saved separately — do not send it.")
            print(f"    ({NAME_KEY_FILE}, in the report folder. It turns the IDs back into")
            print("     real names, so keep it for yourself.)")
        print()
        if zip_path:
            shown_zip = os.path.basename(zip_path) if hide else zip_path
            if SEND_TO:
                print(f"  Done! Please send this file to {SEND_TO}: {shown_zip}")
            else:
                print(f"  Zipped report (ready to send): {shown_zip}")
        else:
            print(f"  The report could not be zipped ({paths['zip_error']}).")
            print("  You can send the files in the report folder instead.")
        print()
    if not args.no_open:
        if zip_path:
            reveal_in_file_browser(zip_path)
        else:
            open_in_file_browser(report_dir)
    _pause(pause)
    return 0


if __name__ == "__main__":
    sys.exit(main())
