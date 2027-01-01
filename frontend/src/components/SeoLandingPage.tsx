import React from "react";
import Link from "next/link";
import { ArrowRight, CheckCircle2 } from "lucide-react";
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
    <div className="min-h-screen bg-[#F8FAFC] text-[#0F172A]">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-[1440px] items-center justify-between gap-4 px-4 py-3.5 sm:px-6">
          <Link href="/" className="transition hover:opacity-90">
            <AuthentinBrand subtitle="Research Paper Integrity & Citation Auditor" />
          </Link>
          <Link
            href="/"
            className="inline-flex items-center gap-1.5 rounded-lg bg-[#2563EB] px-3.5 py-2 text-xs font-semibold text-white shadow-sm transition hover:bg-[#1D4ED8]"
          >
            Open Auditor
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      </header>

      <main className="mx-auto max-w-4xl px-4 py-10 sm:px-6 sm:py-14">
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-10">
          <span className="inline-flex items-center rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-medium text-[#10B981]">
            {badge}
          </span>
          <h1 className="mt-4 font-serif text-3xl font-semibold tracking-tight text-[#0F172A] sm:text-4xl">
            {title}
          </h1>
          <p className="mt-3 text-base leading-relaxed text-[#475569]">
            {subtitle}
          </p>

          <div className="mt-6 flex flex-wrap items-center gap-3">
            <Link
              href="/"
              className="inline-flex items-center gap-2 rounded-lg bg-[#2563EB] px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-[#1D4ED8]"
            >
              Scan Your Paper Free &rarr;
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
                  <h2 className="text-sm font-semibold text-[#0F172A]">
                    {feat.title}
                  </h2>
                  <p className="mt-1 text-xs leading-relaxed text-[#475569]">
                    {feat.description}
                  </p>
                </div>
              </div>
            </div>
          ))}
        </section>

        <section className="mt-10 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
          <h2 className="font-serif text-xl font-semibold text-[#0F172A]">
            Frequently Asked Questions
          </h2>
          <dl className="mt-5 space-y-5 divide-y divide-slate-100">
            {faqs.map((faq, idx) => (
              <div key={faq.question} className={idx > 0 ? "pt-5" : ""}>
                <dt className="text-sm font-semibold text-[#0F172A]">
                  {faq.question}
                </dt>
                <dd className="mt-1.5 text-sm leading-relaxed text-[#475569]">
                  {faq.answer}
                </dd>
              </div>
            ))}
          </dl>
          <div className="mt-8 border-t border-slate-100 pt-6">
            <Link
              href="/"
              className="inline-flex items-center gap-2 rounded-lg bg-[#2563EB] px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-[#1D4ED8]"
            >
              Scan Your Paper Free &rarr;
            </Link>
          </div>
        </section>
      </main>
    </div>
  );
}
