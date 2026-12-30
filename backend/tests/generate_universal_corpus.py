from __future__ import annotations

import io
from pathlib import Path

import fitz
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

OUT_DIR = Path(__file__).resolve().parent / "universal_corpus"


def _human_varied_prose(topic: str, count: int = 8, variant: int = 0) -> str:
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
    return " ".join(pools[variant % len(pools)][:count])


def _build_single_col(name: str, story: list) -> Path:
    path = OUT_DIR / name
    doc = BaseDocTemplate(str(path), pagesize=letter)
    doc.addPageTemplates(
        [PageTemplate(id="one", frames=[Frame(0.75 * inch, 0.75 * inch, letter[0] - 1.5 * inch, letter[1] - 1.5 * inch)])]
    )
    doc.build(story)
    return path


def _hanging_ref_style(styles) -> ParagraphStyle:
    return ParagraphStyle(
        "HangRef",
        parent=styles["Normal"],
        fontSize=9.5,
        leading=12.5,
        leftIndent=24,
        firstLineIndent=-24,
        spaceAfter=4,
    )


def gen_01_ieee_two_col_strict() -> Path:
    path = OUT_DIR / "01_ieee_two_col_strict.pdf"
    doc = BaseDocTemplate(str(path), pagesize=letter)
    col_w = (letter[0] - 1.5 * inch - 0.25 * inch) / 2.0
    frame_l = Frame(0.75 * inch, 0.75 * inch, col_w, letter[1] - 1.5 * inch, id="left")
    frame_r = Frame(0.75 * inch + col_w + 0.25 * inch, 0.75 * inch, col_w, letter[1] - 1.5 * inch, id="right")
    doc.addPageTemplates([PageTemplate(id="two_col", frames=[frame_l, frame_r])])
    styles = getSampleStyleSheet()
    title_s = ParagraphStyle("T", parent=styles["Title"], fontName="Times-Roman", fontSize=14, leading=16)
    h_s = ParagraphStyle("H", parent=styles["Heading2"], fontName="Times-Bold", fontSize=10, leading=12, spaceBefore=6, spaceAfter=3)
    b_s = ParagraphStyle("B", parent=styles["Normal"], fontName="Times-Roman", fontSize=9.2, leading=11.5, spaceAfter=5)

    story = [
        Paragraph("Adaptive Telemetry Compression for Urban Microgrids", title_s),
        Paragraph("Jane Doe, Department of Electrical Engineering, State University (jdoe@example.edu)", b_s),
        Paragraph("Abstract", h_s),
        Paragraph(_human_varied_prose("urban microgrid telemetry", 8, 0) + " Prior neural compression works [1]\u2212[5] inform our design.", b_s),
        Paragraph("Index Terms—microgrids, telemetry, quantization, federated sensors.", b_s),
        Paragraph("I. I NTRODUCTION", h_s),
        Paragraph("State vector x[0] initializes the Kalman filter at t=0. " + _human_varied_prose("substation monitoring", 8, 1) + " Refer to Figure 1 and Table 1.", b_s),
        Paragraph("Stage 1", ParagraphStyle("D1", fontName="Helvetica-Bold", fontSize=8)),
        Paragraph("Policy", ParagraphStyle("D2", fontName="Helvetica-Bold", fontSize=8)),
        Paragraph("V1", ParagraphStyle("D3", fontName="Helvetica-Bold", fontSize=8)),
        Paragraph("Fig. 1: Sensor telemetry pipeline overview.", b_s),
        Paragraph("II. M ETHODOLOGY", h_s),
        Paragraph(_human_varied_prose("harmonic quantization", 8, 2) + " Signal SNR = 10 log10(P_sig / P_noise) remains above 24 dB.", b_s),
        Paragraph("III. R ESULTS AND DISCUSSION", h_s),
        Paragraph("Table 1 summarizes latency across feeders. " + _human_varied_prose("feeder diagnostics", 7, 0), b_s),
        Paragraph("Table 1: Feeder Latency Summary.", b_s),
        Table([["Feeder", "Latency"], ["F-01", "4.1 ms"]], colWidths=[1.1 * inch, 1.1 * inch], style=TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black)])),
        Paragraph("IV. C ONCLUSIONS AND LIMITATIONS", h_s),
        Paragraph("Future work will address seasonal battery degradation.", b_s),
        Paragraph("References", h_s),
        Paragraph('[1] A. Vaswani, N. Shazeer, N. Parmar, "Attention Is All You Need," 2017.', b_s),
        Paragraph('[2] K. He, X. Zhang, S. Ren, and J. Sun, "Deep Residual Learning for Image Recognition," 2016.', b_s),
        Paragraph('[3] H. B. McMahan, E. Moore, and D. Ramage, "Communication-Efficient Learning of Deep Networks from Decentralized Data," 2017.', b_s),
        Paragraph('[4] A. Augustin, J. Yi, T. Clausen, and W. Townsley, "A Study of LoRa: Long Range & Low Power Networks for the Internet of Things," 2016.', b_s),
        Paragraph('[5] M. Abadi, A. Chu, and I. Goodfellow, "Deep Learning with Differential Privacy," 2016.', b_s),
    ]
    doc.build(story)
    return path


def gen_02_apa7_social_science_complex() -> Path:
    styles = getSampleStyleSheet()
    h = styles["Heading2"]
    b = ParagraphStyle("B", parent=styles["Normal"], fontSize=10, leading=13, spaceAfter=6)
    rh = _hanging_ref_style(styles)
    story = [
        Paragraph("Algorithmic Accountability in Socio-Technical Governance", styles["Title"]),
        Paragraph("Alex Morgan, School of Information, Metro University (amorgan@example.edu)", b),
        Paragraph("Abstract", h),
        Paragraph(_human_varied_prose("algorithmic governance", 7, 0), b),
        Paragraph("Introduction", h),
        Paragraph(
            "Vulnerability tracking relies on the National Vulnerability Database (NVD, 2025) and transformer architectures (Vaswani et al., 2017; He et al., 2016). "
            "Clinical cognitive benchmarks follow Stroop interference studies (MacLeod, 1991) and dementia biomarker work (Alzheimer, 2022). "
            "In Moffatt v. Air Canada (2024), consumer liability for automated chatbots was affirmed, alongside statutory guardrails from European Union (2024) and provenance theory by García-Molina (2013).",
            b,
        ),
        Paragraph("Case 1: Knight Capital Group (2012)", styles["Heading3"]),
        Paragraph(_human_varied_prose("automated trading safeguards", 7, 1), b),
        Paragraph("References", h),
        Paragraph("Alzheimer, R. (2022). Alzheimer\u2019s disease biomarkers in practice. Journal of Clinical Neurology, 14(2), 45\u201359. https://doi.org/10.48550/arXiv.1706.03762", rh),
        Paragraph("European Union. (2024). Regulation (EU) 2024/1689 of the European Parliament and of the Council (Artificial Intelligence Act). Official Journal of the European Union. https://eur-lex.europa.eu/eli/reg/2024/1689/oj", rh),
        Paragraph("García-Molina, H. (2013, October 16). Data provenance in distributed systems. Communications of the ACM, 56(10), 74\u201382. https://doi.org/10.1145/2976749.2978318", rh),
        Paragraph("He, K., Zhang, X., Ren, S., & Sun, J. (2016). Deep residual learning for image recognition. IEEE CVPR. https://doi.org/10.1109/CVPR.2016.90", rh),
        Paragraph("MacLeod, C. M. (1991). Half a century of research on the Stroop effect: An integrative review. Psychological Bulletin, 109(2), 163\u2013203. https://doi.org/10.1037/0033-2909.109.2.163", rh),
        Paragraph("Moffatt v. Air Canada, 2024 BCCRT 149 (B.C. Civ. Resol. Trib. 2024).", rh),
        Paragraph("National Vulnerability Database. (2025). National vulnerability database metrics and CVE feed. NIST. https://nvd.nist.gov/", rh),
        Paragraph("Vaswani, A., Shazeer, N., Parmar, N., Uszkoreit, J., Jones, L., Gomez, A. N., Kaiser, L., & Polosukhin, I. (2017). Attention is all you need. Advances in Neural Information Processing Systems. https://doi.org/10.48550/arXiv.1706.03762", rh),
        Paragraph("Stroop, J. R. (1935). Studies of interference in serial verbal reactions. Journal of Experimental Psychology, 18(6), 643\u2013662. https://doi.org/10.1037/0096 3445.132.1.47", rh),
    ]
    # Ensure Stroop is cited in prose so it isn't unused
    story[5] = Paragraph(
        "Vulnerability tracking relies on the National Vulnerability Database (NVD, 2025) and transformer architectures (Vaswani et al., 2017; He et al., 2016). "
        "Clinical cognitive benchmarks follow Stroop interference studies (Stroop, 1935; MacLeod, 1991) and dementia biomarker work (Alzheimer, 2022). "
        "In Moffatt v. Air Canada (2024), consumer liability for automated chatbots was affirmed, alongside statutory guardrails from European Union (2024) and provenance theory by García-Molina (2013).",
        b,
    )
    return _build_single_col("02_apa7_social_science_complex.pdf", story)


def gen_03_vancouver_biomedical_superscript() -> Path:
    styles = getSampleStyleSheet()
    h = styles["Heading2"]
    b = ParagraphStyle("B", parent=styles["Normal"], fontSize=10, leading=13, spaceAfter=6)
    story = [
        Paragraph("Cognitive Interference Assessment in Primary Care Clinics", styles["Title"]),
        Paragraph("Dr. Priya Nair, Department of Psychiatry, General Hospital (pnair@example.edu)", b),
        Paragraph("Abstract", h),
        Paragraph(_human_varied_prose("clinical cognitive screening", 7, 0), b),
        Paragraph("Introduction", h),
        Paragraph(
            "Attentional control tasks have long been used to evaluate executive dysfunction (1). "
            "Standardized clinical protocols emphasize test-retest reliability across adult cohorts (2). "
            "Recent epidemiological surveys also track longitudinal adherence in outpatient settings (3). " + _human_varied_prose("outpatient scoring", 6, 1),
            b,
        ),
        Paragraph("References", h),
        Paragraph("1. Kane MJ, Engle RW. Working-memory capacity and the control of attention: the contributions of goal neglect, response competition, and task set to Stroop interference. J Exp Psychol Gen. 2003;132(1):47-70. PMID: 12656297.", b),
        Paragraph("2. MacLeod CM. Half a century of research on the Stroop effect: an integrative review. Psychol Bull. 1991;109(2):163-203. PMID: 2034749.", b),
        Paragraph("3. Augustin A, Yi J, Clausen T, Townsley W. A study of LoRa: long range & low power networks for the Internet of Things. Sensors. 2016;16(9):1466. PMID: 27618064.", b),
    ]
    return _build_single_col("03_vancouver_biomedical_superscript.pdf", story)


def gen_04_harvard_uk_author_year() -> Path:
    styles = getSampleStyleSheet()
    h = styles["Heading2"]
    b = ParagraphStyle("B", parent=styles["Normal"], fontSize=10, leading=13, spaceAfter=6)
    story = [
        Paragraph("Executive Control and Signal Processing in UK Substations", styles["Title"]),
        Paragraph("Dr. Oliver Bennett, University of Bristol (obennett@example.ac.uk)", b),
        Paragraph("Abstract", h),
        Paragraph(_human_varied_prose("UK substation monitoring", 7, 0), b),
        Paragraph("1. Introduction", h),
        Paragraph(
            "Our programme builds upon earlier attentional studies (Stroop 1935, p. 645) and memory-span analyses (Kane and Engle 2003, 2004; MacLeod 1991, p. 170). "
            "Recent deep residual networks (He et al. 2016) provide useful feature extraction for visual inspection of switchgear.",
            b,
        ),
        Paragraph("References", h),
        Paragraph("He, K., Zhang, X., Ren, S. and Sun, J. (2016) 'Deep residual learning for image recognition', IEEE CVPR, pp. 770-778. https://doi.org/10.1109/CVPR.2016.90", b),
        Paragraph("Kane, M.J. and Engle, R.W. (2003) 'Working-memory capacity and the control of attention: the contributions of goal neglect, response competition, and task set to Stroop interference', Journal of Experimental Psychology: General, 132(1), pp. 47-70. https://doi.org/10.1037/0096-3445.132.1.47", b),
        Paragraph("Kane, M.J. and Engle, R.W. (2004) 'Working-memory capacity, executive control, and the Stroop task', Journal of Experimental Psychology: General, 133(1), pp. 120-135.", b),
        Paragraph("MacLeod, C.M. (1991) 'Half a century of research on the Stroop effect: an integrative review', Psychological Bulletin, 109(2), pp. 163-203. https://doi.org/10.1037/0033-2909.109.2.163", b),
        Paragraph("Stroop, J.R. (1935) 'Studies of interference in serial verbal reactions', Journal of Experimental Psychology, 18(6), pp. 643-662.", b),
    ]
    return _build_single_col("04_harvard_uk_author_year.pdf", story)


def gen_05_chicago_footnotes_humanities() -> Path:
    styles = getSampleStyleSheet()
    h = styles["Heading2"]
    b = ParagraphStyle("B", parent=styles["Normal"], fontSize=10, leading=13, spaceAfter=6)
    fn = ParagraphStyle("FN", parent=styles["Normal"], fontSize=8.5, leading=10.5, spaceAfter=3)
    story = [
        Paragraph("Archival Provenance in Early Computational Linguistics", styles["Title"]),
        Paragraph("Clara Vance, Department of History, Northfield College (cvance@example.edu)", b),
        Paragraph("Abstract", h),
        Paragraph(_human_varied_prose("archival linguistics", 7, 2), b),
        Paragraph("Introduction", h),
        Paragraph(
            "Early sequence models relied on recurrent encoders to preserve syntactic dependency across long clauses.1 "
            "Later studies refined these mechanisms using pure self-attention.2 Other scholars observed similar patterns in cognitive interference.3 " + _human_varied_prose("historical syntax", 6, 1),
            b,
        ),
        Paragraph("1. Ashish Vaswani et al., \"Attention Is All You Need,\" Advances in Neural Information Processing Systems (2017): 5998.", fn),
        Paragraph("2. Ibid., 6001.", fn),
        Paragraph("3. Colin M. MacLeod, \"Half a Century of Research on the Stroop Effect,\" Psychological Bulletin 109 (1991): 163.", fn),
        Paragraph("Bibliography", h),
        Paragraph("MacLeod, Colin M. \"Half a Century of Research on the Stroop Effect: An Integrative Review.\" Psychological Bulletin 109, no. 2 (1991): 163-203.", b),
        Paragraph("Vaswani, Ashish, Noam Shazeer, and Niki Parmar. \"Attention Is All You Need.\" Advances in Neural Information Processing Systems (2017): 5998-6008.", b),
    ]
    return _build_single_col("05_chicago_footnotes_humanities.pdf", story)


def gen_06_mla9_works_cited() -> Path:
    styles = getSampleStyleSheet()
    h = styles["Heading2"]
    b = ParagraphStyle("B", parent=styles["Normal"], fontSize=10, leading=13, spaceAfter=6)
    story = [
        Paragraph("Rhetorical Structures in Neural Machine Translation", styles["Title"]),
        Paragraph("Elena Rostova, Department of Comparative Literature, Western University", b),
        Paragraph("Abstract", h),
        Paragraph(_human_varied_prose("neural translation rhetoric", 7, 0), b),
        Paragraph("Introduction", h),
        Paragraph(
            "Recent scholarship highlights how attention mechanisms replace recurrent bottlenecks (Vaswani et al. 4). "
            "Similarly, visual hierarchy models rely on residual skip connections to preserve signal fidelity (He et al. 772). " + _human_varied_prose("stylistic alignment", 6, 2),
            b,
        ),
        Paragraph("Works Cited", h),
        Paragraph("He, Kaiming, et al. \"Deep Residual Learning for Image Recognition.\" IEEE Conference on Computer Vision and Pattern Recognition, 2016, pp. 770-778.", b),
        Paragraph("Vaswani, Ashish, et al. \"Attention Is All You Need.\" Advances in Neural Information Processing Systems, 2017, pp. 5998-6008.", b),
    ]
    return _build_single_col("06_mla9_works_cited.pdf", story)


def gen_07_springer_lncs_cs_venues() -> Path:
    styles = getSampleStyleSheet()
    h = styles["Heading2"]
    b = ParagraphStyle("B", parent=styles["Normal"], fontSize=10, leading=13, spaceAfter=6)
    story = [
        Paragraph("Safe Distributed Systems Evaluation Across Open Venues", styles["Title"]),
        Paragraph("Dr. Samir Patel, Computer Science Department, Tech Institute", b),
        Paragraph("Abstract", h),
        Paragraph(_human_varied_prose("distributed systems evaluation", 7, 1), b),
        Paragraph("1. Introduction", h),
        Paragraph(
            "Interruptibility guarantees in reinforcement learning (Orseau & Armstrong, 2016) and shutdown resistance tests (Schlatter et al., 2026) inform our safety harness. "
            "Storage telemetry builds on petabyte-scale file systems (Sethi et al., 2022) and statistical verification in R (R Core Team, 2024).",
            b,
        ),
        Paragraph("References", h),
        Paragraph("Orseau, L., & Armstrong, S. (2016). Safely interruptible agents. Conference on Uncertainty in Artificial Intelligence (UAI). https://auai.org/uai2016/proceedings/papers/68.pdf", b),
        Paragraph("Schlatter, J., Weinstein-Raun, B., & Ladish, J. (2026). Incomplete tasks induce shutdown resistance in some frontier LLMs. Transactions on Machine Learning Research. https://openreview.net/forum?id=e4bTTqUnJH", b),
        Paragraph("Sethi, D., et al. (2022). Tectonic: A petabyte-scale distributed file system. USENIX OSDI. https://www.usenix.org/conference/osdi22/presentation/sethi", b),
        Paragraph("R Core Team. (2024). R: A language and environment for statistical computing. R Foundation for Statistical Computing. https://www.R-project.org/", b),
    ]
    return _build_single_col("07_springer_lncs_cs_venues.pdf", story)


def gen_08_mixed_and_ghost_adversarial() -> Path:
    styles = getSampleStyleSheet()
    h = styles["Heading2"]
    b = ParagraphStyle("B", parent=styles["Normal"], fontSize=10, leading=13, spaceAfter=6)
    story = [
        Paragraph("Adversarial Citation Stress Benchmark", styles["Title"]),
        Paragraph("Test Author, Department of Computer Science", b),
        Paragraph("1. Introduction", h),
        Paragraph(
            "Prior work (Orseau&Armstrong, 2016) and fabricated claims (GhostAuthor, 2099) are cited alongside numbered references [1], [2], [3], [5]. "
            + _human_varied_prose("citation verification", 6, 0),
            b,
        ),
        Paragraph("References", h),
        Paragraph('[1] A. Vaswani et al., "Attention Is All You Need," 2012, doi: 10.48550/arXiv.1706.03762.', b),  # 5-yr mismatch (2012 vs 2017)
        Paragraph('[2] A. Fake, "Fabricated Benchmarks in Distributed Systems," IEEE Trans. Cloud, 2026, doi: 10.1109/FAKE.2026.000001.', b),  # Fake DOI
        Paragraph('[3] Z. Nonexistent, "Phantom Hyperbolic Quantum Transformers in Mars Microgrids," 2025.', b),  # Invented ghost paper
        Paragraph('[4] K. He et al., "Deep Residual Learning for Image Recognition," 2016, doi: 10.1109/CVPR.2016.90.', b),  # Unused ref [4]
        Paragraph('[5] H. B. McMahan et al., "Communication-Efficient Learning of Deep Networks from Decentralized Data," 2017, doi: 10.48550/arXiv.1602.05629.', b),
    ]
    return _build_single_col("08_mixed_and_ghost_adversarial.pdf", story)


def gen_09_verbatim_plagiarism_heavy() -> Path:
    styles = getSampleStyleSheet()
    h = styles["Heading2"]
    b = ParagraphStyle("B", parent=styles["Normal"], fontSize=10, leading=13, spaceAfter=6)
    story = [
        Paragraph("Neural Sequence and Federated Learning Architectures", styles["Title"]),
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
            "Modern mobile devices have access to a wealth of data suitable for learning models, which in turn can greatly improve the user experience on the device. "
            "LoRa is a long-range, low-power, low-bitrate wireless telecommunications system, promoted as an infrastructure solution for the Internet of Things [1], [2].",
            b,
        ),
        Paragraph("References", h),
        Paragraph('[1] A. Vaswani et al., "Attention Is All You Need," 2017, doi: 10.48550/arXiv.1706.03762.', b),
        Paragraph('[2] K. He et al., "Deep Residual Learning for Image Recognition," 2016, doi: 10.1109/CVPR.2016.90.', b),
    ]
    return _build_single_col("09_verbatim_plagiarism_heavy.pdf", story)


def gen_10_paraphrase_patchwriting_attack() -> Path:
    styles = getSampleStyleSheet()
    h = styles["Heading2"]
    b = ParagraphStyle("B", parent=styles["Normal"], fontSize=10, leading=13, spaceAfter=6)
    story = [
        Paragraph("Attention-Only Transduction and Residual Optimization", styles["Title"]),
        Paragraph("Abstract", h),
        Paragraph(
            "Leading sequence-to-sequence transduction systems typically rely on intricate convolutional or recurrent neural architectures pairing an encoding module with a decoding module. "
            "Top-achieving architectures additionally link the encoding and decoding components via an attention layer. "
            "Here we introduce a streamlined neural framework, termed the Transformer, constructed exclusively around attention operations while completely eliminating convolutions and recurrence.",
            b,
        ),
        Paragraph("1. Introduction", h),
        Paragraph(
            "Increasing network depth substantially complicates optimization during training. "
            "Accordingly, we formulate a residual learning methodology that simplifies optimizing architectures far deeper than prior baselines. "
            "Rather than fitting unreferenced mappings, each layer is explicitly recast to approximate residual transformations relative to its incoming activations. "
            + _human_varied_prose("training stability", 4, 1),
            b,
        ),
    ]
    return _build_single_col("10_paraphrase_patchwriting_attack.pdf", story)


def gen_11_legit_quotes_and_stats_clean() -> Path:
    styles = getSampleStyleSheet()
    h = styles["Heading2"]
    b = ParagraphStyle("B", parent=styles["Normal"], fontSize=10, leading=13, spaceAfter=6)
    story = [
        Paragraph("Statistical Reliability in Experimental Cognitive Tasks", styles["Title"]),
        Paragraph("Dr. Sarah Jenkins, Department of Psychology, Oakridge University", b),
        Paragraph("Abstract", h),
        Paragraph(_human_varied_prose("experimental cognitive tasks", 7, 0), b),
        Paragraph("1. Results", h),
        Paragraph(
            'As noted in prior literature, "The dominant sequence transduction models are based on complex recurrent or convolutional neural networks" (Vaswani et al., 2017). '
            'Similarly, researchers observed that "Deeper neural networks are more difficult to train" (He et al., 2016), and "Modern mobile devices have access to a wealth of data suitable for learning models" (McMahan et al., 2017). '
            "Across participants, ANOVA showed a significant main effect, F(2, 69) = 10.91, p < .001, partial eta-squared = 0.24, with mean reaction time M = 642.4 ms (SD = 4.2) and correlation r = .68 (p < .01). "
            + _human_varied_prose("reaction time variance", 6, 2),
            b,
        ),
        Paragraph("References", h),
        Paragraph("He, K., Zhang, X., Ren, S., & Sun, J. (2016). Deep residual learning for image recognition. IEEE CVPR. https://doi.org/10.1109/CVPR.2016.90", b),
        Paragraph("McMahan, H. B., Moore, E., & Ramage, D. (2017). Communication-efficient learning of deep networks from decentralized data. AISTATS. https://doi.org/10.48550/arXiv.1602.05629", b),
        Paragraph("Vaswani, A., Shazeer, N., Parmar, N., Uszkoreit, J., Jones, L., Gomez, A. N., Kaiser, L., & Polosukhin, I. (2017). Attention is all you need. NeurIPS. https://doi.org/10.48550/arXiv.1706.03762", b),
    ]
    return _build_single_col("11_legit_quotes_and_stats_clean.pdf", story)


def gen_12_self_match_published_preprint() -> Path:
    styles = getSampleStyleSheet()
    h = styles["Heading2"]
    b = ParagraphStyle("B", parent=styles["Normal"], fontSize=10, leading=13, spaceAfter=6)
    story = [
        Paragraph("Attention Is All You Need", styles["Title"]),
        Paragraph("A. Vaswani, N. Shazeer, N. Parmar, Google Brain", b),
        Paragraph("Abstract", h),
        Paragraph(
            "The dominant sequence transduction models are based on complex recurrent or convolutional neural networks that include an encoder and a decoder. "
            "The best performing models also connect the encoder and decoder through an attention mechanism. "
            "We propose a new simple network architecture, the Transformer, based solely on attention mechanisms, dispensing with recurrence and convolutions entirely.",
            b,
        ),
        Paragraph("1. Introduction", h),
        Paragraph(_human_varied_prose("sequence modeling", 8, 1), b),
    ]
    return _build_single_col("12_self_match_published_preprint.pdf", story)


def gen_13_full_ai_generated() -> Path:
    styles = getSampleStyleSheet()
    h = styles["Heading2"]
    b = ParagraphStyle("B", parent=styles["Normal"], fontSize=10, leading=13, spaceAfter=6)
    ai_block = (
        "In the rapidly evolving landscape of modern computational paradigms, this transformative framework unequivocally establishes a holistic and synergistic foundation for next-generation enterprise systems. "
        "By seamlessly integrating unprecedented optimization pipelines, the proposed architecture paves the way for scalable deployment across multifaceted operational environments. "
        "Furthermore, this comprehensive methodology bridges the critical chasm between theoretical robustness and practical reliability, serving as a testament to algorithmic efficiency. "
        "Delving into the intricate tapestry of distributed inference, empirical evaluations consistently demonstrate superior convergence and enhanced adaptability across heterogeneous compute nodes. "
        "Consequently, these findings underscore the transformative potential of unified architectural design in addressing contemporary computational bottlenecks."
    )
    story = [
        Paragraph("Unified Paradigms for Next-Generation Systems", styles["Title"]),
        Paragraph("Abstract", h), Paragraph(ai_block, b),
        Paragraph("1. Introduction", h), Paragraph(ai_block, b),
        Paragraph("2. Methodology", h), Paragraph(ai_block, b),
        Paragraph("3. Results", h), Paragraph(ai_block, b),
        Paragraph("4. Conclusion", h), Paragraph(ai_block, b),
    ]
    return _build_single_col("13_full_ai_generated.pdf", story)


def gen_14_hybrid_human_plus_1_ai_section() -> Path:
    styles = getSampleStyleSheet()
    h = styles["Heading2"]
    b = ParagraphStyle("B", parent=styles["Normal"], fontSize=10, leading=13, spaceAfter=6)
    ai_sec = (
        "In the rapidly evolving landscape of modern computational paradigms, this transformative framework unequivocally establishes a holistic and synergistic foundation for next-generation systems. "
        "By seamlessly integrating unprecedented optimization pipelines, the proposed architecture paves the way for scalable deployment across multifaceted operational environments. "
        "Furthermore, this comprehensive methodology bridges the critical chasm between theoretical robustness and practical reliability, serving as a testament to algorithmic efficiency. "
        "Delving into the intricate tapestry of distributed inference, empirical evaluations consistently demonstrate superior convergence and enhanced adaptability across nodes. "
        "Consequently, these findings underscore the transformative potential of holistic architectural design across enterprise deployments."
    )
    story = [
        Paragraph("Hybrid Field Telemetry Evaluation", styles["Title"]),
        Paragraph("1. Introduction", h), Paragraph(_human_varied_prose("acoustic sensor calibration", 8, 0) + " " + _human_varied_prose("field noise", 5, 1), b),
        Paragraph("2. Background", h), Paragraph(_human_varied_prose("hardware timing jitter", 8, 1) + " " + _human_varied_prose("battery drift", 5, 2), b),
        Paragraph("3. Experiments", h), Paragraph(_human_varied_prose("outdoor enclosure testing", 8, 2) + " " + _human_varied_prose("manual inspection", 5, 0), b),
        Paragraph("4. Discussion", h), Paragraph(ai_sec, b),
        Paragraph("5. Conclusion", h), Paragraph(_human_varied_prose("maintenance schedules", 8, 0) + " " + _human_varied_prose("seasonal calibration", 5, 2), b),
    ]
    return _build_single_col("14_hybrid_human_plus_1_ai_section.pdf", story)


def gen_15_esl_human_academic_fairness() -> Path:
    styles = getSampleStyleSheet()
    h = styles["Heading2"]
    b = ParagraphStyle("B", parent=styles["Normal"], fontSize=10, leading=13, spaceAfter=6)
    story = [
        Paragraph("Thermal Drift Compensation in Low-Cost LoRa Nodes", styles["Title"]),
        Paragraph("Wei Zhang, Harbin Engineering Lab", b),
        Paragraph("1. Introduction", h),
        Paragraph(
            "In this paper, we study the problem of clock drift in low-cost LoRa wireless nodes during winter outdoor operation. "
            "Many previous works assume crystal oscillator frequency is constant, but in our experiment at -18 C the drift becomes large. "
            "We tested 14 nodes on the campus roof from November to February. Four nodes lost packet synchronization after 72 hours. "
            "To solve this issue, we propose a simple linear temperature table stored inside the microcontroller flash memory. "
            "Our lab measurement shows average timing error drops from 42.3 ms to 3.8 ms when using 12 calibration points. "
            "However, battery voltage below 3.1 V still causes small frequency shift that we could not fully remove.",
            b,
        ),
        Paragraph("2. Methodology", h),
        Paragraph(
            "We put each sensor board inside a thermal chamber and change temperature from -20 C to +45 C in steps of 5 C. "
            "At every step, we wait 30 minutes for thermal balance and record 500 beacon frames using a GPS-disciplined counter. "
            "The firmware computes offset delta_t = t_local - t_gps and updates the timer reload register every 60 seconds. "
            "Because flash write cycles are limited, we only store the fitted slope and intercept rather than raw sample arrays. "
            "Power consumption increases by only 0.4 mA during active compensation mode.",
            b,
        ),
        Paragraph("3. Results", h),
        Paragraph(
            "Table 1 shows packet delivery ratio improves from 81.4% to 96.2% under cold night conditions. "
            "Two nodes in Building B still showed packet loss because a metal elevator shaft blocked the line-of-sight path. "
            "After moving the gateway antenna two meters higher, delivery reached 98.1%. "
            "In summary, the proposed compensation table is cheap to implement and works reliably on 8-bit microcontrollers.",
            b,
        ),
    ]
    return _build_single_col("15_esl_human_academic_fairness.pdf", story)


def gen_16_crushed_runin_and_layout_defects() -> Path:
    path = OUT_DIR / "16_crushed_runin_and_layout_defects.pdf"
    doc = fitz.open()
    p1 = doc.new_page(width=612, height=792)
    p1.insert_text((72, 65), "Blind Submission Without Author Block", fontsize=14)
    p1.insert_text((72, 95), "Abstract—Field deployments of microgrid telemetry sensors rarely behave like laboratory benchmarks.", fontsize=10)
    p1.insert_text((72, 112), "Clock skew widens under thermal drift requiring adaptive quantization schedules [1].", fontsize=10)
    p1.insert_text((72, 130), "Index Terms: telemetry, grids, quantization.", fontsize=9.5)
    p1.insert_text((72, 145), "Index Terms: telemetry, grids, quantization.", fontsize=9.5)
    p1.insert_text((72, 170), "1. INTRODUCTION 1.1 Operational Context Sensors fail unpredictably when enclosures sit near switchgear.", fontsize=10)
    p1.insert_text((72, 186), "Prior work by Author&Author (Vaswani et al., 2017) [1] and Figure 2 were studied.", fontsize=10)
    p1.insert_text((72, 202), "We logged three distinct failure modes over fourteen weeks of rooftop trials across municipal substations.", fontsize=10)
    p1.insert_text((72, 218), "Could a simpler local threshold outperform a heavyweight cloud pipeline during coastal storms?", fontsize=10)
    p1.insert_text((72, 234), "Our measurements suggest yes provided calibration runs after every thermal cycle rather than once at factory assembly.", fontsize=10)
    p1.insert_text((72, 250), "Technicians inspected outlier units by hand before trusting aggregated telemetry across the substation feeders.", fontsize=10)
    p1.insert_text((72, 266), "Static schedules break down during summer heatwaves because thermal expansion shifts oscillator frequencies rapidly.", fontsize=10)
    p1.insert_text((72, 282), "Maintenance crews carry spare desiccant packs alongside oscilloscopes when servicing coastal feeders.", fontsize=10)
    p1.insert_text((72, 305), "Fig. 4: Out-of-order early figure caption.", fontsize=9)
    p1.insert_text((72, 325), "Table 1: Borderless collapsed table one.", fontsize=9)
    p1.insert_text((72, 345), "Table 2: First table two caption.", fontsize=9)
    p1.insert_text((295, 760), "11", fontsize=10)

    p2 = doc.new_page(width=612, height=792)
    p2.insert_text((72, 90), "Fig. 1: Late figure one caption.", fontsize=9)
    p2.insert_text((72, 115), "Table 2: Duplicate table two caption.", fontsize=9)
    p2.insert_text((72, 145), "References", fontsize=11)
    p2.insert_text((72, 165), "[1] A. Vaswani et al., \"Attention Is All You Need,\" 2017, doi: 10.48550/arXiv.1706.03762.", fontsize=9)
    p2.insert_text((295, 760), "22", fontsize=10)

    p3 = doc.new_page(width=612, height=792)
    p3.insert_text((72, 90), "Appendix continuation.", fontsize=10)
    p3.insert_text((295, 760), "33", fontsize=10)
    doc.save(str(path))
    doc.close()
    return path


def gen_17_arxiv_rotated_ligatures_unicode() -> Path:
    path = OUT_DIR / "17_arxiv_rotated_ligatures_unicode.pdf"
    doc = fitz.open()
    p1 = doc.new_page(width=612, height=792)
    # 90-deg rotated arXiv stamp on left margin
    p1.insert_text((22, 520), "arXiv:2406.03231v5 [eess.SY] 29 Sep 2025", fontsize=11, rotate=90)
    p1.insert_text((72, 72), "Unicode Ligatures and Multilingual Diacritics Study", fontsize=14)
    p1.insert_text((72, 95), "José García-Molina, Zürich Institute", fontsize=10)
    p1.insert_text((72, 125), "Abstract", fontsize=12)
    p1.insert_text((72, 145), "Effective offline filtering with \ufb01xed \ufb02ow thresholds prevents \ufb01lter drift for authors like José, Müller, Peña, Østergaard, and François.", fontsize=10)
    p1.insert_text((72, 175), "1. Introduction", fontsize=12)
    p1.insert_text((72, 195), "The objective $L(\theta) = \\sum_{i=1}^N (y_i - f(x_i))^2$ minimizes variance across sensor arrays. " + _human_varied_prose("multilingual telemetry", 5, 1), fontsize=10)
    p1.insert_text((72, 235), "def compute_snr(sig, noise): return 10 * math.log10(sig / noise)", fontsize=9, fontname="cour")
    doc.save(str(path))
    doc.close()
    return path


def gen_18_scanned_image_only_ocr() -> Path:
    path = OUT_DIR / "18_scanned_image_only_ocr.pdf"
    doc = fitz.open()
    pages_txt = [
        [
            "SCANNED MANUSCRIPT: MICROGRID SENSOR CALIBRATION",
            "Abstract",
            "Field deployments of microgrid telemetry sensors rarely behave like",
            "laboratory benchmarks. Clock skew between distributed nodes widens",
            "under thermal drift, requiring adaptive quantization schedules.",
            "1. Introduction",
            "Over fourteen weeks of rooftop trials across municipal substations,",
            "we logged three distinct failure modes that discrete simulators missed.",
            "Technician inspections confirmed that thermal cycling shifts oscillator",
            "frequencies faster than naive firmware loops expect during summer.",
        ],
        [
            "2. Conclusion",
            "Compressing waveforms on the microcontroller cut cellular bills by",
            "seventy percent without losing fault signatures. Balancing bandwidth",
            "against diagnostic fidelity remains an open engineering trade-off.",
            "References",
            "[1] A. Vaswani et al., Attention Is All You Need, 2017.",
        ],
    ]
    font = ImageFont.load_default()
    for lines in pages_txt:
        img = Image.new("RGB", (1200, 1550), "white")
        draw = ImageDraw.Draw(img)
        y = 100
        for ln in lines:
            draw.text((90, y), ln, fill="black", font=font)
            y += 42
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        page = doc.new_page(width=612, height=792)
        page.insert_image(page.rect, stream=buf.getvalue())
    doc.save(str(path))
    doc.close()
    return path


def gen_19_long_thesis_35pages_stress() -> Path:
    styles = getSampleStyleSheet()
    h = styles["Heading2"]
    b = ParagraphStyle("B", parent=styles["Normal"], fontSize=10, leading=13, spaceAfter=6)
    story = [
        Paragraph("Scalable Telemetry & Integrity Verification Across Distributed Networks: A Comprehensive Thesis", styles["Title"]),
        Paragraph("Jordan Vance, PhD Candidate, Department of Computer Engineering", b),
        Paragraph("Abstract", h),
        Paragraph(_human_varied_prose("distributed telemetry", 8, 0), b),
    ]
    for ch in range(1, 35):
        story.append(Paragraph(f"{ch}. Chapter {ch}: Operational Analysis", h))
        for p_idx in range(3):
            story.append(Paragraph(_human_varied_prose(f"substation cluster {ch}.{p_idx}", 8, (ch + p_idx) % 3) + f" See [{((ch - 1) % 45) + 1}].", b))
        story.append(PageBreak())
    story.append(Paragraph("References", h))
    for r in range(1, 46):
        story.append(Paragraph(f'[{r}] A. Vaswani et al., "Attention Is All You Need," 2017, doi: 10.48550/arXiv.1706.03762.', b))
    return _build_single_col("19_long_thesis_35pages_stress.pdf", story)


def gen_20_hostile_security_edge_bundle() -> list[Path]:
    styles = getSampleStyleSheet()
    b = styles["Normal"]
    p20a = _build_single_col("20a_sparse_30words.pdf", [
        Paragraph("Poster Summary", styles["Title"]),
        Paragraph("Preliminary bench calibration of three acoustic sensors showed modest variance under indoor room temperature without long-term trials or references.", b),
    ])
    p20b = OUT_DIR / "20b_corrupt_bytes.pdf"
    p20b.write_bytes(b"%PDF-1.4\n%%CORRUPT_GARBAGE_BYTES_0000000000000000")

    p20c = OUT_DIR / "20c_xss_payload_fake_pdf.pdf"
    p20c.write_text("This is plain text pretending to be a PDF.", encoding="utf-8")

    p20d = OUT_DIR / "20d_encrypted_password.pdf"
    doc = fitz.open()
    pg = doc.new_page()
    pg.insert_text((72, 72), "Confidential encrypted manuscript text.")
    doc.save(str(p20d), encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw="owner123", user_pw="user123")
    doc.close()
    return [p20a, p20b, p20c, p20d]


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    files = [
        gen_01_ieee_two_col_strict(),
        gen_02_apa7_social_science_complex(),
        gen_03_vancouver_biomedical_superscript(),
        gen_04_harvard_uk_author_year(),
        gen_05_chicago_footnotes_humanities(),
        gen_06_mla9_works_cited(),
        gen_07_springer_lncs_cs_venues(),
        gen_08_mixed_and_ghost_adversarial(),
        gen_09_verbatim_plagiarism_heavy(),
        gen_10_paraphrase_patchwriting_attack(),
        gen_11_legit_quotes_and_stats_clean(),
        gen_12_self_match_published_preprint(),
        gen_13_full_ai_generated(),
        gen_14_hybrid_human_plus_1_ai_section(),
        gen_15_esl_human_academic_fairness(),
        gen_16_crushed_runin_and_layout_defects(),
        gen_17_arxiv_rotated_ligatures_unicode(),
        gen_18_scanned_image_only_ocr(),
        gen_19_long_thesis_35pages_stress(),
        *gen_20_hostile_security_edge_bundle(),
    ]
    for f in files:
        print(f"Generated: {f.name} ({f.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
