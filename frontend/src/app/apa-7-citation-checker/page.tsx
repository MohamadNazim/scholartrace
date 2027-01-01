import type { Metadata } from "next";
import SeoLandingPage from "@/components/SeoLandingPage";

export const metadata: Metadata = {
  title: "Free APA 7th Citation & Ghost Reference Checker",
  description:
    "Verify APA 7th DOIs, catch fabricated ghost references, detect orphan in-text citations, and audit reference list formatting before journal submission.",
  alternates: { canonical: "/apa-7-citation-checker" },
};

export default function Apa7CitationCheckerPage() {
  return (
    <SeoLandingPage
      badge="APA 7th Citation & DOI Auditor"
      title="Free APA 7th Citation & Ghost Reference Checker"
      subtitle="Automatically detect APA 7th referencing style, verify every DOI and bibliographic entry against global scholarly indexes, and catch orphan in-text citations or unused references before peer review."
      features={[
        {
          title: "Ghost Reference & DOI Verification",
          description:
            "Every DOI and DOI-less reference is cross-checked against scholarly metadata records to flag fabricated, broken, or mismatched citations.",
        },
        {
          title: "Orphan & Unused Citation Matching",
          description:
            "Supports narrative citations, semicolon-separated multi-citations, legal cases, and group-author acronyms like (NVD, 2025) without false alarms.",
        },
        {
          title: "APA 7th Style Compliance",
          description:
            "Flags missing publication years, ampersand formatting issues, and duplicate bibliography entries while distinguishing Harvard author-year variants.",
        },
        {
          title: "Verified Replacement Suggestions",
          description:
            "When an unverified or broken reference is detected, Authentin retrieves candidate scholarly records so you can repair the bibliography quickly.",
        },
      ]}
      faqs={[
        {
          question: "How does Authentin catch ghost references in APA 7th papers?",
          answer:
            "Authentin parses your hanging-indent bibliography, normalizes line-wrapped DOIs, and verifies titles, authors, and publication years against multiple scholarly indexes.",
        },
        {
          question: "Does it support legal citations, software, and web reports?",
          answer:
            "Yes. Legal cases, government standards, datasets, and software citations are categorized separately so they are not penalized for lacking a journal DOI.",
        },
        {
          question: "Do I need to select APA 7th manually?",
          answer:
            "No. Authentin automatically detects APA 7th, Harvard author-year, and IEEE numeric styles from your manuscript's in-text citations and reference list.",
        },
      ]}
    />
  );
}
