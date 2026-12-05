#!/usr/bin/env python3
"""Create a fake architecture-firm folder for demos and manual testing.

Files are sparse (they report a realistic size but take almost no disk space).

    python3 tests/make_sample_tree.py /tmp/Sample Firm
"""
import os
import random
import sys
import time

MB = 1024 * 1024

LAYOUT = {
    "Projects/2019-014 Riverside Library/01 Survey": [("Site Survey", "dwg", 6), ("Point Cloud", "rcp", 900), ("Site Photo", "jpg", 4)],
    "Projects/2019-014 Riverside Library/02 Schematic Design": [("SD Floor Plan", "dwg", 3), ("Massing", "skp", 40), ("SD Set", "pdf", 12)],
    "Projects/2019-014 Riverside Library/03 Design Development/Revit": [("Library Central", "rvt", 350), ("Library Central.0001", "rvt", 340), ("Custom Door", "rfa", 2)],
    "Projects/2019-014 Riverside Library/03 Design Development/Xrefs": [("X-Grid", "dwg", 1), ("X-Site", "dwg", 2), ("X-Struct", "dwg", 3)],
    "Projects/2019-014 Riverside Library/04 Construction Documents": [("A-101", "dwg", 2), ("A-201", "dwg", 2), ("CD Set Issued", "pdf", 60), ("A-101", "bak", 2)],
    "Projects/2019-014 Riverside Library/05 Renderings": [("Exterior Dusk", "png", 25), ("Lobby", "tif", 80), ("Scene", "vrscene", 120)],
    "Projects/2021-003 Oak Street Housing/Models": [("Oak Street", "rvt", 280), ("Oak Street", "ifc", 150), ("Coordination", "nwd", 200), ("Concept", "3dm", 60)],
    "Projects/2021-003 Oak Street Housing/Drawings": [("Unit Plans", "dwg", 4), ("Elevations", "dwg", 5), ("Permit Set", "pdf", 45)],
    "Projects/2021-003 Oak Street Housing/Correspondence": [("RE Owner comments", "msg", 1), ("Meeting Minutes", "docx", 1), ("Budget", "xlsx", 1)],
    "Admin/Contracts": [("AIA B101 Signed", "pdf", 2), ("Fee Proposal", "docx", 1)],
    "Admin/Marketing": [("Portfolio 2023", "indd", 300), ("Brochure", "pdf", 30), ("Logo", "ai", 5)],
    "Library/CAD Standards": [("Title Block", "dwt", 1), ("Firm Pens", "ctb", 1), ("Hatches", "pat", 1)],
    "Library/Revit Families": [("Chair", "rfa", 1), ("Table", "rfa", 1), ("Firm Template", "rte", 20)],
    "Projects/2021-003 Oak Street Housing/Structural": [("Tower", "edb", 90), ("Gravity", "rss", 40), ("Foundation", "std", 5), ("Steel Detailing", "kss", 8), ("Structural Calcs", "pdf", 15)],
    "Projects/2021-003 Oak Street Housing/MEP": [("Energy Model", "idf", 3), ("Lighting", "dlx", 20), ("Title 24 Compliance", "pdf", 6), ("Fire Alarm Narrative", "docx", 1)],
    "Projects/2021-003 Oak Street Housing/Coordination": [("Federated", "nwf", 1), ("Clash Check", "smc", 300)],
    "Projects/2021-003 Oak Street Housing/Construction Admin/RFIs": [("RFI-001", "pdf", 1), ("RFI-002", "pdf", 1), ("RFI Log", "xlsx", 1)],
    "Projects/2021-003 Oak Street Housing/Construction Admin/Submittals": [("08 71 00 Door Hardware", "pdf", 4), ("Shop Drawings Curtain Wall", "pdf", 30)],
    "Projects/2021-003 Oak Street Housing/Construction Admin": [("CO-01 Added Storage", "pdf", 1), ("Door Schedule", "xlsx", 1)],
    "Projects/2021-003 Oak Street Housing/Specifications": [("Project Manual", "pdf", 25), ("Section 09 91 23", "docx", 1)],
    "Projects/2019-014 Riverside Library/06 As-Builts": [("A-101 As-Built Scan", "pdf", 40), ("Sheet 12", "tif", 30)],
    "Archive": [("2015 Projects", "zip", 4000), ("README", "", 1)],
}

MFG_LAYOUT = {
    "Products/PX-200 Pump/CAD/Parts": [("Housing", "sldprt", 12), ("Impeller", "sldprt", 6), ("Shaft", "prt.3", 2), ("Seal Plate", "ipt", 3)],
    "Products/PX-200 Pump/CAD/Assemblies": [("PX-200 Top", "sldasm", 25)],
    "Products/PX-200 Pump/CAD/Drawings": [("Housing", "slddrw", 4), ("Impeller", "slddrw", 3), ("Housing Rev C", "pdf", 1)],
    "Products/PX-200 Pump/CAD/Exports": [("Housing", "step", 9), ("Impeller", "stl", 15), ("Shaft", "x_t", 2)],
    "Products/PX-200 Pump/CAM": [("Housing Op10", "nc", 1), ("Housing Op20", "nc", 1), ("Housing", "mcam", 30)],
    "Products/PX-200 Pump/Electronics": [("Controller", "kicad_pcb", 2), ("Controller", "kicad_sch", 1), ("Controller-F_Cu", "gtl", 1), ("Controller", "drl", 1)],
    "Products/PX-200 Pump/Simulation": [("Impeller Stress", "wbpj", 200), ("Seal", "odb", 500)],
    "Products/PX-200 Pump/Quality": [("First Article Inspection", "pdf", 2), ("Leak Test Report", "pdf", 1), ("WI-22 Final Assembly", "docx", 1)],
    "Products/PX-200 Pump/Changes": [("ECO-1043 Impeller Change", "pdf", 1), ("Design Review Markups", "pdf", 5), ("ECN Log", "xlsx", 1)],
    "Products/PX-200 Pump": [("BOM", "xlsx", 1), ("Product Render", "png", 8)],
    "Legacy/Scanned Drawings": [("PX-100 Housing 1998", "pdf", 6), ("PX-100 Base 1998", "tif", 20)],
}


def make(root: str, seed: int = 7, layout: dict = None) -> None:
    rng = random.Random(seed)
    now = time.time()
    for folder, files in (layout or LAYOUT).items():
        path = os.path.join(root, *folder.split("/"))
        os.makedirs(path, exist_ok=True)
        for stem, ext, size_mb in files:
            copies = rng.randint(1, 6) if ext in ("dwg", "pdf", "jpg", "rfa") else 1
            for i in range(copies):
                suffix = f" ({i + 1})" if copies > 1 else ""
                name = f"{stem}{suffix}.{ext}" if ext else f"{stem}{suffix}"
                full = os.path.join(path, name)
                with open(full, "wb") as fh:
                    fh.truncate(int(size_mb * MB * rng.uniform(0.6, 1.4)))
                age_days = rng.uniform(0, 365 * 8)
                os.utime(full, (now - age_days * 86400, now - age_days * 86400))
    if layout is None:
        os.makedirs(os.path.join(root, "Empty Folder"), exist_ok=True)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    target = args[0] if args else "Sample Firm"
    make(target, layout=MFG_LAYOUT if "--mfg" in sys.argv else None)
    print(f"Sample tree created at {os.path.abspath(target)}")
