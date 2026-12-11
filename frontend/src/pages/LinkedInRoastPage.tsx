import { useState } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { normalizeLang } from "@/i18n/detector";
import axios from "axios";
import LanguageSwitcher from "@/components/LanguageSwitcher";
import UserAccountNav from "@/components/UserAccountNav";
import DeskClutter from "@/components/DeskClutter";
import ScoreStamp from "@/components/ScoreStamp";
import Footer from "@/components/Footer";
import { usePageTitle } from "@/utils/usePageTitle";

interface LinkedInRoastResult {
  score: number;
  verdict: string;
  critiques: string[];
  rewrites: string[];
}

export default function LinkedInRoastPage() {
  usePageTitle("LinkedIn Headline & Bio Roast");
  const { i18n } = useTranslation();
  const lang = normalizeLang(i18n.language);
  const isHinglish = lang === "hi-IN";

  const [text, setText] = useState("");
  const [targetRole, setTargetRole] = useState("Software Engineer");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<LinkedInRoastResult | null>(null);
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (text.trim().length < 10) {
      setError(
        isHinglish
          ? "Kam se kam 10 characters ka LinkedIn headline ya bio paste karo!"
          : "Please paste at least 10 characters of your LinkedIn headline or bio.",
      );
      return;
    }

    try {
      setLoading(true);
      setError(null);
      const { data } = await axios.post(
        "/api/linkedin-roast",
        {
          text: text.trim(),
          target_role: targetRole.trim() || "Software Engineer",
          language: lang,
        },
        { timeout: 15000 },
      );
      if (data && data.ok) {
        setResult({
          score: data.score,
          verdict: data.verdict,
          critiques: data.critiques || [],
          rewrites: data.rewrites || [],
        });
      }
    } catch (err: any) {
      setError(
        err?.response?.data?.detail ||
          (isHinglish
            ? "Roast karne mein dikkat aayi. Dobara try karo."
            : "Failed to roast LinkedIn bio. Please try again."),
      );
    } finally {
      setLoading(false);
    }
  };

  const handleCopy = async (rewrite: string, idx: number) => {
    try {
      await navigator.clipboard.writeText(rewrite);
      setCopiedIdx(idx);
      setTimeout(() => setCopiedIdx(null), 2000);
    } catch {}
  };

  const band =
    result && result.score > 70
      ? "strong"
      : result && result.score > 45
        ? "mid"
        : "weak";

  return (
    <main className="min-h-screen pb-24 desk-cursor relative overflow-hidden">
      <DeskClutter
        stickyText={
          isHinglish ? "aspiring ninja band karo 💀" : "stop writing 'aspiring' 💀"
        }
        stickyRotation={-2}
      />

      {/* Header */}
      <header className="border-b border-white/[0.08] py-3 sm:py-4 px-3 sm:px-6 mb-6 sm:mb-8 relative z-30">
        <div className="max-w-[1100px] mx-auto flex items-center justify-between gap-2">
          <Link
            to="/"
            className="font-display text-sm sm:text-lg tracking-tight text-paper select-none shrink-0"
          >
            RESUME<span className="text-stamp">ROAST</span>{" "}
            <span className="hidden sm:inline text-sky-400 font-mono text-[10px] sm:text-xs ml-0.5 sm:ml-1">
              // LINKEDIN
            </span>
          </Link>
          <div className="flex items-center gap-1.5 sm:gap-4">
            <Link
              to="/roast"
              className="font-mono text-[11px] sm:text-xs text-tan-dim hover:text-tan transition-colors whitespace-nowrap"
            >
              <span className="hidden sm:inline">Full Resume Roast →</span>
              <span className="sm:hidden">Resume →</span>
            </Link>
            <Link
              to="/wall"
              className="font-mono text-[11px] sm:text-xs text-tan-dim hover:text-tan transition-colors whitespace-nowrap hidden sm:inline"
            >
              Wall of Shame
            </Link>
            <LanguageSwitcher compact={true} className="shrink-0" />
            <UserAccountNav />
          </div>
        </div>
      </header>

      <div className="max-w-[780px] mx-auto px-4 space-y-8 relative z-10 text-center">
        <div>
          <p className="section-label mb-2">
            {isHinglish
              ? "NO PDF NEEDED // 5-SECOND ROAST"
              : "ZERO UPLOAD // 5-SECOND ROAST"}
          </p>
          <h1 className="font-display text-2xl sm:text-4xl text-paper tracking-tight">
            LinkedIn Bio <span className="text-stamp">Roast</span>
          </h1>
          <p className="font-mono text-xs text-tan-dim mt-2 max-w-[540px] mx-auto">
            {isHinglish
              ? "Apna LinkedIn headline ya About bio paste karo — 5 second mein brutal sach aur 2 high-converting rewrites pao."
              : "Paste your LinkedIn headline or About summary — get roasted in 5 seconds plus 2 recruiter-magnet rewrites."}
          </p>
        </div>

        {/* Form */}
        <form
          onSubmit={handleSubmit}
          className="bg-[#1A1613] border border-white/10 rounded-lg p-5 sm:p-6 text-left space-y-4 shadow-xl"
        >
          <div>
            <label className="block font-mono text-[11px] uppercase tracking-wider text-tan-dim font-bold mb-1.5">
              {isHinglish ? "Target Role" : "Target Role"}
            </label>
            <input
              type="text"
              value={targetRole}
              onChange={(e) => setTargetRole(e.target.value)}
              placeholder="e.g. Backend Engineer, Product Manager, Data Analyst"
              className="w-full bg-black/50 border border-white/15 rounded px-3 py-2 text-xs sm:text-sm font-mono text-paper placeholder:text-stone-600 focus:outline-none focus:border-amber-400"
            />
          </div>

          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label className="font-mono text-[11px] uppercase tracking-wider text-tan-dim font-bold">
                {isHinglish
                  ? "Apna LinkedIn Headline / Bio Paste Karo"
                  : "Paste Your LinkedIn Headline or About Bio"}
              </label>
              <button
                type="button"
                onClick={() =>
                  setText(
                    "Aspiring Software Engineer | Passionate Tech Enthusiast | Learner | Ex-Intern | C++, Java, Python, Web Dev",
                  )
                }
                className="font-mono text-[10px] text-amber-400 hover:text-amber-300 underline cursor-pointer"
              >
                Try sample fluff
              </button>
            </div>
            <textarea
              rows={4}
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder={
                isHinglish
                  ? "e.g. Passionate Full Stack Developer | Tech Enthusiast | Seeking opportunities..."
                  : "e.g. Passionate Software Engineer | AI Enthusiast | Open to work..."
              }
              className="w-full bg-black/50 border border-white/15 rounded px-3 py-2.5 text-xs sm:text-sm font-mono text-paper placeholder:text-stone-600 focus:outline-none focus:border-amber-400 resize-none"
            />
          </div>

          {error && (
            <div className="p-3 rounded bg-red-500/10 border border-red-500/30 text-red-400 text-xs font-mono">
              ⚠️ {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="btn-primary w-full justify-center py-3 text-xs sm:text-sm font-bold"
          >
            {loading
              ? isHinglish
                ? "Roast chal raha hai..."
                : "Roasting your profile..."
              : isHinglish
                ? "🔥 Roast My LinkedIn"
                : "🔥 Roast My LinkedIn Now"}
          </button>
        </form>

        {/* Results */}
        {result && (
          <section className="space-y-6 text-left animate-fadeIn">
            <div className="bg-paper text-ink rounded-sm p-5 sm:p-6 border border-black/15 shadow-2xl flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
              <div className="space-y-2 flex-1">
                <span className="font-mono text-[10px] uppercase tracking-wider text-stamp font-bold">
                  LINKEDIN VERDICT
                </span>
                <h2 className="font-display text-lg sm:text-xl text-ink leading-snug">
                  "{result.verdict}"
                </h2>
                <ul className="space-y-1.5 pt-2">
                  {result.critiques.map((c, idx) => (
                    <li
                      key={idx}
                      className="font-mono text-xs text-ink/85 flex items-start gap-2"
                    >
                      <span className="text-stamp font-bold">✕</span>
                      <span>{c}</span>
                    </li>
                  ))}
                </ul>
              </div>
              <div className="shrink-0 self-center sm:self-auto">
                <ScoreStamp
                  score={result.score}
                  band={band}
                  size="md"
                  animate={true}
                />
              </div>
            </div>

            {/* 2 High-Converting Rewrites */}
            <div className="bg-[#1A1613] border border-emerald-500/30 rounded-lg p-5 sm:p-6 space-y-4">
              <div className="flex items-center justify-between">
                <h3 className="font-display text-base sm:text-lg text-emerald-400">
                  ✅{" "}
                  {isHinglish
                    ? "2 High-Converting Rewrites (Copy & Paste)"
                    : "2 High-Converting Rewrites (Ready to Copy)"}
                </h3>
              </div>
              <div className="space-y-3">
                {result.rewrites.map((rw, idx) => (
                  <div
                    key={idx}
                    className="bg-black/40 border border-white/10 rounded p-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                  >
                    <p className="font-mono text-xs sm:text-sm text-paper leading-relaxed">
                      {rw}
                    </p>
                    <button
                      type="button"
                      onClick={() => handleCopy(rw, idx)}
                      className="btn-ghost !text-xs !py-1.5 !px-3 shrink-0 text-amber-300 border-amber-400/30"
                    >
                      {copiedIdx === idx ? "✓ Copied!" : "Copy"}
                    </button>
                  </div>
                ))}
              </div>

              <div className="pt-3 border-t border-white/10 flex flex-col sm:flex-row items-center justify-between gap-3">
                <span className="font-mono text-xs text-tan-dim">
                  {isHinglish
                    ? "Ab poora resume bhi test karwana hai?"
                    : "Ready to test your full PDF/DOCX resume?"}
                </span>
                <Link to="/roast" className="btn-primary !text-xs !py-2 !px-4">
                  Upload Full Resume →
                </Link>
              </div>
            </div>
          </section>
        )}
      </div>

      <div className="mt-20">
        <Footer />
      </div>
    </main>
  );
}
