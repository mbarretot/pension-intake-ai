"""Package src/ into infra/.build/src.zip for the Lambda functions.

The zip is reproducible (sorted entries, fixed timestamps), so source_code_hash only
changes when the code does. Run it before any tofu plan/apply, local or in Terrakube.
"""
import pathlib
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
OUT = ROOT / "infra" / ".build" / "src.zip"


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    files = sorted(
        p for p in SRC.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
    )
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in files:
            info = zipfile.ZipInfo(path.relative_to(SRC).as_posix(), date_time=(1980, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, path.read_bytes())
    print(f"{OUT.relative_to(ROOT)}: {len(files)} files")


if __name__ == "__main__":
    main()
