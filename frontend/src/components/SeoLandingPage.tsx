import React from "react";
import Link from "next/link";
import { CheckCircle2 } from "lucide-react";
import { AuthentinBrand } from "@/components/AuthentinLogo";

export interface LandingFaq {
  question: string;
  answer: string;
}

export interface LandingFeature {
  title: string;
  description: string;
}

interface SeoLandingPageProps {
  badge: string;
  title: string;
  subtitle: string;
  features: LandingFeature[];
  faqs: LandingFaq[];
}

export default function SeoLandingPage({
  badge,
  title,
  subtitle,
  features,
  faqs,
}: SeoLandingPageProps) {
  return (
    <div className="min-h-screen bg-[#F7F9FC] text-[#0B1120]">
      <header className="h-16 border-b border-[#E5E7EB] bg-white">
        <div className="mx-auto flex h-full max-w-5xl items-center justify-between gap-4 pl-8 pr-4 sm:pr-6 lg:pl-16">
          <Link href="/" className="transition hover:opacity-90">
            <AuthentinBrand />
          </Link>
          <Link
            href="/"
            className="inline-flex items-center gap-1.5 rounded-lg bg-[#2563EB] px-3.5 py-1.5 text-xs font-bold text-white transition hover:bg-[#1D4ED8]"
          >
            Verify Manuscript &rarr;
          </Link>
        </div>
      </header>

      <main className="mx-auto max-w-4xl px-4 py-10 sm:px-6 sm:py-14">
        <div className="rounded-xl border border-[#E5E5E0] bg-white p-6 sm:p-10">
          <span className="inline-flex items-center rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-medium text-[#10B981]">
            {badge}
          </span>
          <h1 className="mt-4 font-sans text-3xl font-extrabold tracking-tight text-[#0B1120] sm:text-4xl">
            {title}
          </h1>
          <p className="mt-3 text-base font-medium leading-relaxed text-[#334155]">
            {subtitle}
          </p>

          <div className="mt-6 flex flex-wrap items-center gap-3">
            <Link
              href="/"
              className="inline-flex items-center gap-2 rounded-lg bg-[#2563EB] px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-[#1D4ED8]"
            >
              Verify Manuscript &rarr;
            </Link>
            <span className="font-mono text-xs text-[#475569]">
              PDF &middot; DOCX &middot; Plain Text &middot; No Sign-Up Required
            </span>
          </div>
        </div>

        <section className="mt-8 grid gap-4 sm:grid-cols-2">
          {features.map((feat) => (
            <div
              key={feat.title}
              className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
            >
              <div className="flex items-start gap-2.5">
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-[#10B981]" />
                <div>
                  <h2 className="text-[15px] font-bold text-[#0F172A]">
                    {feat.title}
                  </h2>
                  <p className="mt-1 text-[14px] font-medium leading-relaxed text-[#334155]">
                    {feat.description}
                  </p>
                </div>
              </div>
            </div>
          ))}
        </section>

        <section className="mt-10 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
          <h2 className="font-sans text-xl font-extrabold text-[#0B1120]">
            Frequently Asked Questions
          </h2>
          <dl className="mt-5 space-y-5 divide-y divide-slate-100">
            {faqs.map((faq, idx) => (
              <div key={faq.question} className={idx > 0 ? "pt-5" : ""}>
                <dt className="text-[15px] font-bold text-[#0F172A]">
                  {faq.question}
                </dt>
                <dd className="mt-1.5 text-[14.5px] font-medium leading-relaxed text-[#334155]">
                  {faq.answer}
                </dd>
              </div>
            ))}
          </dl>
          <div className="mt-8 border-t border-slate-100 pt-6">
            <Link
              href="/"
              className="inline-flex items-center gap-2 rounded-lg bg-[#2563EB] px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-[#1D4ED8]"
            >
              Verify Manuscript &rarr;
            </Link>
          </div>
        </section>
      </main>
    </div>
  );
}
