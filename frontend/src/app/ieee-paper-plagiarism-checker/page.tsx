import type { Metadata } from "next";
import SeoLandingPage from "@/components/SeoLandingPage";

export const metadata: Metadata = {
  title: "Free IEEE Research Paper Plagiarism & Formatting Checker",
  description:
    "Audit 2-column IEEE PDFs for originality, bracket citation ranges [1]-[5], equation masking, and submission readiness before conference or journal upload.",
  alternates: { canonical: "/ieee-paper-plagiarism-checker" },
};

export default function IeeePaperPlagiarismCheckerPage() {
  return (
    <SeoLandingPage
      badge="2-Column IEEE Manuscript Auditor"
      title="Free IEEE Research Paper Plagiarism & Formatting Checker"
      subtitle="Built specifically for 2-column IEEE conference and journal PDFs. Authentin reconstructs column reading order, masks equations and architecture diagrams, and verifies numeric [1]–[5] citations."
      features={[
        {
          title: "2-Column Reading-Order Reconstruction",
          description:
            "Reads left-column then right-column blocks cleanly so sentences never scramble across columns or merge with sidebar stamps.",
        },
        {
          title: "Equation, Table & Diagram Masking",
          description:
            "Automatically excludes mathematical formulas, tables, and figure labels from similarity and stylometry scoring to prevent false positives.",
        },
        {
          title: "Numeric Bracket & Range Expansion",
          description:
            "Expands IEEE citation ranges such as [1]–[5] and ignores array indices like [0], while verifying DOI-less conference and journal entries.",
        },
        {
          title: "Submission Readiness Audit",
          description:
            "Checks for missing Abstract, Keywords, or References sections and surfaces page-level formatting defects before IEEE submission.",
        },
      ]}
      faqs={[
        {
          question: "Why do standard plagiarism checkers struggle with IEEE 2-column PDFs?",
          answer:
            "Generic text extractors often read across both columns on the same horizontal line, scrambling sentences and breaking citation brackets. Authentin sorts blocks column-by-column.",
        },
        {
          question: "Are LaTeX equations and tables penalized as plagiarism?",
          answer:
            "No. Authentin segments equations, tables, and figure blocks separately so only genuine body prose is evaluated for originality.",
        },
        {
          question: "Can I check IEEE references that do not print a DOI?",
          answer:
            "Yes. Authentin runs title, author, and year matching for DOI-less IEEE conference and journal references with Early Access year tolerance.",
        },
      ]}
    />
  );
}
