"""Build a data-free zipapp and an optional local Windows runtime."""
from pathlib import Path
import sys, zipfile, shutil, os
root=Path(__file__).resolve().parent
with zipfile.ZipFile(root/"wechat-cli.pyz","w",zipfile.ZIP_DEFLATED) as z:
    z.write(root/"wechat_cli.py","__main__.py")
    z.write(root/"collector.py","collector.py")
if "--runtime" in sys.argv:
    if os.name!="nt" or sys.version_info[:2]!=(3,11):
        raise SystemExit("Windows CPython 3.11 required to build this local runtime")
    src=Path(sys.base_prefix)
    dst=root/"runtime"
    dst.mkdir(exist_ok=True)
    for file in ["python311.dll","vcruntime140.dll","vcruntime140_1.dll","LICENSE.txt",
                 "DLLs/_sqlite3.pyd","DLLs/sqlite3.dll","DLLs/unicodedata.pyd","DLLs/_decimal.pyd"]:
        shutil.copy2(src/file,dst/Path(file).name)
    lib=src/"Lib"
    with zipfile.ZipFile(dst/"python311.zip","w",zipfile.ZIP_DEFLATED) as z:
        for folder in ("","encodings","collections","json","re","sqlite3","importlib","urllib","logging","concurrent","concurrent/futures"):
            for f in (lib/folder).glob("*.py"):
                if f.name not in ("sitecustomize.py","usercustomize.py"):
                    z.write(f,f.relative_to(lib))
    (dst/"python311._pth").write_text("python311.zip\n.\n",encoding="ascii")
    shutil.copy2(src/"python.exe",dst/"python.exe")
