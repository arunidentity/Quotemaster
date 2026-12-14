# PyInstaller spec for QuoteMaster 2.4 - ONE-DIRECTORY build (robust; wrapped by the Inno Setup installer).
# Build (Windows):  pyinstaller packaging\quotemaster.spec --noconfirm --clean
# Produces dist\QuoteMaster\QuoteMaster.exe (windowed, no console) and QuoteMasterCLI.exe (console, for --smoke/--import etc.)
from pathlib import Path
import os
from PyInstaller.utils.hooks import collect_submodules, collect_data_files, collect_dynamic_libs

ROOT = Path(SPECPATH).parent
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
V = tuple(int(x) for x in VERSION.split(".")) + (0,)


def RES(name):
    """(source, destination-folder-inside-bundle) for a file or a folder under the project root."""
    p = ROOT / name
    if p.is_dir():
        return (str(p), name)
    return (str(p), str(Path(name).parent) if str(Path(name).parent) != "." else ".")


datas = [
    RES("MILAB Layout.docx"),
    RES("assets"),
    RES("migrations"),
    RES("fixtures"),
    RES("Export PDF.ps1"),
    RES("Read RFQ in Word.ps1"),
    RES("START HERE.md"),
    RES("VERSION"),
]
# OCR: a minimal Tesseract folder staged by the build (tesseract.exe, its DLLs, English + OSD language data)
TESS = os.environ.get("QM_TESSERACT_DIR")
if TESS and Path(TESS, "tesseract.exe").exists():
    datas.append((TESS, "tesseract"))
datas += collect_data_files("pypdfium2") + collect_data_files("pypdfium2_raw") + collect_data_files("reportlab")   # reportlab: PDF fonts used by the PDF export
# V2.4.0: the MILAB customer master. The seed is the owner's real, confidential address book: it is bundled ONLY when the file exists in the
# build checkout (private repository / the owner's own machine) and the CI refuses to build with it from a public repository.
if (ROOT / "seed" / "customers_seed.json").exists():
    datas.append(RES("seed"))
binaries = collect_dynamic_libs("pypdfium2_raw")
if (ROOT / "Technosys test.json").exists():          # private historical sample: bundled only when the owner's own build has it
    datas.append(RES("Technosys test.json"))

version_txt = ROOT / "build" / "version_info.txt"
version_txt.parent.mkdir(exist_ok=True)
version_txt.write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={V}, prodvers={V}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('040904B0', [
    StringStruct('CompanyName', 'MILAB Scientific & Laboratory Equipment Trading L.L.C.'),
    StringStruct('FileDescription', 'QuoteMaster - laboratory quotation application'),
    StringStruct('FileVersion', '{VERSION}'), StringStruct('InternalName', 'QuoteMaster'),
    StringStruct('LegalCopyright', 'MILAB Scientific'), StringStruct('OriginalFilename', 'QuoteMaster.exe'),
    StringStruct('ProductName', 'QuoteMaster'), StringStruct('ProductVersion', '{VERSION}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])])
""", encoding="utf-8")

hidden = collect_submodules("qm") + ["editor", "rfq_import", "rfq_review", "gui_newquote", "gui_datacenter", "gui_stockprice", "gui_opportunities", "gui_intel", "gui_theme", "gui_dashboard", "gui_home", "gui_rfqinput", "gui_generate", "gui_saved", "gui_settings", "gui_widgets", "gui_icons", "gui_dialogs", "gui_customers", "gui_activation", "gui_history", "tkinter.font", "webbrowser", "email", "email.policy", "pypdfium2", "pypdfium2_raw", "openpyxl", "openpyxl.cell._writer", "pypdf", "pypdf.errors", "reportlab", "reportlab.pdfbase._fontdata", "reportlab.graphics.barcode", "PIL.Image", "PIL.JpegImagePlugin", "PIL.PngImagePlugin",
                                     "tkinter", "tkinter.scrolledtext", "tkinter.simpledialog", "tkinter.filedialog", "tkinter.messagebox", "tkinter.ttk"]
excludes = ["matplotlib", "numpy", "lxml", "docx", "scipy", "pandas", "pytest"]   # test/QA-only tooling is not shipped

a = Analysis([str(ROOT / "quotemaster.py")], pathex=[str(ROOT)], datas=datas, binaries=binaries, hiddenimports=hidden, excludes=excludes, noarchive=False)
pyz = PYZ(a.pure)
icon = str(ROOT / "packaging" / "quotemaster.ico")
gui = EXE(pyz, a.scripts, [], exclude_binaries=True, name="QuoteMaster", console=False, icon=icon, version=str(version_txt))
cli = EXE(pyz, a.scripts, [], exclude_binaries=True, name="QuoteMasterCLI", console=True, icon=icon, version=str(version_txt))
coll = COLLECT(gui, cli, a.binaries, a.datas, name="QuoteMaster")
