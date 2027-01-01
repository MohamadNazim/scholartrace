import type { Metadata } from "next";
import Link from "next/link";
import { Plus_Jakarta_Sans } from "next/font/google";
import "./globals.css";

const plusJakarta = Plus_Jakarta_Sans({
  weight: ["500", "600", "700", "800"],
  subsets: ["latin"],
  variable: "--font-sans",
  display: "swap",
});

const SITE_URL =
  process.env.NEXT_PUBLIC_SITE_URL || "https://scholartrace-henna.vercel.app";

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: {
    default: "Authentin — Multi-Agent AI Research Verification",
    template: "%s | Authentin",
  },
  description:
    "Free multi-agent AI research paper integrity checker for 2-column PDF parsing, plagiarism detection, APA 7th & IEEE citation verification, and ESL-safe writing style analysis.",
  alternates: {
    canonical: "/",
  },
  openGraph: {
    type: "website",
    url: SITE_URL,
    siteName: "Authentin",
    title: "Authentin — Multi-Agent AI Research Verification",
    description:
      "Autonomous AI verification for research paper originality, citations, formatting, and writing consistency before submission.",
  },
  twitter: {
    card: "summary_large_image",
    title: "Authentin — Multi-Agent AI Research Verification",
    description:
      "Free multi-agent AI research paper integrity, citation verification, and writing style auditor.",
  },
};

const softwareAppJsonLd = {
  "@context": "https://schema.org",
  "@type": "SoftwareApplication",
  name: "Authentin",
  applicationCategory: "EducationalApplication",
  operatingSystem: "Web",
  url: SITE_URL,
  description:
    "Multi-agent AI research paper integrity studio for plagiarism detection, citation and DOI verification, formatting readiness, and writing style analysis.",
  offers: {
    "@type": "Offer",
    price: "0",
    priceCurrency: "USD",
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className={plusJakarta.variable}>
      <body className="flex min-h-screen flex-col overflow-x-hidden bg-[#F7F9FC] font-sans text-[#0B1120] antialiased">
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{ __html: JSON.stringify(softwareAppJsonLd) }}
        />
        <div className="flex-1">{children}</div>
        <footer className="no-print border-t border-[#E5E7EB] bg-white">
          <div className="mx-auto flex max-w-5xl flex-col items-center justify-between gap-4 px-4 py-6 text-center text-[13px] font-semibold text-[#334155] sm:flex-row sm:items-center sm:px-6 sm:text-left">
            <div>
              <span className="font-extrabold text-[#0B1120]">Authentin</span>{" "}
              &mdash; Multi-Agent AI Research Verification
            </div>
            <nav
              aria-label="Academic integrity tools"
              className="flex flex-wrap items-center justify-center gap-x-5 gap-y-1.5"
            >
              <Link
                href="/apa-7-citation-checker"
                className="transition hover:text-[#2563EB]"
              >
                APA 7th Citation Checker
              </Link>
              <Link
                href="/ieee-paper-plagiarism-checker"
                className="transition hover:text-[#2563EB]"
              >
                IEEE Plagiarism Checker
              </Link>
              <Link
                href="/free-pdf-plagiarism-checker"
                className="transition hover:text-[#2563EB]"
              >
                PDF Originality Checker
              </Link>
              <Link
                href="/esl-safe-ai-detector"
                className="transition hover:text-[#2563EB]"
              >
                ESL-Safe AI Detector
              </Link>
            </nav>
          </div>
        </footer>
      </body>
    </html>
  );
}
