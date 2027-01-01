import type { Metadata } from "next";
import SeoLandingPage from "@/components/SeoLandingPage";

export const metadata: Metadata = {
  title: "ESL-Safe AI Style-Drift Checker for Research Papers",
  description:
    "Analyze academic manuscripts for AI-generated phrasing and intra-paper voice drift without unfairly penalizing formal ESL or non-native English writing.",
  alternates: { canonical: "/esl-safe-ai-detector" },
};

export default function EslSafeAiDetectorPage() {
  return (
    <SeoLandingPage
      badge="ESL-Safe Stylometry & Voice Drift"
      title="ESL-Safe AI Style-Drift Checker for Research Papers"
      subtitle="Evaluate whether your manuscript maintains a consistent human authorial voice across sections—designed to minimize false positives on formal non-native English academic writing."
      features={[
        {
          title: "Intra-Paper Voice Drift Analysis",
          description:
            "Compares each section's stylometric profile against your paper's own baseline to surface localized style shifts rather than judging isolated sentences.",
        },
        {
          title: "ESL & Formal Academic Calibration",
          description:
            "Avoids penalizing structured academic transitions or formal vocabulary common in international research manuscripts.",
        },
        {
          title: "Equation & Boilerplate Isolation",
          description:
            "Masks equations, tables, and reference lists before running stylometry so technical notation never distorts writing-style scores.",
        },
        {
          title: "100% Deterministic Repeat Scans",
          description:
            "Produces identical, reproducible style-drift scores across repeated scans of the same manuscript.",
        },
      ]}
      faqs={[
        {
          question: "Why do standard AI detectors flag non-native English researchers?",
          answer:
            "Many detectors rely on simple predictability thresholds that penalize formal, grammatically regular ESL prose. Authentin combines multi-signal calibration with intra-document baseline comparison.",
        },
        {
          question: "What do the three verdict bands mean?",
          answer:
            "Scores below 20% indicate a Consistent Voice, 20%–64% indicate Mixed / Hybrid Signals across sections, and 65%+ indicate High AI Probability.",
        },
        {
          question: "Are tables, figures, and references included in the AI check?",
          answer:
            "No. Only genuine body prose sections are analyzed for writing stylometry and voice consistency.",
        },
      ]}
    />
  );
}
