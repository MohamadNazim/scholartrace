import type { Metadata } from "next";
import Link from "next/link";
import {
  IBM_Plex_Mono,
  IBM_Plex_Sans,
  IBM_Plex_Serif,
  JetBrains_Mono,
  Plus_Jakarta_Sans,
} from "next/font/google";
import "./globals.css";

const ibmPlexSerif = IBM_Plex_Serif({
  weight: ["500", "600", "700"],
  subsets: ["latin"],
  variable: "--font-serif",
  display: "swap",
});

const ibmPlexSans = IBM_Plex_Sans({
  weight: ["400", "500", "600", "700"],
  subsets: ["latin"],
  variable: "--font-sans",
  display: "swap",
});

const ibmPlexMono = IBM_Plex_Mono({
  weight: ["400", "500", "600"],
  subsets: ["latin"],
  variable: "--font-mono",
  display: "swap",
});

const plusJakarta = Plus_Jakarta_Sans({
  weight: ["500", "600", "700", "800"],
  subsets: ["latin"],
  variable: "--font-jakarta",
  display: "swap",
});

const jetbrainsMono = JetBrains_Mono({
  weight: ["600", "700"],
  subsets: ["latin"],
  variable: "--font-jetbrains",
  display: "swap",
});

const SITE_URL =
  process.env.NEXT_PUBLIC_SITE_URL || "https://scholartrace-henna.vercel.app";

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: {
    default: "Authentin — Research Paper Integrity & Citation Auditor",
    template: "%s | Authentin",
  },
  description:
    "Free academic manuscript integrity workstation for 2-column PDF parsing, Turnitin-style originality checks, APA 7th & IEEE ghost reference verification, and ESL-safe AI style-drift detection.",
  alternates: {
    canonical: "/",
  },
  openGraph: {
    type: "website",
    url: SITE_URL,
    siteName: "Authentin",
    title: "Authentin — Research Paper Integrity & Citation Auditor",
    description:
      "Audit research papers for originality, ghost references, APA 7th / IEEE formatting, and ESL-safe AI style-drift before submission.",
  },
  twitter: {
    card: "summary_large_image",
    title: "Authentin — Research Paper Integrity & Citation Auditor",
    description:
      "Free academic manuscript integrity, citation verification, and ESL-safe AI style-drift auditor.",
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
    "Research paper integrity workstation for manuscript similarity detection, citation and DOI verification, formatting readiness, and ESL-safe AI style-drift analysis.",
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
    <html
      lang="en"
      className={`${ibmPlexSerif.variable} ${ibmPlexSans.variable} ${ibmPlexMono.variable} ${plusJakarta.variable} ${jetbrainsMono.variable}`}
    >
      <body className="flex min-h-screen flex-col overflow-x-hidden bg-[#FAF9F6] font-sans text-[#0F172A] antialiased">
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{ __html: JSON.stringify(softwareAppJsonLd) }}
        />
        <div className="flex-1">{children}</div>
        <footer className="no-print border-t border-[#E5E5E0] bg-white">
          <div className="mx-auto flex max-w-5xl flex-col items-center justify-between gap-4 px-4 py-6 text-center text-[13px] font-medium text-[#334155] sm:flex-row sm:items-center sm:px-6 sm:text-left">
            <div>
              <span className="font-serif font-semibold text-[#0F172A]">
                Authentin
              </span>{" "}
              &mdash; Research Paper Integrity &amp; Citation Auditor
            </div>
            <nav
              aria-label="Academic integrity tools"
              className="flex flex-wrap items-center gap-x-5 gap-y-1.5"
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
