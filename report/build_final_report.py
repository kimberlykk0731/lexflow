#!/usr/bin/env python3
"""Render the Group 44 final report to a letter-size PDF.

The layout follows the course's preprint-style sample: a ruled title block, a
centred author grid, justified single-column body text, booktabs tables, and a
page number in the footer.  Run from the repository root:

    .venv/bin/python report/build_final_report.py
"""
from __future__ import annotations

from pathlib import Path

import markdown
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "report"
SOURCE = REPORT / "LexFlow_Final_Report_Group44.md"
HTML = REPORT / "_final_report.html"
PDF = REPORT / "LexFlow_Final_Report_Group44.pdf"
CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")

AUTHORS = [
    ("Wang Yunuo", "3036793691", "u3679369@connect.hku.hk"),
    ("Kong Ziyan", "3036790596", "u3679059@connect.hku.hk"),
    ("Zhong Haoxiang", "3036790182", "u3679018@connect.hku.hk"),
    ("Wang Xuanyu", "3036837148", "u3683714@connect.hku.hk"),
    ("Cui Lanyue", "3036807600", "u3680760@connect.hku.hk"),
]

CSS = """
@page { size: letter; margin: 0.82in 0.86in 0.86in 0.86in; }
* { box-sizing: border-box; }
html { -webkit-print-color-adjust: exact; }
body {
  margin: 0; color: #111; background: #fff;
  font-family: "Times New Roman", Times, "Songti SC", serif;
  font-size: 10.2pt; line-height: 1.29;
}
p { margin: 0 0 5.4pt; text-align: justify; }
.titleblock { text-align: center; margin: 2pt 0 16pt; }
.rule-thick { border: 0; border-top: 1.6pt solid #000; margin: 0 0 12pt; }
.rule-thin { border: 0; border-top: 0.6pt solid #000; margin: 10pt 0 10pt; }
h1.title {
  font-size: 20pt; line-height: 1.22; font-weight: 700;
  margin: 0 auto 2pt; max-width: 92%;
}
.authors {
  display: flex; flex-wrap: wrap; justify-content: center;
  gap: 8pt 28pt; margin: 10pt auto 4pt; max-width: 96%;
}
.author { width: 28%; text-align: center; font-size: 9.6pt; line-height: 1.3; }
.author .name { font-weight: 700; font-size: 10.2pt; }
.author .id { font-size: 9.3pt; }
.author .email { font-size: 8.7pt; color: #111; }
.course { font-weight: 700; font-size: 10.4pt; margin-top: 10pt; }
.date { font-size: 10.2pt; margin-top: 2pt; }

h2 {
  font-size: 12.1pt; font-weight: 700; margin: 13pt 0 4pt;
  page-break-after: avoid;
}
h2.abstract { text-align: center; font-size: 12pt; margin-top: 4pt; }
h3 { font-size: 10.7pt; font-weight: 700; margin: 9.5pt 0 3.5pt; page-break-after: avoid; }
ul, ol { margin: 3pt 0 6pt 17pt; padding: 0; }
li { margin: 2.2pt 0; text-align: justify; }
code { font-family: Menlo, Consolas, monospace; font-size: 8.7pt; background: #f3f4f6;
       padding: 0 1.5pt; border-radius: 2pt; }
pre { font-family: Menlo, Consolas, monospace; font-size: 8.3pt; line-height: 1.35;
      background: #f8fafc; border: 0.5pt solid #cbd5e1; border-radius: 3pt;
      padding: 7pt 9pt; margin: 6pt 0 8pt; white-space: pre-wrap; page-break-inside: avoid; }
pre code { background: none; font-size: 8.3pt; }

p.caption {
  font-size: 8.7pt; line-height: 1.28; margin: 8pt 0 3pt;
  page-break-after: avoid;
}
table {
  width: 100%; border-collapse: collapse; margin: 0 0 10pt;
  font-size: 8.0pt; line-height: 1.22;
  border-top: 1.1pt solid #000; border-bottom: 1.1pt solid #000;
  page-break-inside: avoid;
}
th {
  border-bottom: 0.55pt solid #000; padding: 3pt 4pt;
  text-align: left; font-weight: 700; vertical-align: bottom;
}
td { padding: 2.2pt 3.5pt; vertical-align: top; }
tr { page-break-inside: avoid; }
th:first-child, td:first-child { padding-left: 1pt; }
th:last-child, td:last-child { padding-right: 1pt; }

figure { margin: 8pt 0 9pt; page-break-inside: avoid; text-align: center; }
figure img { width: 100%; max-width: 100%; display: block; margin: 0 auto; }
figcaption {
  font-size: 8.7pt; line-height: 1.28; text-align: justify;
  margin-top: 4pt; color: #111;
}
.pagebreak { page-break-before: always; }
h2.checklist + table { font-size: 7.2pt; page-break-inside: auto; }
h2.checklist + table td { padding: 1.6pt 3pt; }
.appendix-figure img { width: 76%; }

.refs p {
  font-size: 9.2pt; line-height: 1.27;
  margin: 0 0 3.2pt; padding-left: 16pt; text-indent: -16pt;
}
"""


def author_html() -> str:
    cells = []
    for name, sid, email in AUTHORS:
        cells.append(
            '<div class="author">'
            f'<div class="name">{name}</div>'
            f'<div class="id">{sid}</div>'
            f'<div class="email">{email}</div>'
            "</div>"
        )
    return "".join(cells)


def main() -> None:
    text = SOURCE.read_text(encoding="utf-8")
    body = markdown.markdown(
        text,
        extensions=["tables", "fenced_code", "sane_lists", "md_in_html"],
        output_format="html5",
    )
    # Appendices start on fresh pages, as in the reference layout.
    body = body.replace(
        '<h2>Appendix A.', '<h2>Appendix A.')
    body = body.replace(
        '<h2>NeurIPS Paper Checklist</h2>',
        '<h2 class="checklist">NeurIPS Paper Checklist</h2>',
    )
    body = body.replace('<h2>Abstract</h2>', '<h2 class="abstract">Abstract</h2>')
    body = body.replace(
        '<h2>References</h2>', '<h2 id="references">References</h2>')
    ref_start = body.index('<h2 id="references">')
    ref_end = body.index('<h2>Appendix A.')
    body = body[:ref_start] + '<div class="refs">' + body[ref_start:ref_end] + '</div>' + body[ref_end:]

    titleblock = ""
    if '<div class="titleblock">' not in text:
        titleblock = f"""<div class="titleblock">
  <hr class="rule-thick">
  <h1 class="title">LexFlow: A Stateful Multi-Agent System for Evidence-Grounded Legal Research</h1>
  <hr class="rule-thin">
  <div class="authors">{author_html()}</div>
  <div class="course">COMP7607 Natural Language Processing Final Project Report, Group 44</div>
  <div class="date">15 December 2026</div>
</div>"""
    html = f"""<!doctype html>
<html><head><meta charset="utf-8">
<title>LexFlow: A Stateful Multi-Agent System for Evidence-Grounded Legal Research</title>
<meta name="author" content="Group 44: Wang Yunuo, Kong Ziyan, Zhong Haoxiang, Wang Xuanyu, Cui Lanyue">
<base href="{REPORT.resolve().as_uri() + '/'}">
<style>{CSS}</style></head>
<body>
{titleblock}
{body}
</body></html>"""
    HTML.write_text(html, encoding="utf-8")

    with sync_playwright() as p:
        launch = {"headless": True, "args": ["--no-sandbox", "--disable-gpu"]}
        if CHROME.exists():
            launch["executable_path"] = str(CHROME)
        browser = p.chromium.launch(**launch)
        page = browser.new_page(viewport={"width": 1100, "height": 1400})
        page.goto(HTML.as_uri(), wait_until="networkidle")
        page.wait_for_timeout(500)
        page.pdf(
            path=str(PDF),
            format="Letter",
            print_background=True,
            display_header_footer=True,
            header_template="<div></div>",
            footer_template=(
                '<div style="width:100%;font-family:Times New Roman,serif;'
                'font-size:8px;color:#444;text-align:center;">'
                '<span class="pageNumber"></span></div>'
            ),
            margin={"top": "0.82in", "bottom": "0.86in", "left": "0.86in",
                    "right": "0.86in"},
        )
        browser.close()
    print(f"wrote {PDF} ({PDF.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
