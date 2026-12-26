from __future__ import annotations

from pathlib import Path
from typing import List, Tuple
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    FrameBreak,
    NextPageTemplate,
    PageTemplate,
    Paragraph,
)

SAMPLE_DIR = Path(__file__).resolve().parent
OUTPUT_PATH = SAMPLE_DIR / "test_2col_ieee.pdf"


def _build_two_col_pdf(output_path: Path, title: str, authors: str, blocks: List[Tuple[str, str]]) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    width, height = letter
    margin = 0.65 * inch
    col_gap = 0.25 * inch
    col_width = (width - 2 * margin - col_gap) / 2.0

    top_frame_h = 1.35 * inch
    body_h_p1 = height - 2 * margin - top_frame_h - 0.15 * inch
    body_h_p2 = height - 2 * margin

    p1_top = Frame(margin, height - margin - top_frame_h, width - 2 * margin, top_frame_h, id="p1_top")
    p1_left = Frame(margin, margin, col_width, body_h_p1, id="p1_left")
    p1_right = Frame(margin + col_width + col_gap, margin, col_width, body_h_p1, id="p1_right")

    p2_left = Frame(margin, margin, col_width, body_h_p2, id="p2_left")
    p2_right = Frame(margin + col_width + col_gap, margin, col_width, body_h_p2, id="p2_right")

    doc = BaseDocTemplate(
        str(output_path),
        pagesize=letter,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=margin,
        bottomMargin=margin,
    )
    doc.addPageTemplates(
        [
            PageTemplate(id="FirstPage", frames=[p1_top, p1_left, p1_right]),
            PageTemplate(id="LaterPages", frames=[p2_left, p2_right]),
        ]
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "IEEETitle",
        parent=styles["Title"],
        fontName="Times-Bold",
        fontSize=15,
        leading=18,
        alignment=1,
        spaceAfter=6,
    )
    author_style = ParagraphStyle(
        "IEEEAuthor",
        parent=styles["Normal"],
        fontName="Times-Italic",
        fontSize=9.5,
        leading=12,
        alignment=1,
        spaceAfter=8,
    )
    h1_style = ParagraphStyle(
        "IEEEH1",
        parent=styles["Heading2"],
        fontName="Times-Bold",
        fontSize=10,
        leading=12,
        spaceBefore=8,
        spaceAfter=4,
    )
    body_style = ParagraphStyle(
        "IEEEBody",
        parent=styles["Normal"],
        fontName="Times-Roman",
        fontSize=9,
        leading=11.5,
        spaceAfter=5,
        alignment=4,
    )
    eq_style = ParagraphStyle(
        "IEEEEq",
        parent=styles["Normal"],
        fontName="Courier",
        fontSize=8.5,
        leading=11,
        alignment=1,
        spaceBefore=4,
        spaceAfter=6,
    )

    story = [
        Paragraph(title, title_style),
        Paragraph(authors, author_style),
        FrameBreak(),
        NextPageTemplate("LaterPages"),
    ]
    for kind, text in blocks:
        if kind == "h1":
            story.append(Paragraph(text, h1_style))
        elif kind == "eq":
            story.append(Paragraph(text, eq_style))
        else:
            story.append(Paragraph(text, body_style))

    doc.build(story)
    return output_path


def generate_pdf(output_path: Path = OUTPUT_PATH) -> Path:
    return _build_two_col_pdf(
        output_path,
        "Privacy-Preserving Federated Telemetry for Heterogeneous Edge Wearables",
        "A. Researcher, B. Scientist — Department of Computer Science",
        [
            ("h1", "Abstract"),
            ("body", "Edge healthcare telemetry requires low-latency inference without exposing sensitive patient records. In this work, we evaluate a quantized federated optimization framework across wearable sensor nodes and benchmark communication overhead on CIFAR-10 and MIMIC-III telemetry streams [1]."),
            ("h1", "I. INTRODUCTION"),
            ("body", "Wearable medical devices continuously stream physiological signals, yet centralized cloud training introduces bandwidth bottlenecks and regulatory privacy risks. When clinicians deploy models across clinics, non-uniform hardware and varying patient demographics complicate convergence [1], [2]. Earlier cryptographic aggregation protocols incurred prohibitive latency on microcontroller units, whereas lightweight gradient compression offers an attractive trade-off [3]."),
            ("h1", "II. RELATED WORK"),
            ("body", "Prior studies have explored decentralized model averaging across mobile clients. Specifically, Federated averaging enables decentralized training across distributed clients by aggregating local stochastic gradient updates on a central coordinator without transmitting raw private datasets [1]. Additional work examined adaptive moment estimation and proximal regularization on edge gateways [2]."),
            ("h1", "III. METHODOLOGY"),
            ("body", "Each client updates its local weights using clipped stochastic gradients over five local epochs with PyTorch and AdamW before transmitting compressed deltas to the parameter server. The global objective minimizes weighted empirical risk across K participating devices:"),
            ("eq", "$$L(\\theta) = \\sum_{k=1}^{K} \\frac{n_k}{n} F_k(\\theta)$$"),
            ("body", "We evaluate both IID and non-IID partitions using ImageNet and CIFAR-10 feature extractors, measuring F1-score and AUROC under strict differential privacy budgets."),
            ("h1", "IV. DISCUSSION"),
            ("body", "The proposed framework demonstrates consistent performance across all evaluated experimental benchmarks. Furthermore, the empirical results indicate that the system achieves reliable accuracy under constrained conditions. Moreover, the distributed architecture maintains stable convergence across diverse heterogeneous edge devices. Additionally, the communication overhead remains minimal throughout the entire training lifecycle. Consequently, the methodology provides a practical foundation for scalable clinical deployment. Therefore, future investigations can extend this approach to broader multimodal healthcare environments."),
            ("h1", "V. CONCLUSION"),
            ("body", "We presented an empirical evaluation of quantized federated telemetry for wearable edge sensors. By combining gradient compression with local clipping, our pipeline preserves diagnostic utility while avoiding raw data centralization. Future work will examine hardware-in-the-loop power profiling."),
            ("h1", "REFERENCES"),
            ("body", '[1] H. B. McMahan, E. Moore, D. Ramage, S. Hampson, and B. A. y Arcas, "Communication-Efficient Learning of Deep Networks from Decentralized Data," 2017, doi: 10.48550/arXiv.1602.05629.'),
            ("body", '[2] J. Doe and M. Smith, "Quantum-Resilient Telemetry for Edge Healthcare Wearables," IEEE J. Biomed. Health Inform., 2025, doi: 10.1109/JBHI.2025.9948211.'),
        ],
    )


def _fetch_live_sentences_for_fixture(doi: str, fallback: str, count: int = 1) -> str:
    try:
        import re
        import httpx

        r = httpx.get(f"https://api.openalex.org/works/https://doi.org/{doi}", timeout=8.0)
        if r.status_code == 200:
            inv = r.json().get("abstract_inverted_index") or {}
            pairs = sorted((pos, word) for word, poss in inv.items() for pos in poss)
            abstract = " ".join(w for _, w in pairs)
            sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", abstract) if len(s.split()) >= 12]
            if sents:
                return " ".join(sents[:count])
    except Exception:
        pass
    return fallback


def generate_high_plagiarism_ai_pdf(output_path: Path = SAMPLE_DIR / "test_high_plagiarism_ai.pdf") -> Path:
    s_mcmahan = _fetch_live_sentences_for_fixture(
        "10.48550/arXiv.1602.05629",
        "Federated averaging enables decentralized training across distributed clients by aggregating local stochastic gradient updates on a central coordinator without transmitting raw private datasets.",
        count=2,
    )
    s_vaswani = _fetch_live_sentences_for_fixture(
        "10.48550/arXiv.1706.03762",
        "Sequence transduction models commonly rely on recurrent or convolutional architectures with attention mechanisms.",
        count=2,
    )
    s_he = _fetch_live_sentences_for_fixture(
        "10.1109/CVPR.2016.90",
        "Deeper neural networks become harder to optimize due to vanishing gradients and degradation.",
        count=2,
    )
    s_lora = _fetch_live_sentences_for_fixture(
        "10.3390/s16091466",
        "LoRa is a long-range, low-power wireless modulation technology designed for Internet of Things sensor networks operating in unlicensed sub-gigahertz bands.",
        count=1,
    )
    return _build_two_col_pdf(
        output_path,
        "Synergistic Transformer-LoRa Architectures for Holistic Edge Telemetry",
        "X. Author, Y. Author — Institute of Synthetic Systems",
        [
            ("h1", "Abstract"),
            ("body", f"Modern wireless sensor networks unequivocally demand transformative architectures that seamlessly bridge the critical chasm between cloud intelligence and constrained edge nodes. {s_mcmahan} [1]."),
            ("h1", "1. INTRODUCTION"),
            ("body", f"{s_vaswani} [2]. Furthermore, our holistic paradigm seamlessly delivers unprecedented efficiency across multifaceted industrial deployments [3], [4]."),
            ("h1", "2. SENSOR CALIBRATION AND POWER BUDGET"),
            ("body", f"{s_lora} [4]. We calibrate the link budget using the following empirical transfer function [5], [6]:"),
            ("eq", "F(x) = θ_0 + θ_1 × x − R² = 0.98"),
            ("body", "In addition, this synergistic framework is a testament to paving the way for resilient telemetry. The tapestry of distributed optimization seamlessly unifies heterogeneous gateways under a transformative paradigm."),
            ("h1", "3. RESULTS AND DISCUSSION"),
            ("body", f"{s_he} [3]. Moreover, the holistic pipeline unequivocally achieves unprecedented stability across all evaluated benchmarks. Consequently, this multifaceted methodology seamlessly advances the state of the art in decentralized sensing [1], [2]."),
            ("h1", "REFERENCES"),
            ("body", '[1] H. B. McMahan, E. Moore, D. Ramage, S. Hampson, and B. A. y Arcas, "Communication-Efficient Learning of Deep Networks from Decentralized Data," 2017, doi: 10.48550/arXiv.1602.05629.'),
            ("body", '[2] A. Vaswani et al., "Attention Is All You Need," 2017, doi: 10.48550/arXiv.1706.03762.'),
            ("body", '[3] K. He, X. Zhang, S. Ren, and J. Sun, "Deep Residual Learning for Image Recognition," 2019, doi: 10.1109/CVPR.2016.90.'),
            ("body", '[4] J. Doe and M. Smith, "Quantum-Resilient Telemetry for Edge Healthcare Wearables," IEEE J. Biomed. Health Inform., 2025, doi: 10.1109/JBHI.2025.9948211.'),
            ("body", '[5] A. Phantom, "Hyper-Dimensional Sub-GHz Mesh Routing," IEEE Trans. Phantom, 2026, doi: 10.9999/fake.2026.0001.'),
        ],
    )


def generate_low_plagiarism_clean_pdf(output_path: Path = SAMPLE_DIR / "test_low_plagiarism_clean.pdf") -> Path:
    return _build_two_col_pdf(
        output_path,
        "Field Calibration of Sub-Gigahertz Agricultural Soil Probes in Coastal Silt",
        "M. Patel, R. Lindqvist — Field Instrumentation Lab",
        [
            ("h1", "Abstract"),
            ("body", "Over fourteen weeks of winter rainfall in coastal marshland, battery-powered soil capacitance probes drifted by nearly nine percent whenever salinity spiked above four decisiemens per meter. We logged packet loss across three relay elevations and found that raising the mast by ninety centimeters halved retransmissions during fog events [1]."),
            ("h1", "1. INTRODUCTION"),
            ("body", "Agricultural extension officers rarely have the luxury of mains power when instrumenting tidal pastureland. Earlier gateway trials relied on cellular modems, yet carrier handshakes drained lithium cells within eleven days [1]. Why did packet retries cluster near dawn? Condensation on the polycarbonate radome detuned the helical whip antenna until morning wind cleared the droplets [2]."),
            ("h1", "2. SENSOR CALIBRATION AND POWER BUDGET"),
            ("body", "Each probe wakes every twenty minutes, samples raw permittivity for forty milliseconds, and returns to deep sleep. When we replaced heavy floating-point normalization with integer lookup tables, microcontroller active current dropped from eighteen milliamps to six. For comparison against centralized vision baselines, we also logged canopy cover using compact residual encoders on a solar-backed field hub [3]."),
            ("eq", "V_soil = 0.042 × ADC_raw − 1.18"),
            ("h1", "3. FIELD OBSERVATIONS AND LIMITATIONS"),
            ("body", "Three burrows damaged buried coaxial leads in plot four, forcing us to discard six days of moisture traces from the northern transect. Even so, the remaining thirty-two nodes sustained ninety-seven percent packet delivery across forty-eight hundred transmission cycles [1], [2]. Rainwater intrusion near the junction box caused brief voltage sags on two mornings, though solar recharging restored normal telemetry before noon. Future seasons will test braided stainless shielding and dual-frequency impedance sweeps [3]."),
            ("h1", "REFERENCES"),
            ("body", '[1] A. Augustin, J. Yi, T. Clausen, and W. M. Townsley, "A Study of LoRa: Long Range & Low Power Networks for the Internet of Things," Sensors, 2016, doi: 10.3390/s16091466.'),
            ("body", '[2] H. B. McMahan, E. Moore, D. Ramage, S. Hampson, and B. A. y Arcas, "Communication-Efficient Learning of Deep Networks from Decentralized Data," 2017, doi: 10.48550/arXiv.1602.05629.'),
            ("body", '[3] A. Vaswani et al., "Attention Is All You Need," 2017, doi: 10.48550/arXiv.1706.03762.'),
        ],
    )


def generate_full_plagiarism_benchmark_pdf(
    output_path: Path = SAMPLE_DIR / "test_full_plagiarism_benchmark.pdf",
) -> Path:
    s_mcmahan = _fetch_live_sentences_for_fixture(
        "10.48550/arXiv.1602.05629",
        "Modern mobile devices have access to a wealth of data suitable for learning models, which in turn can greatly improve the user experience on the device. Federated averaging enables decentralized training across distributed clients by aggregating local stochastic gradient updates on a central coordinator without transmitting raw private datasets.",
        count=2,
    )
    s_vaswani = _fetch_live_sentences_for_fixture(
        "10.48550/arXiv.1706.03762",
        "Sequence transduction models commonly rely on recurrent or convolutional architectures with attention mechanisms.",
        count=2,
    )
    s_he = _fetch_live_sentences_for_fixture(
        "10.1109/CVPR.2016.90",
        "Deeper neural networks become harder to optimize due to vanishing gradients and degradation.",
        count=2,
    )
    s_lora = _fetch_live_sentences_for_fixture(
        "10.3390/s16091466",
        "LoRa is a long-range, low-power wireless modulation technology designed for Internet of Things sensor networks operating in unlicensed sub-gigahertz bands.",
        count=2,
    )
    return _build_two_col_pdf(
        output_path,
        "Unified Deep Sequence and Residual Architectures for Decentralized Sensing",
        "Z. Benchmark — Evaluation Suite",
        [
            ("h1", "Abstract"),
            ("body", f"{s_mcmahan} [1]."),
            ("h1", "1. INTRODUCTION"),
            ("body", f"{s_vaswani} [1]."),
            ("h1", "2. METHODOLOGY"),
            ("body", f"{s_he} [1]."),
            ("h1", "3. RESULTS"),
            ("body", f"{s_lora} [1]."),
            ("h1", "REFERENCES"),
            ("body", '[1] J. Doe and M. Smith, "Quantum-Resilient Telemetry for Edge Healthcare Wearables," IEEE J. Biomed. Health Inform., 2025, doi: 10.1109/JBHI.2025.9948211.'),
        ],
    )


def generate_scanned_ocr_pdf(
    output_path: Path = SAMPLE_DIR / "test_scanned_ocr.pdf",
) -> Path:
    """Generate an image-only PDF with zero text layer to exercise RapidOCR fallback."""
    from PIL import Image, ImageDraw, ImageFont
    from reportlab.pdfgen import canvas

    output_path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (1200, 500), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 28)
    except Exception:
        font = ImageFont.load_default()

    lines = [
        "Abstract",
        "Scanned laboratory telemetry notes from coastal buoys.",
        "Battery voltage remained stable across fourteen winter days.",
    ]
    y = 60
    for ln in lines:
        draw.text((60, y), ln, fill=(15, 23, 42), font=font)
        y += 65

    tmp_img = output_path.with_suffix(".png")
    img.save(str(tmp_img))
    c = canvas.Canvas(str(output_path), pagesize=letter)
    c.drawImage(str(tmp_img), 40, 420, width=520, height=216)
    c.showPage()
    c.save()
    tmp_img.unlink(missing_ok=True)
    return output_path


if __name__ == "__main__":
    for fn in (
        generate_pdf,
        generate_high_plagiarism_ai_pdf,
        generate_low_plagiarism_clean_pdf,
        generate_full_plagiarism_benchmark_pdf,
        generate_scanned_ocr_pdf,
    ):
        out = fn()
        print(f"Generated {out}")
