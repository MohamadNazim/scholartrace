import type { Metadata } from "next";
import SeoLandingPage from "@/components/SeoLandingPage";

export const metadata: Metadata = {
  title: "Free Academic PDF Originality & Similarity Checker",
  description:
    "Check research paper PDFs for verbatim and paraphrased overlap with word-ratio originality scoring, self-match exclusion, and interactive source evidence.",
  alternates: { canonical: "/free-pdf-plagiarism-checker" },
};

export default function FreePdfPlagiarismCheckerPage() {
  return (
    <SeoLandingPage
      badge="Word-Ratio Originality Engine"
      title="Free Academic PDF Originality & Similarity Checker"
      subtitle="Upload any digital or scanned research PDF to measure body-prose originality, inspect verbatim and paraphrased matches side-by-side, and exclude self-matches with one click."
      features={[
        {
          title: "Body-Prose Word-Ratio Scoring",
          description:
            "Computes originality strictly over unmasked body prose, excluding titles, references, tables, equations, and properly cited direct quotes.",
        },
        {
          title: "Verbatim & Paraphrase Detection",
          description:
            "Identifies both exact word-for-word overlap and high-similarity paraphrased passages against published scholarly literature.",
        },
        {
          title: "One-Click Self-Match Exclusion",
          description:
            "Automatically detects and excludes matches to your own preprint or published version while letting you toggle any source on or off.",
        },
        {
          title: "Automatic OCR for Scanned PDFs",
          description:
            "When a PDF contains scanned page images instead of selectable text, Authentin applies built-in optical character recognition automatically.",
        },
      ]}
      faqs={[
        {
          question: "How is the originality percentage calculated?",
          answer:
            "Authentin divides the unique flagged words inside active matched spans by your total unmasked body prose words, giving an interpretable percentage.",
        },
        {
          question: "Does it flag my own previously posted preprint?",
          answer:
            "If a matched source shares your paper's title, Authentin marks it as a possible self-match and excludes it by default so your true originality score is visible immediately.",
        },
        {
          question: "Can I export the originality and citation report?",
          answer:
            "Yes. You can download a formatted PDF integrity report or a structured JSON audit file after any scan completes.",
        },
      ]}
    />
  );
}
