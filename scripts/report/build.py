"""Build the FYP I report from docs/report/*.md into one Word file and one PDF.

usage: uv run --no-project --with markdown python scripts/report/build.py [--out DIR] [--evaluation]

With --evaluation it builds the single evaluation report, docs/EVALUATION_REPORT.md, instead.

Needs LibreOffice (`soffice`) for the Word and PDF conversion and ImageMagick (`magick`)
to turn the SVG figures into PNG. The chapters are the source of truth: the built files
go to docs/report/build/ (git-ignored) and are regenerated, never edited by hand.
"""

from __future__ import annotations

import argparse
import base64
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "docs" / "report"
NAME = "CIM_FYP1_Report"
EVALUATION = ROOT / "docs" / "EVALUATION_REPORT.md"
EVALUATION_NAME = "CIM_FYP1_Evaluation"

# Reading order. Each file starts with one level-1 heading.
CHAPTERS = [
    "00-front.md",
    "01-introduction.md",
    "02-literature-review.md",
    "03-problem-and-scope.md",
    "04-methodology.md",
    "05-formulation.md",
    "06-design.md",
    "07-experimental-setup.md",
    "08-results.md",
    "09-test-cases.md",
    "10-limitations-fyp2.md",
    "appendix-a-missing-semester.md",
    "appendix-b-running.md",
    "references.md",
]

CSS = """
@page { size: A4; margin: 2cm; }
body { font-family: 'Liberation Sans', Arial, sans-serif; font-size: 11pt; line-height: 1.35; }
h1, h2, h3, h4 { font-family: 'Liberation Sans', Arial, sans-serif; }
h1 { font-size: 20pt; margin-top: 0; page-break-before: always; }
h1.first { page-break-before: avoid; }
h2 { font-size: 14pt; margin-top: 18pt; }
h3 { font-size: 12pt; }
p, li { text-align: left; }
table { border-collapse: collapse; width: 100%; margin: 6pt 0 10pt 0; }
th, td { border: 1px solid #999; padding: 3pt 5pt; vertical-align: top; font-size: 9.5pt; }
th { background: #e8e8e8; }
code { font-family: 'Liberation Mono', monospace; font-size: 9.5pt; }
pre { font-family: 'Liberation Mono', monospace; font-size: 9pt; background: #f4f4f4;
      border: 1px solid #ddd; padding: 6pt; }
img { max-width: 16cm; }
em { color: #333; }
"""


def svg_to_png(svg: Path, out_dir: Path) -> Path:
    png = out_dir / (svg.stem + ".png")
    subprocess.run(["magick", "-density", "150", str(svg), str(png)], check=True)
    return png


def chapter_html(path: Path, images: dict[str, Path]) -> str:
    text = path.read_text(encoding="utf-8")
    for rel, png in images.items():
        data = base64.b64encode(png.read_bytes()).decode()
        text = text.replace(f"]({rel})", f"](data:image/png;base64,{data})")
    html = markdown.markdown(text, extensions=["tables", "fenced_code", "sane_lists"])
    # LibreOffice sizes an image from its pixel width: pin figures to the text width.
    html = html.replace("<img ", '<img width="620" ')
    # Long identifiers in table cells must be able to wrap: allow a break after _ and /.
    html = re.sub(
        r"<td>(.*?)</td>",
        lambda cell: (
            "<td>"
            + re.sub(
                r"<code>(.*?)</code>",
                lambda c: "<code>" + re.sub(r"([_/])", "\\1\u200b", c.group(1)) + "</code>",
                cell.group(1),
            )
            + "</td>"
        ),
        html,
        flags=re.S,
    )
    # Word conversion drops CSS borders; the HTML attributes survive it.
    return html.replace("<table>", '<table border="1" cellpadding="4" cellspacing="0">')


def build(out: Path, sources: list[Path], name: str, title: str) -> tuple[Path, Path]:
    missing = [str(path) for path in sources if not path.is_file()]
    if missing:
        sys.exit(f"missing chapters: {', '.join(missing)}")
    for tool in ("soffice", "magick"):
        if shutil.which(tool) is None:
            sys.exit(f"{tool} not found: install it to build the report")

    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp_name:
        tmp = Path(tmp_name)
        images = {
            f"figures/{svg.name}": svg_to_png(svg, tmp)
            for svg in sorted((REPORT / "figures").glob("*.svg"))
        }
        images |= {f"figures/{png.name}": png for png in sorted((REPORT / "figures").glob("*.png"))}
        parts = [chapter_html(path, images) for path in sources]
        parts[0] = re.sub(r"<h1>", '<h1 class="first">', parts[0], count=1)
        html = (
            "<!DOCTYPE html><html><head><meta charset='utf-8'>"
            f"<title>{title}</title><style>{CSS}</style></head><body>"
            + "\n".join(parts)
            + "</body></html>"
        )
        source = tmp / f"{name}.html"
        source.write_text(html, encoding="utf-8")

        profile = (tmp / "lo-profile").as_uri()
        lo = ["soffice", f"-env:UserInstallation={profile}", "--headless"]
        subprocess.run(
            [
                *lo,
                "--infilter=HTML (StarWriter)",
                "--convert-to",
                "docx:MS Word 2007 XML",
                "--outdir",
                str(tmp),
                str(source),
            ],
            check=True,
            capture_output=True,
        )
        docx = tmp / f"{name}.docx"
        subprocess.run(
            [*lo, "--convert-to", "pdf", "--outdir", str(tmp), str(docx)],
            check=True,
            capture_output=True,
        )
        pdf = tmp / f"{name}.pdf"
        for built in (docx, pdf):
            if not built.is_file():
                sys.exit(f"LibreOffice did not write {built.name}")
            shutil.copy2(built, out / built.name)
    return out / docx.name, out / pdf.name


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=REPORT / "build")
    parser.add_argument(
        "--evaluation", action="store_true", help="build docs/EVALUATION_REPORT.md instead"
    )
    args = parser.parse_args()
    if args.evaluation:
        built = build(args.out, [EVALUATION], EVALUATION_NAME, "CIM FYP I evaluation report")
    else:
        built = build(args.out, [REPORT / name for name in CHAPTERS], NAME, "CIM FYP I report")
    for path in built:
        print(path)


if __name__ == "__main__":
    main()
