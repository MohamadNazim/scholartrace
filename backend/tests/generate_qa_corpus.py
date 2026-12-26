from __future__ import annotations

from pathlib import Path
import fitz
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

OUT_DIR = Path(__file__).resolve().parent / "qa_corpus"


def _human_varied_prose(topic: str, extra_sentences: int = 8, variant: int = 0) -> str:
    pools = [
        [
            f"In {topic}, field deployments rarely behave like laboratory benchmarks.",
            "Sensors drift! Packets drop unpredictably when metal enclosures sit near high-voltage switchgear, and battery chemistry degrades faster in winter.",
            "Over fourteen weeks of rooftop trials across three municipal substations, we logged three distinct failure modes that conventional discrete-event simulators completely missed during pre-deployment validation.",
            "Clock skew widened.",
            "Second, bursty interference forced repeated retransmissions.",
            "Could a simpler local threshold outperform a heavyweight cloud pipeline when cellular backhaul drops out during severe coastal storms?",
            "Our measurements suggest yes—provided calibration runs after every thermal cycle rather than once at factory assembly.",
            "Even then, technicians inspected two outlier units by hand.",
        ],
        [
            f"When evaluating {topic}, practical engineers immediately confront noisy hardware clocks.",
            "Why do static schedules break down during summer heatwaves? Thermal expansion shifts oscillator frequencies faster than naive firmware loops expect.",
            "Last August, three substation gateways rebooted mid-packet and corrupted an entire afternoon of logs before anyone noticed the missing telemetry frames in the regional dashboard.",
            "Watchdogs helped, slightly.",
            "After swapping out the cheap ceramic resonators for temperature-compensated crystals, jitter fell below three milliseconds.",
            "Still, no single hardware fix solves every site.",
            "Coastal towers face salt fog; industrial yards face arc-welding spikes that saturate unshielded analog front-ends.",
            "Maintenance crews now carry spare desiccant packs.",
        ],
        [
            f"Historically, {topic} relied on manual spreadsheets and quarterly site walks.",
            "That worked fine when each feeder carried only four meters, but modern rooftop solar flipped power flows backward every noon.",
            "Operators suddenly noticed voltage sags on cloudy Tuesdays—precisely when passing cumulus clouds shaded half a residential block and forced tap changers to hunt continuously.",
            "We wired twelve loggers.",
            "Raw traces topped four gigabytes per week!",
            "Compressing waveforms on the microcontroller cut cellular bills by seventy percent without losing fault signatures.",
            "Of course, lossy quantization still blurs tiny harmonic ripples above two kilohertz.",
            "Balancing bandwidth against diagnostic fidelity remains an open engineering trade-off.",
        ],
    ]
    base = pools[variant % len(pools)]
    return " ".join(base[:extra_sentences])


def gen_01_clean_ieee_two_col() -> Path:
    path = OUT_DIR / "01_clean_ieee_two_col.pdf"
    doc = BaseDocTemplate(str(path), pagesize=letter)
    col_w = (letter[0] - 1.5 * inch - 0.25 * inch) / 2.0
    frame_l = Frame(0.75 * inch, 0.75 * inch, col_w, letter[1] - 1.5 * inch, id="left")
    frame_r = Frame(0.75 * inch + col_w + 0.25 * inch, 0.75 * inch, col_w, letter[1] - 1.5 * inch, id="right")
    doc.addPageTemplates([PageTemplate(id="two_col", frames=[frame_l, frame_r])])

    styles = getSampleStyleSheet()
    title_s = ParagraphStyle("T", parent=styles["Title"], fontSize=14, leading=16)
    h_s = ParagraphStyle("H", parent=styles["Heading2"], fontSize=10, leading=12, spaceBefore=8, spaceAfter=4)
    b_s = ParagraphStyle("B", parent=styles["Normal"], fontSize=9.2, leading=11.5, spaceAfter=5)

    story = [
        Paragraph("Adaptive Telemetry Compression for Urban Microgrids", title_s),
        Paragraph("Abstract", h_s),
        Paragraph(_human_varied_prose("urban microgrid telemetry", 8, 0) + " We build on prior neural compression studies [1]−[5].", b_s),
        Paragraph("I. I NTRODUCTION", h_s),
        Paragraph("Array index x[0] initializes the buffer. " + _human_varied_prose("grid edge sensing", 8, 1), b_s),
        Paragraph("II. M ETHODOLOGY", h_s),
        Paragraph("We minimize L(θ) = ∑ ||y - f(x)||² (1) across distributed inverters. " + _human_varied_prose("inverter control", 8, 2), b_s),
        Paragraph("III. R ESULTS", h_s),
        Paragraph(_human_varied_prose("empirical microgrid trials", 8, 0), b_s),
        Paragraph("IV. C ONCLUSION", h_s),
        Paragraph(_human_varied_prose("long-horizon microgrid reliability", 8, 1), b_s),
        Paragraph("References", h_s),
        Paragraph('[1] A. Vaswani, N. Shazeer, N. Parmar, "Attention Is All You Need," 2017.', b_s),
        Paragraph('[2] K. He, X. Zhang, S. Ren, and J. Sun, "Deep Residual Learning for Image Recognition," 2016.', b_s),
        Paragraph('[3] H. B. McMahan, E. Moore, and D. Ramage, "Communication-Efficient Learning of Deep Networks from Decentralized Data," 2017.', b_s),
        Paragraph('[4] J. Devlin, M.-W. Chang, K. Lee, and K. Toutanova, "BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding," 2019.', b_s),
        Paragraph('[5] M. Abadi, A. Chu, and I. Goodfellow, "Deep Learning with Differential Privacy," 2016.', b_s),
    ]
    doc.build(story)

    # Overlay a small vector diagram cluster on page 1 so Stage 1 / Policy / V1 must be filtered
    d = fitz.open(str(path))
    p = d[0]
    for dy in (640, 646, 652, 658):
        p.draw_rect(fitz.Rect(70, dy, 175, dy + 16))
    p.insert_text((80, 650), "Stage 1", fontname="hebo", fontsize=8)
    p.insert_text((130, 650), "Policy", fontname="hebo", fontsize=8)
    p.insert_text((160, 650), "V1", fontname="hebo", fontsize=8)
    d.saveIncr()
    d.close()
    return path


def gen_02_clean_apa7_complex() -> Path:
    path = OUT_DIR / "02_clean_apa7_complex.pdf"
    doc = fitz.open()
    p1 = doc.new_page(width=612, height=792)
    p1.insert_text((280, 70), "Abstract", fontname="hebo", fontsize=12)
    p1.insert_text((72, 95), _human_varied_prose("cognitive memory governance", 4), fontsize=10)
    p1.insert_text((240, 145), "1. Legal and Clinical Context", fontname="hebo", fontsize=12)
    p1.insert_text((72, 170), "Case 1: Knight Capital Group (2012)", fontname="hebo", fontsize=10)
    p1.insert_text((72, 190), "Prior work (García-Molina, 2013; Kane & Engle, 2003) and advisories", fontsize=10)
    p1.insert_text((72, 206), "(National Vulnerability Database [NVD], 2025; European Union, 2024)", fontsize=10)
    p1.insert_text((72, 222), "framed oversight. In Moffatt v. Air Canada (2024), liability applied.", fontsize=10)
    p1.insert_text((72, 238), "Clinical biomarkers (Alzheimer, 2022) were also reviewed.", fontsize=10)

    p2 = doc.new_page(width=612, height=792)
    p2.insert_text((265, 70), "References", fontname="hebo", fontsize=12)
    p2.insert_text((72, 100), "Alzheimer, R. (2022). Alzheimer\u2019s disease biomarkers in practice.", fontsize=10)
    p2.insert_text((108, 115), "https://doi.org/10.48550/arXiv.1706.03762", fontsize=10)
    p2.insert_text((72, 140), "European Union. (2024). Regulation (EU) 2024/1689 of the European", fontsize=10)
    p2.insert_text((108, 155), "Parliament. https://eur-lex.europa.eu/eli/reg/2024/1689/oj", fontsize=10)
    p2.insert_text((72, 180), "Garc\u00eda-Molina, H. (2013, October 16). Data provenance in distributed", fontsize=10)
    p2.insert_text((108, 195), "systems. https://doi.org/10.1145/2976749.2978318", fontsize=10)
    p2.insert_text((72, 220), "Kane, M. J., & Engle, R. W. (2003). Working-memory capacity.", fontsize=10)
    p2.insert_text((108, 235), "https://doi.org/10.1037/0096 3445.132.1.47", fontsize=10)
    p2.insert_text((72, 260), "Moffatt v. Air Canada, 2024 BCCRT 149 (B.C. Civ. Resol. Trib. 2024).", fontsize=10)
    p2.insert_text((108, 275), "https://canlii.ca/t/k2vn6", fontsize=10)
    p2.insert_text((72, 300), "National Vulnerability Database. (2025). Annual CVE summary.", fontsize=10)
    p2.insert_text((108, 315), "https://nvd.nist.gov/report", fontsize=10)
    doc.save(str(path))
    doc.close()
    return path


def gen_03_high_plagiarism_verbatim() -> Path:
    path = OUT_DIR / "03_high_plagiarism_verbatim.pdf"
    doc = BaseDocTemplate(str(path), pagesize=letter)
    doc.addPageTemplates([PageTemplate(id="one", frames=[Frame(0.75 * inch, 0.75 * inch, letter[0] - 1.5 * inch, letter[1] - 1.5 * inch)])])
    styles = getSampleStyleSheet()
    h = styles["Heading2"]
    b = ParagraphStyle("B", parent=styles["Normal"], fontSize=10, leading=13, spaceAfter=6)
    story = [
        Paragraph("Abstract", h),
        Paragraph(
            "The dominant sequence transduction models are based on complex recurrent or convolutional neural networks that include an encoder and a decoder. "
            "The best performing models also connect the encoder and decoder through an attention mechanism. "
            "We propose a new simple network architecture, the Transformer, based solely on attention mechanisms, dispensing with recurrence and convolutions entirely.",
            b,
        ),
        Paragraph("1. Introduction", h),
        Paragraph(
            "Deeper neural networks are more difficult to train. "
            "We present a residual learning framework to ease the training of networks that are substantially deeper than those used previously. "
            "We explicitly reformulate the layers as learning residual functions with reference to the layer inputs, instead of learning unreferenced functions. "
            "Modern mobile devices have access to a wealth of data suitable for learning models, which in turn can greatly improve the user experience on the device [1], [2], [3].",
            b,
        ),
        Paragraph("References", h),
        Paragraph('[1] A. Vaswani et al., "Attention Is All You Need," 2017, doi: 10.48550/arXiv.1706.03762.', b),
        Paragraph('[2] K. He et al., "Deep Residual Learning for Image Recognition," 2016, doi: 10.1109/CVPR.2016.90.', b),
        Paragraph('[3] H. B. McMahan et al., "Communication-Efficient Learning of Deep Networks from Decentralized Data," 2017, doi: 10.48550/arXiv.1602.05629.', b),
    ]
    doc.build(story)
    return path


def gen_04_full_ai_generated() -> Path:
    path = OUT_DIR / "04_full_ai_generated.pdf"
    ai_para = (
        "In the rapidly evolving landscape of modern computational paradigms, this transformative framework "
        "unequivocally establishes a holistic and synergistic foundation for next-generation enterprise systems. "
        "By seamlessly integrating unprecedented optimization pipelines, the proposed architecture paves the way "
        "for scalable deployment across multifaceted operational environments. Furthermore, this comprehensive "
        "methodology bridges the critical chasm between theoretical robustness and practical reliability, serving "
        "as a testament to algorithmic efficiency. Delving into the intricate tapestry of distributed inference, "
        "empirical evaluations consistently demonstrate superior convergence and enhanced adaptability."
    )
    doc = BaseDocTemplate(str(path), pagesize=letter)
    doc.addPageTemplates([PageTemplate(id="one", frames=[Frame(0.75 * inch, 0.75 * inch, letter[0] - 1.5 * inch, letter[1] - 1.5 * inch)])])
    styles = getSampleStyleSheet()
    story = [
        Paragraph("Abstract", styles["Heading2"]),
        Paragraph(ai_para, styles["Normal"]),
        Paragraph("1. Introduction", styles["Heading2"]),
        Paragraph(ai_para, styles["Normal"]),
        Paragraph("2. Methodology", styles["Heading2"]),
        Paragraph(ai_para, styles["Normal"]),
        Paragraph("3. Conclusion", styles["Heading2"]),
        Paragraph(ai_para, styles["Normal"]),
    ]
    doc.build(story)
    return path


def gen_05_mixed_human_plus_ai_section() -> Path:
    path = OUT_DIR / "05_mixed_human_plus_ai_section.pdf"
    ai_sec = (
        "In the rapidly evolving landscape of modern computational paradigms, this transformative framework "
        "unequivocally establishes a holistic and synergistic foundation for next-generation systems. "
        "By seamlessly integrating unprecedented optimization pipelines, the proposed architecture paves the way "
        "for scalable deployment across multifaceted operational environments. Furthermore, this comprehensive "
        "methodology bridges the critical chasm between theoretical robustness and practical reliability, serving "
        "as a testament to algorithmic efficiency. Delving into the intricate tapestry of distributed inference, "
        "empirical evaluations consistently demonstrate superior convergence and enhanced adaptability across nodes. "
        "Consequently, these findings underscore the transformative potential of holistic architectural design."
    )
    doc = BaseDocTemplate(str(path), pagesize=letter)
    doc.addPageTemplates([PageTemplate(id="one", frames=[Frame(0.75 * inch, 0.75 * inch, letter[0] - 1.5 * inch, letter[1] - 1.5 * inch)])])
    styles = getSampleStyleSheet()
    story = [
        Paragraph("1. Introduction", styles["Heading2"]),
        Paragraph(_human_varied_prose("acoustic sensor calibration", 8, 0) + " " + _human_varied_prose("field noise", 5, 1), styles["Normal"]),
        Paragraph("2. Background", styles["Heading2"]),
        Paragraph(_human_varied_prose("hardware timing jitter", 8, 1) + " " + _human_varied_prose("battery drift", 5, 2), styles["Normal"]),
        Paragraph("3. Experiments", styles["Heading2"]),
        Paragraph(_human_varied_prose("outdoor enclosure testing", 8, 2) + " " + _human_varied_prose("manual inspection", 5, 0), styles["Normal"]),
        Paragraph("4. Discussion", styles["Heading2"]),
        Paragraph(ai_sec, styles["Normal"]),
        Paragraph("5. Conclusion", styles["Heading2"]),
        Paragraph(_human_varied_prose("maintenance schedules", 8, 0) + " " + _human_varied_prose("seasonal calibration", 5, 2), styles["Normal"]),
    ]
    doc.build(story)
    return path


def gen_06_ghost_and_real_venue_citations() -> Path:
    path = OUT_DIR / "06_ghost_and_real_venue_citations.pdf"
    doc = BaseDocTemplate(str(path), pagesize=letter)
    doc.addPageTemplates([PageTemplate(id="one", frames=[Frame(0.75 * inch, 0.75 * inch, letter[0] - 1.5 * inch, letter[1] - 1.5 * inch)])])
    styles = getSampleStyleSheet()
    story = [
        Paragraph("Abstract", styles["Heading2"]),
        Paragraph("We audit real conference venues alongside fabricated citations.", styles["Normal"]),
        Paragraph("1. Introduction", styles["Heading2"]),
        Paragraph(
            "Prior work (Orseau & Armstrong, 2016; Schlatter et al., 2026; Sethi et al., 2022) and "
            "statistical tools (R Core Team, 2024) were combined with a fabricated citation (Ghost, 2026) "
            "and an uncited claim (FakeAuthor, 2099).",
            styles["Normal"],
        ),
        Paragraph("References", styles["Heading2"]),
        Paragraph("Ghost, A. (2026). Fabricated journal study. Journal of Testing, 1(1), 1-5. https://doi.org/10.1109/FAKE.2026.000001", styles["Normal"]),
        Paragraph("Orseau, L., & Armstrong, S. (2016). Safely interruptible agents. https://auai.org/uai2016/proceedings/papers/68.pdf", styles["Normal"]),
        Paragraph("R Core Team. (2024). R: A language and environment for statistical computing. https://cran.r-project.org/", styles["Normal"]),
        Paragraph("Schlatter, J., Weinstein-Raun, B., & Ladish, J. (2026). Incomplete tasks induce shutdown resistance in some frontier LLMs. https://openreview.net/forum?id=e4bTTqUnJH", styles["Normal"]),
        Paragraph("Sethi, R., et al. (2022). Fine-grained isolation in cloud runtimes. https://www.usenix.org/conference/osdi22/presentation/sethi", styles["Normal"]),
        Paragraph("Unused, Z. (2021). Completely unused reference entry. https://doi.org/10.48550/arXiv.1706.03762", styles["Normal"]),
    ]
    doc.build(story)
    return path


def gen_07_self_match_published() -> Path:
    path = OUT_DIR / "07_self_match_published.pdf"
    doc = BaseDocTemplate(str(path), pagesize=letter)
    doc.addPageTemplates([PageTemplate(id="one", frames=[Frame(0.75 * inch, 0.75 * inch, letter[0] - 1.5 * inch, letter[1] - 1.5 * inch)])])
    styles = getSampleStyleSheet()
    story = [
        Paragraph("Attention Is All You Need", styles["Title"]),
        Paragraph("Abstract", styles["Heading2"]),
        Paragraph(
            "The dominant sequence transduction models are based on complex recurrent or convolutional neural networks that include an encoder and a decoder. "
            "The best performing models also connect the encoder and decoder through an attention mechanism.",
            styles["Normal"],
        ),
        Paragraph("1. Introduction", styles["Heading2"]),
        Paragraph(_human_varied_prose("self-attention ablation studies", 8), styles["Normal"]),
    ]
    doc.build(story)
    return path


def gen_08_arxiv_stamp_tables_figures() -> Path:
    path = OUT_DIR / "08_arxiv_stamp_tables_figures.pdf"
    doc = BaseDocTemplate(str(path), pagesize=letter)
    doc.addPageTemplates([PageTemplate(id="one", frames=[Frame(0.9 * inch, 0.75 * inch, letter[0] - 1.65 * inch, letter[1] - 1.5 * inch)])])
    styles = getSampleStyleSheet()
    tbl = Table(
        [
            ["Model", "Latency (ms)", "Accuracy (%)"],
            ["Baseline", "42.1", "91.4"],
            ["Proposed", "18.3", "94.8"],
        ],
        colWidths=[1.8 * inch, 1.4 * inch, 1.4 * inch],
    )
    tbl.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.75, colors.grey)]))
    story = [
        Paragraph("Abstract", styles["Heading2"]),
        Paragraph(_human_varied_prose("edge telemetry", 4) + ' "Direct quoted benchmark protocol in this study."', styles["Normal"]),
        Paragraph("1. Methodology", styles["Heading2"]),
        Paragraph("We optimize L(θ) = ∑ ||y - f(x)||² (1) across devices. " + _human_varied_prose("device profiling", 5), styles["Normal"]),
        Paragraph("Table 1: Latency and accuracy comparison.", styles["Normal"]),
        tbl,
        Spacer(1, 10),
        Paragraph("Figure 1: System pipeline overview.", styles["Normal"]),
    ]
    doc.build(story)

    # Add 90-degree vertical arXiv stamp + running header/footer
    d = fitz.open(str(path))
    p = d[0]
    p.insert_text((20, 480), "arXiv:2406.03231v5 [eess.SY] 29 Sep 2025", fontsize=9, rotate=90)
    p.insert_text((72, 25), "RUNNING HEADER: EDGE TELEMETRY", fontsize=8)
    p.insert_text((300, 765), "1", fontsize=8)
    d.saveIncr()
    d.close()
    return path


def gen_09_edge_minimal_and_corrupt() -> list[Path]:
    p_min = OUT_DIR / "09_edge_minimal.pdf"
    doc = fitz.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((72, 90), "Abstract", fontname="hebo", fontsize=12)
    page.insert_text((72, 115), "This very short draft contains only thirty-five words total so it must trigger honest N/A states across originality, AI stylometry, and citation health without ever showing a fake 100 percent.", fontsize=10)
    doc.save(str(p_min))
    doc.close()

    p_corrupt = OUT_DIR / "09b_corrupt.pdf"
    p_corrupt.write_bytes(b"%PDF-1.4\n\x00\xffCORRUPT_BINARY_STREAM_INVALID_XREF")

    p_txt = OUT_DIR / "09c_not_a_pdf.txt"
    p_txt.write_text("This is a plain text file pretending to be uploaded.", encoding="utf-8")
    return [p_min, p_corrupt, p_txt]


def gen_10_long_stress_30pages() -> Path:
    path = OUT_DIR / "10_long_stress_30pages.pdf"
    doc = BaseDocTemplate(str(path), pagesize=letter)
    doc.addPageTemplates([PageTemplate(id="one", frames=[Frame(0.75 * inch, 0.75 * inch, letter[0] - 1.5 * inch, letter[1] - 1.5 * inch)])])
    styles = getSampleStyleSheet()
    story = [Paragraph("Abstract", styles["Heading2"]), Paragraph(_human_varied_prose("large-scale stress benchmark", 6), styles["Normal"])]
    for sec_i in range(1, 29):
        story.append(Paragraph(f"{sec_i}. Section {sec_i} Analysis", styles["Heading2"]))
        for _ in range(4):
            story.append(Paragraph(_human_varied_prose(f"subsystem {sec_i}", 8) + f" See [{(sec_i % 40) + 1}].", styles["Normal"]))
    story.append(Paragraph("References", styles["Heading2"]))
    dois = [
        "10.48550/arXiv.1706.03762",
        "10.1109/CVPR.2016.90",
        "10.48550/arXiv.1602.05629",
        "10.18653/v1/N19-1423",
        "10.1145/2976749.2978318",
    ]
    for r_i in range(1, 43):
        d = dois[(r_i - 1) % len(dois)]
        story.append(Paragraph(f'[{r_i}] A. Researcher, "Stress Paper {r_i}," 2020, doi: {d}.', styles["Normal"]))
    doc.build(story)
    return path


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    files = [
        gen_01_clean_ieee_two_col(),
        gen_02_clean_apa7_complex(),
        gen_03_high_plagiarism_verbatim(),
        gen_04_full_ai_generated(),
        gen_05_mixed_human_plus_ai_section(),
        gen_06_ghost_and_real_venue_citations(),
        gen_07_self_match_published(),
        gen_08_arxiv_stamp_tables_figures(),
        *gen_09_edge_minimal_and_corrupt(),
        gen_10_long_stress_30pages(),
    ]
    for f in files:
        print("Generated:", f.name, f.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
