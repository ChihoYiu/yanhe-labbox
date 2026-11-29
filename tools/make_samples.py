"""Generate synthetic PDF/text fixtures for the parser tests and CLI demo.

These files are machine-made stand-ins written by this script. They are NOT
research papers: they only exercise code paths (text layer, page numbers,
headings, missing text layer, encryption, corruption, wrong format).
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "samples"

PAGE_WIDTH = 595.0
PAGE_HEIGHT = 842.0
LEFT = 56.0
TOP = 786.0
LINE_GAP = 16.0

# Binary comment marker so editors treat the generated files as binary.
PDF_HEADER = b"%PDF-1.7\n%" + bytes([0xE2, 0xE3, 0xCF, 0xD3]) + b"\n"


def _escape(text: str) -> str:
    return text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def _content_stream(lines: list[tuple[str, float, bool]]) -> bytes:
    """lines: (text, font size, bold). One positioned show-text per visual line."""

    parts = ["BT"]
    for index, (text, size, bold) in enumerate(lines):
        font = "/F2" if bold else "/F1"
        y = TOP - index * LINE_GAP
        parts.append(f"{font} {size:g} Tf 1 0 0 1 {LEFT:.2f} {y:.2f} Tm ({_escape(text)}) Tj")
    parts.append("ET")
    return "\n".join(parts).encode("latin-1", "replace")


def _serialize(objects: list[bytes], root: int, info: int | None = None) -> bytes:
    """Write body, xref table and trailer for an ordered object list."""

    body = bytearray(PDF_HEADER)
    offsets: list[int] = []
    for number, blob in enumerate(objects, start=1):
        offsets.append(len(body))
        body += b"%d 0 obj\n%s\nendobj\n" % (number, blob)

    xref_at = len(body)
    size = len(objects) + 1
    body += b"xref\n0 %d\n0000000000 65535 f \r\n" % size
    for offset in offsets:
        body += b"%010d 00000 n \r\n" % offset
    trailer = (b"trailer" + bytes([10]) + b"<< /Size %d /Root %d 0 R") % (size, root)
    if info:
        trailer += b" /Info %d 0 R" % info
    body += trailer + b" >>\nstartxref\n%d\n%%%%EOF\n" % xref_at
    return bytes(body)


def _join_kids(kids: list[int]) -> bytes:
    return b" ".join(b"%d 0 R" % kid for kid in kids)


def build_pdf(pages: list[list[tuple[str, float, bool]]], *, title: str | None = None) -> bytes:
    """Assemble a minimal but valid PDF with one content stream per page."""

    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    catalog = add(b"")
    page_tree = add(b"")
    font_regular = add(
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
    )
    font_bold = add(
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"
    )
    info = add(b"<< /Producer (LabBox synthetic fixture generator) >>")
    if title:
        objects[info - 1] = (
            b"<< /Producer (LabBox synthetic fixture generator) /Title ("
            + _escape(title).encode("latin-1", "replace")
            + b") >>"
        )

    kids: list[int] = []
    for page_lines in pages:
        content = add(b"")
        stream = _content_stream(page_lines)
        objects[content - 1] = b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream)
        kids.append(
            add(
                b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %g %g] "
                b"/Resources << /Font << /F1 %d 0 R /F2 %d 0 R >> >> /Contents %d 0 R >>"
                % (page_tree, PAGE_WIDTH, PAGE_HEIGHT, font_regular, font_bold, content)
            )
        )

    objects[page_tree - 1] = (
        b"<< /Type /Pages /Kids [%s] /Count %d >>" % (_join_kids(kids), len(kids))
    )
    objects[catalog - 1] = b"<< /Type /Catalog /Pages %d 0 R >>" % page_tree
    return _serialize(objects, catalog, info if title else None)


def scanned_like_pdf() -> bytes:
    """Two pages holding only a raster image: no text layer at all."""

    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    catalog = add(b"")
    page_tree = add(b"")
    image_stream = bytes([255, 0, 128, 255])
    image = add(
        b"<< /Type /XObject /Subtype /Image /Width 2 /Height 2 /ColorSpace /DeviceGray "
        b"/BitsPerComponent 8 /Length %d >>\nstream\n%s\nendstream"
        % (len(image_stream), image_stream)
    )

    kids: list[int] = []
    for _page_index in range(2):
        content = add(b"")
        stream = b"q 0.85 0.85 0.85 rg 56 60 483 722 re f Q"
        objects[content - 1] = b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream)
        kids.append(
            add(
                b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %g %g] "
                b"/Resources << /XObject << /Im0 %d 0 R >> >> /Contents %d 0 R >>"
                % (page_tree, PAGE_WIDTH, PAGE_HEIGHT, image, content)
            )
        )

    objects[page_tree - 1] = (
        b"<< /Type /Pages /Kids [%s] /Count %d >>" % (_join_kids(kids), len(kids))
    )
    objects[catalog - 1] = b"<< /Type /Catalog /Pages %d 0 R >>" % page_tree
    return _serialize(objects, catalog)


def _page_lines(items: list[tuple[str, float, bool] | str]) -> list[tuple[str, float, bool]]:
    return [(item, 10.0, False) if isinstance(item, str) else item for item in items]


def synthetic_paper_pdf() -> bytes:
    """Three pages: front matter, Abstract, numbered sections, header and footer."""

    header = "Sustainability 2024, 16, 6623"
    footer = "https://www.mdpi.com/journal/sustainability"
    pages = [
        _page_lines(
            [
                (header, 9.0, False),
                "Research Article",
                (
                    "Methylene Blue Adsorption by Rice Husk Biochar: "
                    "Kinetics and Pore Properties",
                    18.0,
                    True,
                ),
                "Chih-Yu Lin and Wei Zhang *",
                "Department of Environmental Engineering, Example University, City 400",
                "Received: 1 August 2024",
                ("Abstract", 11.0, True),
                "Batch experiments were performed to evaluate methylene blue adsorption by rice "
                "husk biochar. The pseudo-second-order model fitted the data with R2 above 0.99, "
                "and the equilibrium capacity reached 1.200 mg/g at an initial concentration of 5 mg/L.",
                "Keywords: biochar; methylene blue; adsorption kinetics; pseudo-second-order",
                "1. Introduction",
                "Dyes discharged from textile effluents remain a persistent water quality problem.",
                "Biochar produced by slow pyrolysis of biomass has been proposed as a low-cost adsorbent.",
                footer,
                "2",
            ]
        ),
        _page_lines(
            [
                header,
                "2. Materials and Methods",
                "2.1. Biochar preparation",
                "Rice husk was pyrolysed at 800 degrees Celsius for 45 min under nitrogen flow.",
                "2.2. Adsorption experiments",
                "Adsorbent dose was 0.5 g in 0.1 L solution at 100 rpm and 25 degrees Celsius.",
                "The initial methylene blue concentration ranged from 5 to 100 mg/L.",
                "3. Results",
                "The pseudo-second-order rate constant k2 decreased as the initial concentration increased.",
                "Table 1 reports the fitted equilibrium capacity for each adsorbent.",
                footer,
                "3",
            ]
        ),
        _page_lines(
            [
                header,
                "4. Discussion",
                "Intraparticle diffusion contributed but was not the rate limiting step.",
                "4. Conclusions",
                "Rice husk biochar removed methylene blue efficiently within 240 min contact time.",
                "Author Contributions",
                "Conceptualisation, C.-Y.L.; writing, W.Z.",
                "References",
                "[1] Smith J. Biochar for water treatment. J Environ Mater. 2020;12:1-9.",
                "[2] Chen L. Adsorption kinetics review. Dyes Pigments. 2021;88:200-214.",
                footer,
                "4",
            ]
        ),
    ]
    return build_pdf(pages, title=None)


def meta_rich_pdf() -> bytes:
    """Front matter carries every field: title, byline, Published line, DOI, keywords.

    Used to show `completed`: each field can be pointed at a line of the paper.
    """

    pages = [
        _page_lines(
            [
                ("Water Research 287 (2024) 121045", 9.0, False),
                (
                    "Adsorption of methylene blue on rice husk biochar: isotherms and kinetics",
                    18.0,
                    True,
                ),
                "Chih-Yu Lin, Wei Zhang and Ana P. Souza",
                "Department of Chemical Engineering, Example University, Porto 400",
                "Received 12 January 2024; Revised 3 March 2024; Accepted 20 May 2024",
                "Published: 5 June 2024",
                "https://doi.org/10.1016/j.watres.2024.121045",
                ("Abstract", 11.0, True),
                "Rice husk biochar removed methylene blue from dilute effluent. The Langmuir "
                "maximum capacity reached 46.2 mg/g at pH 3 after 240 min at 100 rpm.",
                "Keywords: biochar; methylene blue; Langmuir isotherm; adsorption kinetics",
                "1. Introduction",
                "Textile effluents carry residual dyes that resist conventional biodegradation.",
            ]
        ),
        _page_lines(
            [
                "2. Materials and Methods",
                "Biochar was pyrolysed at 600 degrees Celsius for 60 min under nitrogen.",
                "Adsorbent dose was 0.5 g per 0.1 L solution; the initial concentration ranged "
                "from 5 to 100 mg/L.",
                "3. Results",
                "The pseudo-second-order model fitted the data with R2 above 0.99.",
            ]
        ),
        _page_lines(
            [
                "References",
                "[1] Smith J. Biochar for water treatment. J Environ Mater. 2020;12:1-9. "
                "https://doi.org/10.1000/jem.2020.12",
                "[2] Chen L. Adsorption kinetics review. Dyes Pigments. 2021;88:200-214.",
            ]
        ),
    ]
    return build_pdf(pages, title=None)


def meta_ambiguous_pdf() -> bytes:
    """Conflicting publication years and a byline cut short: everything needs review."""

    pages = [
        _page_lines(
            [
                (
                    "Removal of hexavalent chromium by modified biochar under low dose",
                    18.0,
                    True,
                ),
                "Zhou Ming, Li Qian,",
                "Published: 12 March 2019",
                "Published online: 5 August 2024",
                "Copyright 2019 by the authors",
                ("Abstract", 11.0, True),
                "Chromium removal reached 92 percent at pH 3 with a Langmuir capacity of 46.2 mg/g.",
                "1. Introduction",
                "Plating wastewater remains a persistent source of hexavalent chromium.",
            ]
        ),
        _page_lines(
            [
                "2. Materials and Methods",
                "Batch tests ran at 100 rpm and 25 degrees Celsius for 120 minutes.",
            ]
        ),
    ]
    return build_pdf(pages, title=None)


def experiment_paper_pdf() -> bytes:
    """Task 3.6 fixture: two labelled samples, ambiguous reports, one limitation.

    Still a machine-made stand-in, not a paper: it exists so the multi-group split,
    the range / approximation / inequality rules and the explicitly-stated
    limitation rule can be exercised without a publisher PDF.
    """

    header = "Sustainability 2024, 16, 6623"
    footer = "https://www.mdpi.com/journal/sustainability"
    pages = [
        _page_lines(
            [
                (header, 9.0, False),
                "Research Article",
                (
                    "Methylene Blue Removal by Rice Husk Biochar: Effects of Pyrolysis "
                    "Temperature and Dose",
                    18.0,
                    True,
                ),
                "Chih-Yu Lin and Wei Zhang *",
                "Department of Environmental Engineering, Example University, City 400",
                "Received: 1 August 2024",
                ("Abstract", 11.0, True),
                "Batch adsorption experiments were performed to evaluate methylene blue "
                "removal by rice husk biochar prepared at two pyrolysis temperatures.",
                "Keywords: biochar; methylene blue; adsorption; pyrolysis temperature",
                "1. Introduction",
                "Textile effluents contain methylene blue at levels that are harmful to "
                "aquatic life.",
                (footer, 9.0, False),
                "2",
            ]
        ),
        _page_lines(
            [
                (header, 9.0, False),
                "2. Materials and Methods",
                "2.1. Biochar preparation",
                "Rice husk was pyrolysed at 300 degrees Celsius for 2 h and the product "
                "was denoted as RH300.",
                "A second batch was pyrolysed at 600 degrees Celsius for 2 h and denoted "
                "as RH600.",
                "Methylene blue was used as the model pollutant, and the solution pH was "
                "adjusted to 3 with 0.1 M HCl.",
                "2.2. Adsorption experiments",
                "Adsorbent dose was 0.5 g in 0.1 L solution at 100 rpm and 25 degrees "
                "Celsius, with a contact time of 120 min.",
                "The initial methylene blue concentration ranged from 5 to 100 mg/L.",
                (footer, 9.0, False),
                "3",
            ]
        ),
        _page_lines(
            [
                (header, 9.0, False),
                "3. Results",
                "RH600 reached an equilibrium adsorption capacity of 46.2 mg/g and removed "
                "92 percent of methylene blue.",
                "RH300 reached an equilibrium adsorption capacity of about 12.5 mg/g.",
                "The pseudo-second-order model fitted the data with R2 above 0.999 for RH600.",
                "4. Discussion",
                "The experimental error was ± 5 percent, and the Langmuir maximum capacity "
                "was 46.2 mg/g.",
                "Intraparticle diffusion contributed but was not the rate limiting step.",
                "4. Conclusions",
                "Rice husk biochar removed methylene blue efficiently. This study only "
                "examined single-dye solutions, and competitive adsorption in real textile "
                "effluent was not tested.",
                "References",
                "[1] Smith J. Biochar for water treatment. J Environ Mater. 2020;12:1-9.",
                (footer, 9.0, False),
                "4",
            ]
        ),
    ]
    return build_pdf(pages, title=None)


# Task 3.6 fixture for the `completed` branch: one sample, one unambiguous number
# per reported field, and a limitation the paper states itself.
PASTED_EXPERIMENT_ZH = """生物炭对亚甲基蓝的吸附去除

摘要：本文以稻壳生物炭为吸附剂，考察投加量与初始浓度对亚甲基蓝去除率的影响。

1. 材料与方法
吸附实验的投加量为 0.5 g，溶液体积 0.1 L，转速 100 rpm，温度 25 摄氏度，反应时间 120 分钟。
溶液 pH 用 0.1 mol/L 盐酸调至 3。

2. 结果
平衡吸附量为 46.2 mg/g，去除率为 92%。
拟二级动力学模型拟合优度为 0.999。

3. 讨论
本研究的局限是仅考察单一染料体系，未验证实际纺织废水中的竞争吸附。

4. 结论
稻壳生物炭可作为亚甲基蓝废水的低成本吸附材料。
"""


def encrypted_pdf() -> bytes:
    from pypdf import PdfReader, PdfWriter

    reader = PdfReader(io.BytesIO(synthetic_paper_pdf()))
    writer = PdfWriter(clone_from=reader)
    writer.encrypt(user_password="secret")  # RC4: avoids an extra crypto dependency
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def not_a_pdf() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", "<w:document/>")
    return buffer.getvalue()


PASTED_TEXT = """Biochar for hexavalent chromium removal: effect of pyrolysis temperature

Zhou M, Li Q.

Batch adsorption tests showed that biochar produced at 600 degrees Celsius removed
92 percent of hexavalent chromium within 120 min at an initial concentration of 50 mg/L.
The Langmuir maximum capacity was 46.2 mg/g.

Abstract
Hexavalent chromium in groundwater is a health hazard, and biochar is a candidate
remediation amendment. The fitted Langmuir capacity was 46.2 mg/g at pH 3.

1. Introduction
Chromium contamination originates from plating wastewater and tanning effluents.
"""

PASTED_TEXT_ZH = """生物炭对亚甲基蓝的吸附动力学与孔结构影响

摘要：本文以稻壳生物炭为吸附剂，考察初始浓度与投加量对亚甲基蓝去除率的影响。
实验表明，拟二级动力学模型拟合优度高于 0.99，平衡吸附量达到 1.200 mg/g。

1. 引言
纺织废水中的亚甲基蓝残留对水生生物具有毒性，需要低成本的处理材料。

2. 材料与方法
稻壳在 800 摄氏度下限氧热解 45 分钟，研磨过 100 目筛。

3. 结果
投加量为 5 g/L、转速 100 rpm、温度 25 摄氏度时，去除率最高。

4. 结论
稻壳生物炭可作为亚甲基蓝废水的低成本吸附材料。
"""


def main() -> None:
    SAMPLES_DIR.mkdir(exist_ok=True)
    (SAMPLES_DIR / "synthetic_paper.pdf").write_bytes(synthetic_paper_pdf())
    (SAMPLES_DIR / "synthetic_experiment_paper.pdf").write_bytes(experiment_paper_pdf())
    (SAMPLES_DIR / "synthetic_meta_rich.pdf").write_bytes(meta_rich_pdf())
    (SAMPLES_DIR / "synthetic_meta_ambiguous.pdf").write_bytes(meta_ambiguous_pdf())
    (SAMPLES_DIR / "synthetic_scanned.pdf").write_bytes(scanned_like_pdf())
    (SAMPLES_DIR / "synthetic_encrypted.pdf").write_bytes(encrypted_pdf())
    (SAMPLES_DIR / "synthetic_corrupt.pdf").write_bytes(b"%PDF-1.7\nthis is not a real body\n")
    (SAMPLES_DIR / "synthetic_empty.pdf").write_bytes(b"")
    (SAMPLES_DIR / "synthetic_notes.docx").write_bytes(not_a_pdf())
    (SAMPLES_DIR / "synthetic_pasted_text.txt").write_text(PASTED_TEXT, encoding="utf-8")
    (SAMPLES_DIR / "synthetic_pasted_zh.txt").write_text(PASTED_TEXT_ZH, encoding="utf-8")
    (SAMPLES_DIR / "synthetic_experiment_zh.txt").write_text(
        PASTED_EXPERIMENT_ZH, encoding="utf-8"
    )
    for path in sorted(SAMPLES_DIR.glob("synthetic_*")):
        print(f"{path.name}: {path.stat().st_size} bytes")


if __name__ == "__main__":
    main()
