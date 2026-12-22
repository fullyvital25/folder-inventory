"""Tests for folder_inventory.py.  Run:  python3 -m unittest discover tests"""
import csv
import io
import os
import shutil
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import folder_inventory as fi  # noqa: E402


def write(path, size):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(b"x" * size)


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = os.path.join(self.tmp, "Firm")
        write(os.path.join(self.root, "A", "plan.dwg"), 100)
        write(os.path.join(self.root, "A", "plan2.DWG"), 50)
        write(os.path.join(self.root, "A", "Sub", "model.rvt"), 1000)
        write(os.path.join(self.root, "A", "Sub", "set.pdf"), 10)
        write(os.path.join(self.root, "B", "notes"), 5)
        write(os.path.join(self.root, "B", "weird.v2 final"), 7)
        write(os.path.join(self.root, "top.pdf"), 3)
        os.makedirs(os.path.join(self.root, "Empty"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_totals_roll_up(self):
        r = fi.scan(self.root)
        root = r.folders[0]
        self.assertEqual(root.files, 7)
        self.assertEqual(root.bytes, 100 + 50 + 1000 + 10 + 5 + 7 + 3)
        self.assertEqual(root.all_subfolders, 4)  # A, A/Sub, B, Empty
        a = next(f for f in r.folders if f.rel_path == "A")
        self.assertEqual(a.files, 4)
        self.assertEqual(a.direct_files, 2)
        self.assertEqual(a.bytes, 1160)

    def test_extensions(self):
        r = fi.scan(self.root)
        ext = r.folders[0].ext_files
        self.assertEqual(ext["dwg"], 2)          # case-insensitive
        self.assertEqual(ext["rvt"], 1)
        self.assertEqual(ext["pdf"], 2)
        self.assertEqual(ext[fi.NO_EXT], 2)      # "notes" and "weird.v2 final"
        self.assertEqual(fi.default_category("aec", "dwg"), "cad2d")
        self.assertEqual(fi.default_category("aec", "rvt"), "bim")
        self.assertEqual(fi.default_category("mfg", "sldprt"), "cad3d")
        self.assertEqual(fi.default_category("aec", "xyz123"), "other")

    def test_tree_order_and_labels(self):
        r = fi.scan(self.root)
        self.assertEqual([f.rel_path for f in r.folders],
                         ["", "A", os.path.join("A", "Sub"), "B", "Empty"])
        labels = [f.tree_label for f in r.folders]
        self.assertTrue(labels[1].startswith("├── "))
        self.assertTrue(labels[4].startswith("└── "))
        self.assertIn("└── Sub", labels[2])

    def test_skips_tool_files_and_old_reports(self):
        write(os.path.join(self.root, "folder_inventory.py"), 999)
        write(os.path.join(self.root, fi.REPORT_PREFIX + " - 2026-01-01 0000", "x.csv"), 999)
        r = fi.scan(self.root, fi.TOOL_FILE_NAMES)
        self.assertEqual(r.folders[0].files, 7)

    @unittest.skipIf(os.name == "nt", "symlinks need admin on Windows")
    def test_symlink_loop_not_followed(self):
        os.symlink(self.root, os.path.join(self.root, "A", "loop"))
        r = fi.scan(self.root)
        self.assertEqual(r.folders[0].files, 7)
        self.assertEqual(r.skipped_links, 1)

    def test_reports_written(self):
        r = fi.scan(self.root)
        out = fi.make_report_dir(self.root, self.tmp)
        paths = fi.write_reports(r, out)
        rows = read_csv(paths["folders"])
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[0]["Total Files"], "7")
        self.assertEqual(rows[0]["2D CAD Drawings (files)"], "2")
        self.assertEqual(rows[0]["BIM and 3D Models (files)"], "1")
        cats = read_csv(paths["categories"])
        self.assertEqual({r["Taxonomy"] for r in cats}, {"AEC (best fit)", "Manufacturing"})
        types = {row["File Type"]: row for row in read_csv(paths["types"])}
        self.assertEqual(types[".dwg"]["Number of Files"], "2")
        self.assertEqual(types[".pdf"]["Folders Containing This Type"], "2")
        matrix = read_csv(paths["matrix"])
        self.assertEqual(matrix[1][".rvt"], "1")
        with open(paths["summary"], encoding="utf-8-sig") as fh:
            self.assertIn("Number of files (total)       : 7", fh.read())

    def test_max_depth_limits_rows_not_totals(self):
        r = fi.scan(self.root)
        out = fi.make_report_dir(self.root, self.tmp)
        paths = fi.write_reports(r, out, max_depth=1)
        rows = read_csv(paths["folders"])
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0]["Total Files"], "7")

    def test_main_end_to_end(self):
        code = fi.main([self.root, "--out", self.tmp, "--no-open", "--quiet"])
        self.assertEqual(code, 0)
        reports = sorted(d for d in os.listdir(self.tmp) if d.startswith(fi.REPORT_PREFIX))
        self.assertEqual(len(reports), 2)  # the report folder and its zip
        self.assertEqual(reports[1], reports[0] + ".zip")

    def test_bad_folder(self):
        self.assertEqual(fi.main([os.path.join(self.tmp, "nope"), "--quiet", "--no-open"]), 2)

    def test_human_size(self):
        self.assertEqual(fi.human_size(512), "512 bytes")
        self.assertEqual(fi.human_size(1536), "1.5 KB")
        self.assertEqual(fi.human_size(5 * 1024 ** 3), "5.0 GB")


class ClassificationTests(unittest.TestCase):
    def cat(self, profile, filename, folder="", parent=""):
        ext = fi.ext_of(filename)
        stem = fi.normalize_name(os.path.splitext(filename)[0]) if ext in fi._NAME_RULE_EXTS else None
        hints = fi.match_rules(profile, fi.normalize_name(folder)) + fi.match_rules(profile, fi.normalize_name(parent))
        return fi.classify(profile, ext, stem, hints)

    def test_every_table_category_is_valid(self):
        for ext, info in fi.EXT_INFO.items():
            self.assertIn(info["aec"], fi.CAT_LABEL["aec"], ext)
            self.assertIn(info["mfg"], fi.CAT_LABEL["mfg"], ext)

    def test_native_formats(self):
        cases = {
            ("aec", "Tower.edb"): "struct", ("aec", "Frame.std"): "struct",
            ("aec", "Model.nwd"): "coord", ("aec", "Check.smc"): "coord",
            ("aec", "Bldg.idf"): "mep", ("aec", "Site.e57"): "media",
            ("mfg", "Bracket.SLDPRT"): "cad3d", ("mfg", "Bracket.slddrw"): "cad2d",
            ("mfg", "Housing.CATPart"): "cad3d", ("mfg", "Op10.nc"): "cam",
            ("mfg", "Board.kicad_pcb"): "elec", ("mfg", "Board.GTL"): "elec",
            ("mfg", "Beam.odb"): "sim", ("mfg", "Part.x_t"): "neutral",
            ("mfg", "bracket.prt.12"): "cad3d",
        }
        for (profile, name), expected in cases.items():
            self.assertEqual(self.cat(profile, name), expected, name)

    def test_document_rules_aec(self):
        self.assertEqual(self.cat("aec", "RFI-012 Door Hardware.pdf"), "change")
        self.assertEqual(self.cat("aec", "A-101.pdf", "Submittals"), "change")
        self.assertEqual(self.cat("aec", "Door Schedule.xlsx"), "sched")
        self.assertEqual(self.cat("aec", "Budget.xlsx"), "sched")          # Excel default
        self.assertEqual(self.cat("aec", "Structural Calcs.pdf"), "specs")
        self.assertEqual(self.cat("aec", "Section 08 71 00.docx", "Specifications"), "specs")
        self.assertEqual(self.cat("aec", "Title 24 Lighting.pdf"), "mep")
        self.assertEqual(self.cat("aec", "Sheet 3.tif", "As-Builts"), "pdf")
        self.assertEqual(self.cat("aec", "Lobby.tif"), "media")
        self.assertEqual(self.cat("aec", "CD Set.pdf"), "pdf")
        self.assertEqual(self.cat("aec", "RE: question.msg"), "change")
        self.assertEqual(self.cat("aec", "CO2 sensor.pdf"), "pdf")         # not a change order
        self.assertEqual(self.cat("aec", "CO-03.pdf"), "change")

    def test_document_rules_mfg(self):
        self.assertEqual(self.cat("mfg", "ECO-1043.pdf"), "change")
        self.assertEqual(self.cat("mfg", "Bracket Rev B.pdf"), "pdf")
        self.assertEqual(self.cat("mfg", "Bracket.pdf", "Scans"), "scan")
        self.assertEqual(self.cat("mfg", "Leak Test Report.pdf"), "docs")
        self.assertEqual(self.cat("mfg", "WI-22 Assembly.docx"), "docs")
        self.assertEqual(self.cat("mfg", "BOM.xlsx"), "sheet")
        self.assertEqual(self.cat("mfg", "ECN log.xlsx"), "change")

    def test_profile_detection(self):
        tmp = tempfile.mkdtemp()
        try:
            for n in ("a.sldprt", "b.sldasm", "c.slddrw", "x.dwg", "y.pdf"):
                write(os.path.join(tmp, n), 1)
            r = fi.scan(tmp)
            self.assertEqual(fi.detect_profile(r)[0], "mfg")
            self.assertEqual(r.total.cat_files[("mfg", "cad3d")], 2)
            write(os.path.join(tmp, "d", "m.rvt"), 1)
            for i in range(4):
                write(os.path.join(tmp, "d", f"f{i}.rfa"), 1)
            self.assertEqual(fi.detect_profile(fi.scan(tmp))[0], "aec")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_bak_counted(self):
        tmp = tempfile.mkdtemp()
        try:
            write(os.path.join(tmp, "A-101.dwg"), 1)
            write(os.path.join(tmp, "A-101.bak"), 1)
            r = fi.scan(tmp)
            out = fi.make_report_dir(tmp, tmp)
            paths = fi.write_reports(r, out)
            rows = read_csv(paths["folders"])
            self.assertEqual(rows[0]["BAK Files (earlier DWG saves)"], "1")
            cats = {row["Category"]: row for row in read_csv(paths["categories"])
                    if row["Taxonomy"].startswith("AEC")}
            self.assertEqual(cats["Number of BAK files"]["Number of Files"], "1")
            self.assertEqual(cats["Number of files (total)"]["Number of Files"], "2")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)



# Names that must never appear in a --hide-names report.
SECRET_NAMES = ["AcmeClientRoot", "Riverside Library", "Secret Tower", "Basement Plans",
                "Zebra Annex", "ownerdrawing", "towermodel", "leakyspec", "hugescan"]


def zip_texts(zip_path):
    with zipfile.ZipFile(zip_path) as zf:
        return {n: zf.read(n).decode("utf-8-sig") for n in zf.namelist()}


class HideNamesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = os.path.join(self.tmp, "AcmeClientRoot")
        write(os.path.join(self.root, "Riverside Library", "Basement Plans", "ownerdrawing.dwg"), 300)
        write(os.path.join(self.root, "Riverside Library", "leakyspec.pdf"), 20)
        write(os.path.join(self.root, "Secret Tower", "towermodel.rvt"), 900)
        write(os.path.join(self.root, "Zebra Annex", "hugescan.tif"), 50)
        write(os.path.join(self.root, "top.bak"), 1)
        self.out = os.path.join(self.tmp, "out")
        os.makedirs(self.out)
        self.env = mock.patch.dict(os.environ, {fi.LAUNCHER_ENV: ""})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_main(self, *extra):
        code = fi.main([self.root, "--out", self.out, "--no-open", "--quiet"] + list(extra))
        self.assertEqual(code, 0)
        items = sorted(os.listdir(self.out))
        report_dir = os.path.join(self.out, next(i for i in items if not i.endswith(".zip")))
        zips = [os.path.join(self.out, i) for i in items if i.endswith(".zip")]
        self.assertEqual(len(zips), 1)
        return report_dir, zips[0]

    def test_names_visible_by_default(self):
        report_dir, zip_path = self.run_main()
        everything = "\n".join(zip_texts(zip_path).values())
        for name in ("Riverside Library", "Secret Tower", "Basement Plans", "towermodel.rvt"):
            self.assertIn(name, everything)
        self.assertFalse(os.path.exists(os.path.join(report_dir, fi.NAME_KEY_FILE)))

    def test_hide_names_hides_every_name_everywhere(self):
        # An unreadable file and folder too, so Problems.csv is written and checked.
        noread_dir = os.path.join(self.root, "Riverside Library", "Secret Locked")
        os.makedirs(noread_dir)
        real_scandir = os.scandir

        def fake_scandir(path):
            if os.path.basename(str(path)) == "Secret Locked":
                raise PermissionError(13, "Permission denied", str(path))
            return real_scandir(path)

        with mock.patch.object(fi.os, "scandir", fake_scandir):
            report_dir, zip_path = self.run_main("--hide-names")
        texts = zip_texts(zip_path)
        self.assertTrue(any(n.endswith("Problems.csv") for n in texts))
        for name, text in texts.items():
            for secret in SECRET_NAMES + ["Secret Locked", self.tmp]:
                self.assertNotIn(secret, text, f"{secret!r} leaked into {name}")
                self.assertNotIn(secret, name)
        folders = read_csv(os.path.join(report_dir, "1 - Folder Sizes.csv"))
        self.assertEqual(folders[0]["Folder (tree view)"], "Scanned Folder")
        self.assertEqual([r["Folder Path"] for r in folders[1:]],
                         ["Folder 1", "Folder 1.1", "Folder 1.2", "Folder 2", "Folder 3"])
        self.assertTrue(folders[2]["Folder (tree view)"].endswith("Folder 1.1"))
        summary = next(t for n, t in texts.items() if n.endswith("Summary.txt"))
        self.assertIn("Folder 2/File 1.rvt", summary)  # largest file, real extension kept
        self.assertIn("Names hidden: folder and file names replaced with IDs", summary)
        self.assertIn(".rvt", texts[next(n for n in texts if "3 - File Types" in n)])

    def test_name_key_written_but_not_zipped(self):
        report_dir, zip_path = self.run_main("--hide-names")
        key_path = os.path.join(report_dir, fi.NAME_KEY_FILE)
        self.assertTrue(os.path.exists(key_path))
        key = {r["ID"]: r for r in read_csv(key_path)}
        self.assertEqual(key["Folder 1"]["Real Name"], "Riverside Library")
        self.assertEqual(key["Folder 1.1"]["Real Name"], "Basement Plans")
        self.assertEqual(key["Scanned Folder"]["Real Path"], self.root)
        self.assertEqual(key["Folder 2/File 1.rvt"]["Real Name"], "towermodel.rvt")
        with zipfile.ZipFile(zip_path) as zf:
            self.assertFalse(any("Name Key" in n or "PRIVATE" in n for n in zf.namelist()))

    def test_same_tree_same_ids(self):
        first, _ = self.run_main("--hide-names")
        shutil.rmtree(self.out)
        os.makedirs(self.out)
        second, _ = self.run_main("--hide-names")
        for name in ("1 - Folder Sizes.csv", "4 - File Types by Folder.csv", fi.NAME_KEY_FILE):
            self.assertEqual(read_csv(os.path.join(first, name)),
                             read_csv(os.path.join(second, name)), name)

    def test_launcher_name_turns_it_on(self):
        for launcher in ("Run Folder Inventory - Hide Names - Windows.bat",
                         "FolderInventory - Hide Names.exe", "folderinventory_hide-names",
                         "HIDE_NAMES.command"):
            with mock.patch.dict(os.environ, {fi.LAUNCHER_ENV: launcher}):
                self.assertTrue(fi.launched_as_hide_names(), launcher)
        for launcher in ("Run Folder Inventory - Windows.bat", "FolderInventory.exe", ""):
            with mock.patch.dict(os.environ, {fi.LAUNCHER_ENV: launcher}):
                self.assertFalse(fi.launched_as_hide_names(), launcher)
        with mock.patch.object(fi.sys, "frozen", True, create=True), \
                mock.patch.object(fi.sys, "executable", r"C:\Tools\FolderInventory - Hide Names.exe"):
            self.assertTrue(fi.launched_as_hide_names())
        with mock.patch.dict(os.environ, {fi.LAUNCHER_ENV: "Run Folder Inventory - Hide Names - Mac.command"}):
            report_dir, _ = self.run_main()  # no --hide-names flag
        self.assertTrue(os.path.exists(os.path.join(report_dir, fi.NAME_KEY_FILE)))
        folders = read_csv(os.path.join(report_dir, "1 - Folder Sizes.csv"))
        self.assertEqual(folders[1]["Folder Path"], "Folder 1")

    def test_zip_contents(self):
        report_dir, zip_path = self.run_main()
        self.assertEqual(zip_path, report_dir + ".zip")
        base = os.path.basename(report_dir)
        with zipfile.ZipFile(zip_path) as zf:
            self.assertEqual(sorted(zf.namelist()), sorted(base + "/" + n for n in (
                "1 - Folder Sizes.csv", "2 - Category Summary.csv", "3 - File Types Summary.csv",
                "4 - File Types by Folder.csv", "Summary.txt")))

    def test_rescan_skips_reports_and_zips(self):
        fi.main([self.root, "--no-open", "--quiet"])  # report + zip inside the scanned folder
        write(os.path.join(self.root, "Old Brand Report - 2025-01-01 0900.zip"), 5)
        r = fi.scan(self.root)
        self.assertEqual(r.total.files, 5)


class GrammarAndTaxonomyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_one_file_not_one_files(self):
        write(os.path.join(self.tmp, "Only", "a.dwg"), 10)
        r = fi.scan(self.tmp)
        paths = fi.write_reports(r, fi.make_report_dir(self.tmp, self.tmp))
        with open(paths["summary"], encoding="utf-8-sig") as fh:
            summary = fh.read()
        self.assertNotRegex(summary, r"\b1 files\b")
        self.assertRegex(summary, r"\b1 file\b")
        self.assertEqual(fi.count(1, "file"), "1 file")
        self.assertEqual(fi.count(2, "file"), "2 files")
        self.assertEqual(fi.count(1200, "folder"), "1,200 folders")
        out = io.StringIO()
        with mock.patch.object(fi.sys, "stdout", out):
            fi.Progress().update(1, 1, 10, force=True)
        self.assertIn("1 folder, 1 file,", out.getvalue())

    def test_short_taxonomy_names(self):
        write(os.path.join(self.tmp, "a.sldprt"), 1)
        r = fi.scan(self.tmp)
        paths = fi.write_reports(r, fi.make_report_dir(self.tmp, self.tmp))
        names = []
        for row in read_csv(paths["categories"]):
            if row["Taxonomy"] not in names:
                names.append(row["Taxonomy"])
        self.assertEqual(names, ["Manufacturing (best fit)", "AEC"])
        with open(paths["summary"], encoding="utf-8-sig") as fh:
            self.assertIn(fi.PROFILE_NAMES["aec"].upper(), fh.read())  # long names kept here


class FolderPickerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.tool = os.path.join(self.tmp, "Tool")
        for name in ("folder_inventory.py", "HOW TO USE.txt", "Run Folder Inventory - Mac.command"):
            write(os.path.join(self.tool, name), 1)
        write(os.path.join(self.tool, ".DS_Store"), 1)
        self.target = os.path.join(self.tmp, "Target")
        write(os.path.join(self.target, "x.dwg"), 1)
        self.patches = [mock.patch.object(fi, "tool_dir", return_value=self.tool),
                        mock.patch.dict(os.environ, {fi.LAUNCHER_ENV: ""})]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def reports_in(self, folder):
        return [d for d in os.listdir(folder) if fi.is_report_item(d)]

    def test_picker_used_when_tool_is_alone(self):
        with mock.patch.object(fi, "choose_folder", return_value=(self.target, "")) as pick:
            self.assertEqual(fi.main(["--no-open", "--quiet"]), 0)
        pick.assert_called_once()
        self.assertEqual(len(self.reports_in(self.target)), 2)
        self.assertEqual(self.reports_in(self.tool), [])

    def test_cancel_exits_cleanly(self):
        for why in ("cancelled", "no-window"):
            out = io.StringIO()
            with mock.patch.object(fi, "choose_folder", return_value=("", why)), \
                    mock.patch.object(fi.sys, "stdout", out):
                self.assertEqual(fi.main(["--no-open", "--quiet"]), 0)
            self.assertIn("nothing", out.getvalue().lower())
        self.assertEqual(self.reports_in(self.tool), [])

    def test_no_picker_when_folder_has_content(self):
        write(os.path.join(self.tool, "Project", "plan.dwg"), 1)
        with mock.patch.object(fi, "choose_folder") as pick:
            self.assertEqual(fi.main(["--no-open", "--quiet"]), 0)
        pick.assert_not_called()
        self.assertEqual(len(self.reports_in(self.tool)), 2)

    def test_no_picker_for_dragged_folder(self):
        with mock.patch.object(fi, "choose_folder") as pick:
            self.assertEqual(fi.main([self.target, "--no-open", "--quiet"]), 0)
        pick.assert_not_called()
        self.assertEqual(len(self.reports_in(self.target)), 2)

    def test_old_reports_do_not_count_as_content(self):
        os.makedirs(os.path.join(self.tool, fi.REPORT_PREFIX + " - 2026-01-01 0000"))
        self.assertFalse(fi.folder_has_content(self.tool, fi.own_file_names()))



class AppNameTests(unittest.TestCase):
    def test_app_name_keeps_hyphens_and_old_names_are_skipped(self):
        self.assertEqual(fi.APP_NAME, "CAD-Records-Inventory")
        for name in ("CAD-Records-Inventory.exe", "CAD-Records-Inventory - Hide Names",
                     "TrueLinkageAI.exe", "TrueLinkageAI - Hide Names"):
            self.assertIn(name, fi.TOOL_FILE_NAMES)


class EndUserGuideTests(unittest.TestCase):
    GUIDES = ("HOW TO USE.txt", "START HERE - Windows.txt", "START HERE - Mac.txt")

    def test_guides_are_short_and_skipped_by_scans(self):
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for name in self.GUIDES:
            with open(os.path.join(here, name), encoding="utf-8") as fh:
                lines = fh.read().splitlines()
            self.assertLessEqual(len(lines), 25, f"{name} is too long for non-technical users")
            self.assertTrue(all(len(line) <= 80 for line in lines), name)
            self.assertIn(name, fi.TOOL_FILE_NAMES)
        with open(os.path.join(here, "START HERE - Windows.txt"), encoding="utf-8") as fh:
            windows = fh.read()
        for word in (".py", ".bat", "Python", "Mac"):  # only what the Windows download contains
            self.assertNotIn(word, windows)


if __name__ == "__main__":
    unittest.main()
