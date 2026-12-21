import { useEffect, useState } from "react";
import { useParams, Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { normalizeLang } from "@/i18n/detector";
import LanguageSwitcher from "@/components/LanguageSwitcher";
import UserAccountNav from "@/components/UserAccountNav";
import axios from "axios";
import { useAppStore } from "@/store/useAppStore";
import ScoreStamp from "@/components/ScoreStamp";
import PaperMockup from "@/components/PaperMockup";
import { IssueList } from "@/components/IssueCard";
import ShareCardGenerator from "@/components/ShareCardGenerator";
import VoiceNoteBubble from "@/components/VoiceNoteBubble";
import PapaProudMeter from "@/components/PapaProudMeter";
import WorstLineTrophy from "@/components/WorstLineTrophy";
import ReferralChallenge from "@/components/ReferralChallenge";
import ScoreJourney from "@/components/ScoreJourney";
import ConfettiScraps from "@/components/ConfettiScraps";
import SoundToggle from "@/components/SoundToggle";
import RoastReactions from "@/components/RoastReactions";
import PaperSkeleton from "@/components/PaperSkeleton";
import StoryCardModal from "@/components/StoryCardModal";
import RoastBackChat from "@/components/RoastBackChat";
import Footer from "@/components/Footer";
import WaitlistModal from "@/components/WaitlistModal";
import BulletRewriterModal from "@/components/BulletRewriterModal";
import DimensionalScorecard from "@/components/DimensionalScorecard";
import InterviewHotSeatModal from "@/components/InterviewHotSeatModal";
import ResumeMakeoverModal from "@/components/ResumeMakeoverModal";
import { useCinematicReveal } from "@/hooks/useCinematicReveal";
import { ExtendedRoastResult, getSampleRoastData } from "@/data/sampleRoast";
import { usePageTitle } from "@/utils/usePageTitle";
import { getAppUrl } from "@/utils/appUrl";

function useIsMobile(breakpoint = 768) {
  const [isMobile, setIsMobile] = useState(() =>
    typeof window !== "undefined" ? window.innerWidth < breakpoint : false,
  );

  useEffect(() => {
    const handleResize = () => {
      setIsMobile(window.innerWidth < breakpoint);
    };
    window.addEventListener("resize", handleResize);
    return () => window.removeEventListener("resize", handleResize);
  }, [breakpoint]);

  return isMobile;
}

export default function ResultsPage() {
  const { id } = useParams<{ id: string }>();
  usePageTitle(id ? `Roast Report #${id.slice(0, 6)}` : "Roast Report");
  const { i18n } = useTranslation();
  const lang = normalizeLang(i18n.language);
  const isHinglish = lang === "hi-IN";

  const isMobile = useIsMobile(768);
  const [mobileExtraTab, setMobileExtraTab] = useState<
    "chat" | "trophies" | "share"
  >("chat");

  const { result: storeResult, setResult, usage: storeUsage } = useAppStore();
  const [result, setLocalResult] = useState<ExtendedRoastResult | null>(
    storeResult,
  );
  const isDemoId =
    !id || id === "demo" || id === "demo-roast" || id === "sample-roast-1";
  const [loading, setLoading] = useState(!storeResult && !isDemoId);
  const [error, setError] = useState<string | null>(null);
  const [downloadingCert, setDownloadingCert] = useState(false);
  const [downloadingCarousel, setDownloadingCarousel] = useState(false);
  const [showStudioRewriter, setShowStudioRewriter] = useState(false);
  const [downloadingFixed, setDownloadingFixed] = useState(false);
  const [xRayMode, setXRayMode] = useState(false);
  const [showWaitlistModal, setShowWaitlistModal] = useState(false);
  const [isStoryModalOpen, setIsStoryModalOpen] = useState(false);
  const [isInterviewModalOpen, setIsInterviewModalOpen] = useState(false);
  const [isMakeoverModalOpen, setIsMakeoverModalOpen] = useState(false);
  const [fixesCopied, setFixesCopied] = useState(false);
  const [wallPublished, setWallPublished] = useState(false);
  const [wallPublishing, setWallPublishing] = useState(false);
  const [wallError, setWallError] = useState<string | null>(null);
  const [challengeCopied, setChallengeCopied] = useState(false);
  const [scoreDelta, setScoreDelta] = useState<number | null>(null);

  // 1.1 Cinematic Reveal Sequence Orchestrator
  const {
    paperSettled,
    markStep,
    stampVisible,
    showConfetti,
    setShowConfetti,
    canSkip,
    skip,
  } = useCinematicReveal({
    score: result ? result.overall_score : 0,
    enabled: true,
  });

  // Track that user has seen a result for subtle sticky trigger activation
  // Track personal score history across uploads to celebrate improvements
  useEffect(() => {
    if (!result || isDemoId) return;
    try {
      const raw = localStorage.getItem("resumeroast_score_history");
      const history: Array<{ id: string; score: number }> = raw
        ? JSON.parse(raw)
        : [];
      const alreadyLogged = history.some((h) => h.id === result.id);
      if (!alreadyLogged && history.length > 0) {
        const lastScore = history[history.length - 1].score;
        setScoreDelta(result.overall_score - lastScore);
      } else if (alreadyLogged && history.length > 1) {
        const idx = history.findIndex((h) => h.id === result.id);
        if (idx > 0) {
          setScoreDelta(result.overall_score - history[idx - 1].score);
        }
      }
      if (!alreadyLogged) {
        const updated = [
          ...history.slice(-9),
          { id: result.id, score: result.overall_score },
        ];
        localStorage.setItem(
          "resumeroast_score_history",
          JSON.stringify(updated),
        );
      }
    } catch {
      // ignore storage errors
    }
  }, [result?.id, result?.overall_score, isDemoId]);

  // Helper for percentile rank
  const percentileRank = result
    ? Math.min(99, Math.max(4, Math.round(result.overall_score * 0.96)))
    : 50;

  const challengeBattleUrl = result
    ? `${window.location.origin}/battle?challenger_score=${result.overall_score}&challenger_band=${result.band}`
    : `${window.location.origin}/battle`;

  const handleCopyChallenge = async () => {
    const text = isHinglish
      ? `Mera Resume Roast score ${result?.overall_score}/100 aaya 🔥 Himmat hai toh mera score beat karke dikha: ${challengeBattleUrl}`
      : `I scored ${result?.overall_score}/100 on ResumeRoast 🔥 Think your resume is better? Beat my score: ${challengeBattleUrl}`;
    try {
      await navigator.clipboard.writeText(text);
      setChallengeCopied(true);
      setTimeout(() => setChallengeCopied(false), 3000);
    } catch {
      // fallback
    }
  };

  useEffect(() => {
    if (result) {
      try {
        localStorage.setItem("resumeroast_has_seen_result", "true");
        if (result.id) localStorage.setItem("resumeroast_last_id", result.id);
      } catch {}
    }
  }, [result]);

  const handleDownloadCertificate = async () => {
    if (!result) return;
    try {
      setDownloadingCert(true);
      const downloadUrl = `/api/roast/${result.id}/certificate/download`;
      const link = document.createElement("a");
      link.href = downloadUrl;
      link.download = `ResumeRoast-Certificate-${result.id.slice(0, 8)}.pdf`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
    } catch {
      window.open(`/api/roast/${result.id}/certificate/download`, "_blank");
    } finally {
      setTimeout(() => setDownloadingCert(false), 2500);
    }
  };

  const handleDownloadCarousel = async () => {
    if (!result) return;
    try {
      setDownloadingCarousel(true);
      const downloadUrl = `/api/roast/${result.id}/carousel/download`;
      const link = document.createElement("a");
      link.href = downloadUrl;
      link.download = `ResumeRoast-LinkedIn-Carousel-${result.id.slice(0, 8)}.pdf`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
    } catch {
      window.open(`/api/roast/${result.id}/carousel/download`, "_blank");
    } finally {
      setTimeout(() => setDownloadingCarousel(false), 2500);
    }
  };

  const handleCopyAllFixes = async () => {
    if (!result || !result.issues || result.issues.length === 0) return;
    const lines = [
      `RESUME ROAST - RECOMMENDED FIXES (Score: ${result.overall_score}/100)`,
      `Verdict: "${result.one_line_verdict}"`,
      "--------------------------------------------------",
      ...result.issues.map((iss, i) => {
        return (
          `[Issue #${i + 1}] Category: ${iss.category.toUpperCase()}\n` +
          `• Quoted Flaw: "${iss.quoted_text}"\n` +
          `• Critique: ${iss.roast}\n` +
          `• Actionable AI Fix: ${iss.fix}\n`
        );
      }),
      "--------------------------------------------------",
      `Roast and fix your resume at ${getAppUrl()}`,
    ];
    try {
      await navigator.clipboard.writeText(lines.join("\n"));
      setFixesCopied(true);
      setTimeout(() => setFixesCopied(false), 3000);
    } catch {
      // fallback
    }
  };

  const handleDownloadFixedResume = () => {
    if (!result) return;
    setDownloadingFixed(true);
    try {
      const fixedLines = [
        `# ATS-OPTIMIZED REWRITTEN RESUME`,
        `> Generated by Resume Roast (Target Score: 85+ / 100)`,
        `> Original Verdict: "${result.one_line_verdict}"`,
        ``,
        `## 🎯 KEY HIGHLIGHTS & STRENGTHS`,
        ...(
          result.strengths || ["Demonstrated modern technical proficiency"]
        ).map((s) => `- ${s}`),
        ``,
        `## 🛠️ REVISED BULLET POINTS & ACTIONABLE IMPACT`,
        ...(result.issues || []).map((iss, i) => {
          const cat = (iss.category || "flaw").toUpperCase();
          const cleanFix = iss.fix || "Actionable rewrite recommended";
          const cleanQuote = iss.quoted_text || "Flagged flaw";
          return `### ${i + 1}. [${cat}] Recommended Rewrite:\n- **Clean Drop-In:** ${cleanFix}\n  *(Replaced flaw: "${cleanQuote}")*\n`;
        }),
        ``,
        `---`,
        `Generated with Resume Roast AI (${getAppUrl()})`,
      ].join("\n");

      const blob = new Blob([fixedLines], {
        type: "text/markdown;charset=utf-8",
      });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `Resume-Fixed-ATS-${result.overall_score}.md`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      URL.revokeObjectURL(url);
    } finally {
      setTimeout(() => setDownloadingFixed(false), 1500);
    }
  };

  useEffect(() => {
    if (isDemoId) {
      setLocalResult(getSampleRoastData(lang));
      setLoading(false);
      return;
    }

    if (storeResult?.id === id) {
      setLocalResult(storeResult);
      setLoading(false);
      return;
    }

    setLocalResult(null);
    // Fetch from backend API
    const fetchResult = async () => {
      try {
        setLoading(true);
        setError(null);
        const savedEmail =
          typeof window !== "undefined"
            ? localStorage.getItem("resumeroast_user_email") || ""
            : "";
        const url = savedEmail
          ? `/api/roast/${id}?email=${encodeURIComponent(savedEmail)}`
          : `/api/roast/${id}`;
        const { data } = await axios.get(url, { timeout: 35000 });
        setLocalResult(data);
        setResult(data);
      } catch (err: any) {
        const msg = err?.response?.data?.detail;
        if (err?.response?.status === 404) {
          setError(
            typeof msg === "string"
              ? msg
              : isHinglish
                ? "Ye roast link expire ho gaya hai ya galat hai (anonymous reports 7 din mein expunge ho jaati hain)."
                : "This roast link has expired or does not exist (anonymous reports are purged after 7 days).",
          );
        } else if (
          err?.code === "ECONNABORTED" ||
          err?.message?.includes("timeout")
        ) {
          setError(
            isHinglish
              ? "Request timeout ho gayi. Server se report load nahi ho saki — dubara try karo."
              : "The request timed out while loading the roast report. Please try again.",
          );
        } else {
          setError(
            typeof msg === "string"
              ? msg
              : isHinglish
                ? "Server se roast fetch karne mein dikkat aayi. Kripya thodi der mein dubara prayas karein."
                : "Unable to load roast report. Please check your connection and try again.",
          );
        }
      } finally {
        setLoading(false);
      }
    };

    fetchResult();
  }, [id, lang, isDemoId, storeResult, setResult]);

  const handleRetry = () => {
    if (id) {
      window.location.reload();
    }
  };

  // 2.4 Themed Loading Skeleton with paper & stamp branding
  if (loading) {
    return (
      <PaperSkeleton
        label={
          isHinglish
            ? "Desk pe report taiyyar ho rahi hai…"
            : "Preparing roast on the desk…"
        }
      />
    );
  }

  if (error || !result) {
    return (
      <main className="min-h-screen flex flex-col items-center justify-center p-6 text-center">
        <div className="max-w-[480px]">
          <p className="section-label mb-2">ERROR / NOT FOUND</p>
          <h1 className="font-display text-3xl text-paper mb-3">
            {isHinglish
              ? "Ye roast desk pe load nahi hua."
              : "Could not load roast report."}
          </h1>
          <p className="font-mono text-xs text-tan-dim mb-8 leading-relaxed">
            {error ||
              (isHinglish
                ? "Report load karne mein asafal rahe."
                : "Failed to load report from server.")}
          </p>
          <div className="flex flex-col sm:flex-row items-center justify-center gap-3">
            <button
              onClick={handleRetry}
              className="btn-primary w-full sm:w-auto"
            >
              {isHinglish ? "Dubara try karo 🔄" : "Try Again 🔄"}
            </button>
            <Link to="/roast" className="btn-secondary w-full sm:w-auto">
              {isHinglish ? "Naya resume daalo" : "Upload New Resume"}
            </Link>
          </div>
        </div>
      </main>
    );
  }

  const worstIssue =
    result.issues && result.issues.length > 0
      ? [...result.issues].sort(
          (a, b) => (a.severity_rank ?? 99) - (b.severity_rank ?? 99),
        )[0]
      : null;

  return (
    <main className="min-h-screen pb-24 relative overflow-hidden">
      {/* 1.4 Confetti Burst for High Scores (score >= 70) */}
      {showConfetti && (
        <ConfettiScraps onComplete={() => setShowConfetti(false)} />
      )}

      {/* Top Bar Header */}
      <header className="border-b border-white/[0.08] py-3 sm:py-4 px-3 sm:px-6 mb-6 sm:mb-12 relative z-30">
        <div className="max-w-[960px] mx-auto flex items-center justify-between gap-2">
          <Link
            to="/"
            className="font-display text-sm sm:text-lg tracking-tight text-paper select-none shrink-0"
          >
            RESUME<span className="text-stamp">ROAST</span>
          </Link>
          <div className="flex items-center gap-1.5 sm:gap-4 min-w-0">
            <SoundToggle compact={true} />
            <Link
              to="/battle"
              className="font-mono text-[11px] sm:text-xs text-amber-400 hover:text-amber-300 transition-colors whitespace-nowrap"
            >
              ⚔️ <span className="hidden sm:inline">Battle</span>
            </Link>
            <Link
              to="/roast"
              className="font-mono text-[11px] sm:text-xs text-tan-dim hover:text-tan transition-colors whitespace-nowrap"
            >
              {isHinglish ? (
                <>
                  <span className="hidden sm:inline">Dusra resume →</span>
                  <span className="sm:hidden">New →</span>
                </>
              ) : (
                <>
                  <span className="hidden sm:inline">Another resume →</span>
                  <span className="sm:hidden">New →</span>
                </>
              )}
            </Link>
            <LanguageSwitcher compact={true} className="shrink-0" />
            <UserAccountNav />
          </div>
        </div>
      </header>

      {/* 1.1 Skip Indicator Overlay during reveal sequence */}
      {canSkip && (
        <aside
          role="button"
          tabIndex={0}
          aria-label="Skip animation sequence"
          onClick={skip}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") skip();
          }}
          className="fixed bottom-6 right-6 z-40 bg-bg/95 border border-white/[0.18] px-3.5 py-2 rounded-sm shadow-2xl cursor-pointer hover:border-amber-400 hover:text-amber-300 transition-all flex items-center gap-2 font-mono text-xs text-tan select-none animate-pulse"
        >
          <span>
            {isHinglish ? "Tap anywhere to skip" : "Tap anywhere to skip"}
          </span>
          <span>⏩</span>
        </aside>
      )}

      <div className="max-w-[960px] mx-auto px-3 sm:px-4 space-y-10 sm:space-y-16 text-center relative z-10">
        {/* ── 1. Top Verdict Banner (A.6) ── */}
        <section aria-label="Roast Verdict">
          <p className="section-label mb-2 sm:mb-3 text-[11px] sm:text-xs">
            {isHinglish ? "DESK KA OFFICIAL VERDICT" : "DESK OFFICIAL VERDICT"}
          </p>
          <h1 className="font-display text-[clamp(1.5rem,4.5vw+0.25rem,2.75rem)] text-paper tracking-tight leading-tight max-w-[780px] mx-auto mb-4">
            "{result.one_line_verdict}"
          </h1>
          <p className="font-mono text-xs text-tan-dim">
            {isHinglish
              ? "Red pen se poori marking neeche dekho"
              : "See full red-pen annotations below"}
          </p>

          {/* Percentile Benchmark & Re-Roast Improvement Delta */}
          <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
            {result.persona && result.persona !== "default" && (
              <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-stamp/15 border border-stamp/40 text-[11px] font-mono text-paper">
                <span>⚖️</span>
                <span>
                  {result.persona === "faang_staff"
                    ? "Judged by FAANG Staff"
                    : result.persona === "yc_founder"
                      ? "Judged by YC Founder"
                      : "Judged by Desi HR"}
                </span>
              </span>
            )}
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-white/[0.05] border border-white/10 text-[11px] font-mono text-amber-300">
              <span>🏆</span>
              <span>
                {isHinglish
                  ? `Top ${100 - percentileRank}% — ${percentileRank}% candidates se better`
                  : `Better than ${percentileRank}% of resumes tested`}
              </span>
            </span>

            {scoreDelta !== null && scoreDelta !== 0 && (
              <span
                className={`inline-flex items-center gap-1 px-3 py-1 rounded-full text-[11px] font-mono font-bold border ${
                  scoreDelta > 0
                    ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                    : "bg-red-500/15 border-red-500/40 text-red-300"
                }`}
              >
                {scoreDelta > 0
                  ? `📈 +${scoreDelta} pts vs your previous upload!`
                  : `📉 ${scoreDelta} pts vs your previous upload`}
              </span>
            )}
          </div>

          {/* 1.5 Emoji Reactions Component */}
          <div className="mt-5 flex justify-center">
            <RoastReactions roastId={result.id} />
          </div>

          {/* Notice if document was truncated (>10 pages) */}
          {result.was_document_truncated && (
            <div className="mt-4 inline-block bg-white/[0.04] border border-white/[0.08] rounded-sm px-4 py-2 text-xs font-mono text-amber-200/80">
              {isHinglish
                ? "Note: Unusually lamba resume tha (10+ pages) — sirf pehla part analyze hua hai."
                : "Note: Unusually long resume (10+ pages) — only the first section was analyzed."}
            </div>
          )}
        </section>

        {/* ── 2. Paper Mockup Mode Switch & Viewport ── */}
        <section aria-label="Graded Paper Mockup Container">
          {/* 1.6 X-Ray Mode Toggle Bar & Sound Control */}
          <div className="flex flex-wrap items-center justify-between gap-3 max-w-[620px] mx-auto mb-3 px-1">
            <div className="flex items-center gap-1 p-1 bg-white/[0.04] border border-white/[0.08] rounded-sm">
              <button
                type="button"
                onClick={() => setXRayMode(false)}
                className={`font-mono text-xs px-2.5 py-1 rounded-xs transition-all ${
                  !xRayMode
                    ? "bg-stamp/20 text-stamp font-semibold border border-stamp/40"
                    : "text-tan-dim hover:text-paper"
                }`}
              >
                📝 {isHinglish ? "Red Pen Marking" : "Red Pen Marks"}
              </button>
              <button
                type="button"
                onClick={() => setXRayMode(true)}
                className={`font-mono text-xs px-2.5 py-1 rounded-xs transition-all ${
                  xRayMode
                    ? "bg-amber-500/20 text-amber-300 font-semibold border border-amber-500/40"
                    : "text-tan-dim hover:text-paper"
                }`}
              >
                🩻 {isHinglish ? "X-Ray Heatmap" : "X-Ray Heatmap"}
              </button>
            </div>

            <SoundToggle />
          </div>

          {/* Paper and Stamp */}
          <div className="relative inline-block w-full max-w-[640px] px-1 sm:px-0">
            <PaperMockup
              candidateName="SUBMITTED RESUME"
              candidateTitle="EXTRACTED CANDIDATE PROFILE"
              companyLine={result.experience_header_line || null}
              experienceHeader={
                result.experience_header_line
                  ? isHinglish
                    ? "EXPERIENCE (KAAM KA RECORD)"
                    : "RECENT EXPERIENCE"
                  : null
              }
              issues={result.issues}
              rotation={-2}
              animate={true}
              controlledPaperSettled={paperSettled}
              controlledMarkStep={markStep}
              xRayMode={xRayMode}
            />
            {/* Stamp overlay positioned on paper with synced appearance */}
            <div className="absolute -top-4 right-1 sm:-top-6 sm:right-6 z-20 pointer-events-none">
              <div className="block sm:hidden">
                <ScoreStamp
                  score={result.overall_score}
                  band={result.band}
                  animate={true}
                  visible={stampVisible}
                  size="sm"
                  rotation={-10}
                />
              </div>
              <div className="hidden sm:block">
                <ScoreStamp
                  score={result.overall_score}
                  band={result.band}
                  animate={true}
                  visible={stampVisible}
                  size="lg"
                  rotation={-12}
                />
              </div>
            </div>
          </div>
        </section>

        {/* ── Tier B: Primary Actions & Issue Critique (Immediately following Mockup) ── */}

        {/* ── 3. Strengths Section (Section A.6) ── */}
        {result.strengths && result.strengths.length > 0 && (
          <section
            aria-label="Working elements"
            className="max-w-[640px] mx-auto text-left border border-white/[0.08] rounded-sm p-4 sm:p-6 bg-bg"
          >
            <p className="section-label mb-3 text-tan">
              {isHinglish
                ? "Red pen se bach gayi ye cheezein (kuch toh accha tha 👍)"
                : "Spared by the red pen (some bright spots 👍)"}
            </p>
            <ul className="space-y-2">
              {result.strengths.map((strength, idx) => (
                <li
                  key={idx}
                  className="font-mono text-xs text-paper flex items-start gap-2"
                >
                  <span className="text-tan-dim select-none">•</span>
                  <span>{strength}</span>
                </li>
              ))}
            </ul>
          </section>
        )}

        {/* ── 3.5 Dimensional Resume Health Scorecard ── */}
        <section aria-label="Dimensional Health Scorecard" className="pt-2">
          <DimensionalScorecard
            overallScore={result.overall_score}
            issues={result.issues}
          />
        </section>

        {/* ── 4. Detailed Flagged Issues (Section A.6 with WhatsApp typing indicator) ── */}
        <section
          aria-label="Flagged Issues Breakdown"
          className="space-y-4 sm:space-y-6"
        >
          <div className="max-w-[640px] mx-auto text-left flex flex-wrap items-center justify-between gap-3 border-b border-white/[0.08] pb-3">
            <div>
              <p className="section-label mb-1">
                {isHinglish
                  ? "LINE-BY-LINE PAKAD MEIN AAYA"
                  : "LINE-BY-LINE CRITIQUE"}
              </p>
              <h2 className="font-display text-lg sm:text-xl text-paper">
                {isHinglish
                  ? `Itni galtiyaan mili bhai (${result.total_issues ?? result.issues?.length ?? 0})`
                  : `Critical flaws flagged (${result.total_issues ?? result.issues?.length ?? 0})`}
              </h2>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {result.is_truncated && (
                <span className="font-mono text-xs text-ember mr-1">
                  {isHinglish
                    ? `${result.issues?.length || 0} dikha rahe hain`
                    : `Showing ${result.issues?.length || 0}`}
                </span>
              )}
              <button
                type="button"
                onClick={() => setIsInterviewModalOpen(true)}
                className="btn-ghost !text-xs !py-1.5 !px-3 flex items-center gap-1 text-amber-300 border-amber-500/40 hover:bg-amber-500/10 font-mono font-bold"
                title="Practice tough interview questions based on your resume flaws"
              >
                <span>🔥 Interview Hot-Seat</span>
              </button>
              <button
                type="button"
                onClick={() => setIsMakeoverModalOpen(true)}
                className="btn-ghost !text-xs !py-1.5 !px-3 flex items-center gap-1 text-cyan-300 border-cyan-500/40 hover:bg-cyan-500/10 font-mono font-bold"
                title="View full before vs after makeover"
              >
                <span>🔄 Before vs After</span>
              </button>
              <button
                type="button"
                onClick={handleCopyAllFixes}
                className="btn-ghost !text-xs !py-1.5 !px-3 flex items-center gap-1.5 text-amber-400 border-amber-500/40 hover:bg-amber-500/10 font-mono"
                title="Copy all AI recommendations to clipboard"
              >
                <span>
                  {fixesCopied ? "✓ Copied All!" : "📋 Copy All Fixes"}
                </span>
              </button>
              {storeUsage?.is_pro || isDemoId ? (
                <button
                  type="button"
                  onClick={handleDownloadFixedResume}
                  disabled={downloadingFixed}
                  className="btn-primary !text-xs !py-1.5 !px-3 flex items-center gap-1.5 !bg-emerald-600 hover:!bg-emerald-500 font-mono font-bold"
                  title="Download ATS formatted markdown file with all rewrites"
                >
                  <span>
                    {downloadingFixed
                      ? "Preparing…"
                      : "📥 Download Fixed ATS (.md)"}
                  </span>
                </button>
              ) : (
                <Link
                  to="/pricing"
                  className="btn-primary !text-xs !py-1.5 !px-3 flex items-center gap-1.5 !bg-amber-600 hover:!bg-amber-500 font-mono font-bold"
                  title="Unlock downloadable ATS-ready fixed resume with the ₹29 one-time pass"
                >
                  <span>🔒 Fixed ATS (.md) — ₹29</span>
                </Link>
              )}
              <button
                type="button"
                onClick={() => setIsStoryModalOpen(true)}
                className="btn-ghost !text-xs !py-1.5 !px-2.5 flex items-center gap-1 text-purple-300 border-purple-500/40 hover:bg-purple-500/10 font-mono"
                title="Open 9:16 Story Card for Instagram & WhatsApp"
              >
                <span>📱 Story Card</span>
              </button>
            </div>
          </div>

          <IssueList
            issues={result.issues}
            totalIssues={result.total_issues ?? result.issues?.length ?? 0}
            isTruncated={result.is_truncated}
            roastId={result.id}
          />
        </section>

        {/* ── 5. Pro Upgrade Banner (Projected Score Jump + Hidden Flaws) ── */}
        {result.is_truncated && !storeUsage?.is_pro && (
          <section
            aria-label="Unlock full roast"
            className="max-w-[640px] mx-auto text-left border border-stamp/50 bg-gradient-to-br from-[#E8422D]/[0.10] via-[#1A1613] to-[#14110E] rounded-sm p-5 sm:p-7 shadow-xl"
          >
            <div className="flex flex-wrap items-center gap-2 mb-3">
              <span className="font-mono text-[10px] font-bold uppercase tracking-wider px-2 py-0.5 rounded bg-stamp/20 border border-stamp/40 text-stamp">
                {result.overall_score}/100 NOW
              </span>
              <span className="font-mono text-xs text-tan-dim">→</span>
              <span className="font-mono text-[10px] font-bold uppercase tracking-wider px-2 py-0.5 rounded bg-emerald-500/20 border border-emerald-500/40 text-emerald-300">
                ~{Math.min(94, Math.max(result.overall_score + 18, 78))}/100 PROJECTED (+{Math.min(94, Math.max(result.overall_score + 18, 78)) - result.overall_score} pts)
              </span>
            </div>
            <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 sm:gap-6">
              <div>
                <p className="font-display text-lg sm:text-xl text-paper mb-1">
                  {isHinglish
                    ? `${(result.total_issues ?? (result.issues?.length ?? 0)) - (result.issues?.length ?? 0)} aur galtiyaan + saare rewrites locked hain.`
                    : `${(result.total_issues ?? (result.issues?.length ?? 0)) - (result.issues?.length ?? 0)} more critical flaws & exact rewrites locked.`}
                </p>
                <p className="font-mono text-xs text-tan leading-relaxed">
                  {isHinglish
                    ? "Sirf ek baar ₹29 — saare flaws, drop-in STAR rewrites, aur downloadable Fixed ATS resume unlock."
                    : "One-time ₹29 — unlock every hidden flaw, copy-paste STAR rewrites, and your downloadable Fixed ATS resume."}
                </p>
              </div>
              <Link
                to="/pricing"
                className="btn-primary shrink-0 font-semibold flex items-center gap-1.5 text-center w-full sm:w-auto justify-center"
              >
                <span>
                  {isHinglish
                    ? "Unlock Full Fix — ₹29 →"
                    : "Unlock Full Fix — ₹29 →"}
                </span>
              </Link>
            </div>
          </section>
        )}

        {/* ── Tier C: Engagement & Gamification Extras ── */}
        {isMobile ? (
          /* Mobile Tier C: Progressive Disclosure Hub with Segmented Tabs */
          <section
            aria-label="Roast Lab and Extras"
            className="max-w-[640px] mx-auto text-left border border-white/[0.08] bg-black/40 rounded-lg p-3 sm:p-4 space-y-4 shadow-xl"
          >
            <div className="flex items-center justify-between pb-3 border-b border-white/[0.08]">
              <div>
                <div className="flex items-center gap-1.5">
                  <span className="text-sm">🧪</span>
                  <span className="font-mono text-[10px] text-amber-400 uppercase tracking-widest font-bold">
                    ROAST LAB // INTERACTIVE & EXTRAS
                  </span>
                </div>
                <h3 className="font-display text-base text-paper mt-0.5">
                  {isHinglish
                    ? "Extras & Interactive Features"
                    : "Interactive Extras & Tools"}
                </h3>
              </div>
            </div>

            {/* Segmented Mobile Tab Switcher */}
            <div className="grid grid-cols-3 gap-1 p-1 bg-white/[0.03] border border-white/[0.08] rounded-md">
              <button
                type="button"
                onClick={() => setMobileExtraTab("chat")}
                className={`py-2 px-1 text-center font-mono text-[11px] rounded transition-all flex flex-col items-center gap-0.5 ${
                  mobileExtraTab === "chat"
                    ? "bg-amber-500/20 text-amber-300 font-bold border border-amber-500/40 shadow-sm"
                    : "text-tan-dim hover:text-paper"
                }`}
              >
                <span>💬 AI Roaster</span>
              </button>
              <button
                type="button"
                onClick={() => setMobileExtraTab("trophies")}
                className={`py-2 px-1 text-center font-mono text-[11px] rounded transition-all flex flex-col items-center gap-0.5 ${
                  mobileExtraTab === "trophies"
                    ? "bg-amber-500/20 text-amber-300 font-bold border border-amber-500/40 shadow-sm"
                    : "text-tan-dim hover:text-paper"
                }`}
              >
                <span>🏆 Badges & Pride</span>
              </button>
              <button
                type="button"
                onClick={() => setMobileExtraTab("share")}
                className={`py-2 px-1 text-center font-mono text-[11px] rounded transition-all flex flex-col items-center gap-0.5 ${
                  mobileExtraTab === "share"
                    ? "bg-amber-500/20 text-amber-300 font-bold border border-amber-500/40 shadow-sm"
                    : "text-tan-dim hover:text-paper"
                }`}
              >
                <span>📜 Share & Cards</span>
              </button>
            </div>

            {/* Mobile Tab 1: AI Roaster (Voice Note + Comeback Chat) */}
            <div className={mobileExtraTab === "chat" ? "space-y-4" : "hidden"}>
              <VoiceNoteBubble
                roastId={result.id}
                oneLineVerdict={result.one_line_verdict}
              />
              <RoastBackChat
                roastId={result.id}
                overallScore={result.overall_score}
                verdict={result.one_line_verdict}
              />
            </div>

            {/* Mobile Tab 2: Badges & Pride (Worst Line Trophy + Papa Proud Meter + Score Journey) */}
            <div
              className={mobileExtraTab === "trophies" ? "space-y-4" : "hidden"}
            >
              {worstIssue && <WorstLineTrophy issue={worstIssue} />}
              <PapaProudMeter overallScore={result.overall_score} />
              <div className="grid grid-cols-2 gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => setIsInterviewModalOpen(true)}
                  className="p-3 bg-amber-500/15 border border-amber-500/30 rounded text-left hover:bg-amber-500/25 transition-all"
                >
                  <span className="text-base block mb-1">🔥</span>
                  <span className="font-mono text-xs font-bold text-amber-300 block">
                    Interview Hot-Seat
                  </span>
                  <span className="font-mono text-[10px] text-tan-dim block">
                    Trap Questions & Audio
                  </span>
                </button>
                <button
                  type="button"
                  onClick={() => setIsMakeoverModalOpen(true)}
                  className="p-3 bg-cyan-500/15 border border-cyan-500/30 rounded text-left hover:bg-cyan-500/25 transition-all"
                >
                  <span className="text-base block mb-1">🔄</span>
                  <span className="font-mono text-xs font-bold text-cyan-300 block">
                    Before vs After
                  </span>
                  <span className="font-mono text-[10px] text-tan-dim block">
                    ATS Makeover Diff
                  </span>
                </button>
              </div>
              <ScoreJourney
                currentScore={result.overall_score}
                band={result.band}
                totalIssues={result.total_issues}
              />
            </div>

            {/* Mobile Tab 3: Share, Certificate & Extras */}
            <div
              className={mobileExtraTab === "share" ? "space-y-4" : "hidden"}
            >
              {/* Parody Certificate */}
              <div className="border border-dashed border-amber-500/40 bg-gradient-to-br from-[#1C160E] to-[#120F0C] rounded p-4">
                <div className="flex items-center gap-2 mb-1">
                  <span className="text-lg">📜</span>
                  <span className="font-mono text-[10px] text-amber-400 uppercase tracking-widest font-bold">
                    EVALUATION DIPLOMA
                  </span>
                </div>
                <h4 className="font-display text-sm text-paper mb-1">
                  {isHinglish
                    ? "Parody Certificate (PDF)"
                    : "Parody Certificate (PDF)"}
                </h4>
                <p className="font-mono text-xs text-tan-dim mb-3">
                  Printable PDF with wax seal stamp and red-pen verdict.
                </p>
                <button
                  type="button"
                  onClick={handleDownloadCertificate}
                  disabled={downloadingCert}
                  className="btn-primary !text-xs !py-2 !px-3 w-full justify-center"
                >
                  {downloadingCert
                    ? "Generating PDF…"
                    : "Download Certificate 📥"}
                </button>
              </div>

              {/* LinkedIn Carousel Card */}
              <div className="border border-dashed border-cyan-500/40 bg-gradient-to-br from-[#0E171C] to-[#0A1014] rounded p-4">
                <div className="flex items-center gap-2 mb-1">
                  <span className="text-lg">📱</span>
                  <span className="font-mono text-[10px] text-cyan-400 uppercase tracking-widest font-bold">
                    LINKEDIN VIRAL CAROUSEL
                  </span>
                </div>
                <h4 className="font-display text-sm text-paper mb-1">
                  {isHinglish
                    ? "LinkedIn Carousel (PDF)"
                    : "LinkedIn Carousel (PDF)"}
                </h4>
                <p className="font-mono text-xs text-tan-dim mb-3">
                  3-slide square PDF ready to upload directly as a LinkedIn
                  document carousel.
                </p>
                <button
                  type="button"
                  onClick={handleDownloadCarousel}
                  disabled={downloadingCarousel}
                  className="btn-primary !bg-cyan-500 !text-black hover:!bg-cyan-400 !text-xs !py-2 !px-3 w-full justify-center font-bold"
                >
                  {downloadingCarousel
                    ? "Generating Carousel…"
                    : "Download LinkedIn Carousel 📥"}
                </button>
              </div>

              {/* AI Bullet Improver Studio Card */}
              <div className="border border-amber-500/30 bg-gradient-to-r from-amber-500/10 via-[#1C160E] to-transparent rounded p-4">
                <div className="flex items-center gap-2 mb-1">
                  <span className="text-lg">⚡</span>
                  <span className="font-mono text-[10px] text-amber-400 uppercase tracking-widest font-bold">
                    AI BULLET IMPROVER
                  </span>
                </div>
                <h4 className="font-display text-sm text-paper mb-1">
                  {isHinglish ? "STAR Bullet Fixer" : "STAR Bullet Fixer"}
                </h4>
                <p className="font-mono text-xs text-tan-dim mb-3">
                  Rewrite any resume bullet point into 3 high-impact STAR
                  formulas.
                </p>
                <button
                  type="button"
                  onClick={() => setShowStudioRewriter(true)}
                  className="btn-ghost !border-amber-400/40 text-paper hover:!border-amber-400 !text-xs !py-2 !px-3 w-full justify-center font-bold"
                >
                  ⚡ Open Rewriter Studio
                </button>
              </div>

              {/* JD Match Card */}
              <div className="border border-stamp/40 bg-gradient-to-r from-stamp/10 via-[#1C160E] to-transparent rounded p-4">
                <div className="flex items-center gap-2 mb-1">
                  <span className="text-lg">🎯</span>
                  <span className="font-mono text-[10px] text-stamp uppercase tracking-widest font-bold">
                    ROLE TAILORING // ATS CHECK
                  </span>
                </div>
                <h4 className="font-display text-sm text-paper mb-1">
                  {isHinglish
                    ? "Specific job ke liye match karo"
                    : "Match against Job Description"}
                </h4>
                <p className="font-mono text-xs text-tan-dim mb-3">
                  Match this resume against a target JD to find missing ATS
                  keywords.
                </p>
                <Link
                  to={`/match?roast_id=${result.id}`}
                  className="btn-primary !text-xs !py-2 !px-3 w-full justify-center flex items-center gap-1.5"
                >
                  <span>Match With JD →</span>
                </Link>
              </div>

              {/* Visual Share Card Generator */}
              <ShareCardGenerator result={result} />

              {/* Referral Challenge */}
              <ReferralChallenge />

              {/* 1-Click Friend Battle Challenge */}
              <div className="border border-amber-500/30 bg-amber-500/[0.06] rounded p-4 text-left">
                <p className="font-display text-sm text-paper mb-1">
                  ⚔️{" "}
                  {isHinglish
                    ? "Dost ko 1-on-1 Battle Challenge bhejo"
                    : "Challenge a Friend to Beat Your Score"}
                </p>
                <p className="font-mono text-xs text-tan-dim mb-3">
                  {isHinglish
                    ? `Apna ${result.overall_score}/100 score share karo aur dekho dost jeet pata hai ya nahi.`
                    : `Dare a friend to beat your ${result.overall_score}/100 score in the Battle Arena.`}
                </p>
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={handleCopyChallenge}
                    className="btn-primary !text-xs !py-1.5 !px-3 flex-1 justify-center"
                  >
                    {challengeCopied
                      ? "✓ Challenge Link Copied!"
                      : "⚔️ Copy Battle Dare"}
                  </button>
                  <a
                    href={`https://api.whatsapp.com/send?text=${encodeURIComponent(
                      isHinglish
                        ? `Mera Resume Roast score ${result.overall_score}/100 aaya 🔥 Himmat hai toh mera score beat karke dikha: ${challengeBattleUrl}`
                        : `I scored ${result.overall_score}/100 on ResumeRoast 🔥 Think your resume is better? Beat my score: ${challengeBattleUrl}`,
                    )}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="btn-ghost !text-xs !py-1.5 !px-3 text-emerald-400 border-emerald-500/30 hover:border-emerald-400"
                  >
                    WhatsApp 📲
                  </a>
                </div>
              </div>

              {/* Wall of Shame Opt-in */}
              <div className="border border-white/[0.08] bg-white/[0.02] rounded p-4">
                <p className="font-display text-sm text-paper mb-1">
                  📢{" "}
                  {isHinglish
                    ? "Public Wall pe post karo"
                    : "Post to Public Wall"}
                </p>
                <p className="font-mono text-xs text-tan-dim mb-3">
                  {isHinglish
                    ? "Saare personal details anonymize ho jayenge."
                    : "All personal details are stripped and sanitized."}
                </p>
                <button
                  type="button"
                  disabled={wallPublishing || wallPublished}
                  onClick={async () => {
                    if (wallPublished || wallPublishing) return;
                    try {
                      setWallPublishing(true);
                      setWallError(null);
                      await axios.post("/api/wall/publish", {
                        roast_id: result.id,
                      });
                      setWallPublished(true);
                    } catch {
                      setWallError(
                        isHinglish
                          ? "Wall pe post karne mein dikkat aayi. Dobara try karein."
                          : "Could not publish to Wall right now. Please try again.",
                      );
                    } finally {
                      setWallPublishing(false);
                    }
                  }}
                  className="btn-ghost !text-xs !py-1.5 !px-3 text-amber-400 hover:border-amber-400 w-full justify-center"
                >
                  {wallPublishing
                    ? "Publishing…"
                    : wallPublished
                      ? "✓ Added to Wall!"
                      : "Post to Wall"}
                </button>
              </div>
            </div>

            {/* Always-visible 1-Click Friend Battle Challenge on Mobile */}
            <div className="border border-amber-500/30 bg-amber-500/[0.06] rounded p-4 text-left mt-4">
              <p className="font-display text-sm text-paper mb-1">
                ⚔️{" "}
                {isHinglish
                  ? `Dost ko ${result.overall_score}/100 beat karne ka dare do`
                  : `Challenge a Friend to Beat ${result.overall_score}/100`}
              </p>
              <p className="font-mono text-xs text-tan-dim mb-3">
                {isHinglish
                  ? "Direct Battle Arena link bhejo — dekhte hain kiska resume heavy hai."
                  : "Send a 1-click Battle Arena dare link and see whose resume survives."}
              </p>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={handleCopyChallenge}
                  className="btn-primary !text-xs !py-1.5 !px-3 flex-1 justify-center"
                >
                  {challengeCopied
                    ? "✓ Challenge Link Copied!"
                    : "⚔️ Copy Battle Dare"}
                </button>
                <a
                  href={`https://api.whatsapp.com/send?text=${encodeURIComponent(
                    isHinglish
                      ? `Mera Resume Roast score ${result.overall_score}/100 aaya 🔥 Himmat hai toh mera score beat karke dikha: ${challengeBattleUrl}`
                      : `I scored ${result.overall_score}/100 on ResumeRoast 🔥 Think your resume is better? Beat my score: ${challengeBattleUrl}`,
                  )}`}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="btn-ghost !text-xs !py-1.5 !px-3 text-emerald-400 border-emerald-500/30 hover:border-emerald-400"
                >
                  WhatsApp 📲
                </a>
              </div>
            </div>
          </section>
        ) : (
          /* Desktop Tier C: Full Spacious Sequential Layout */
          <div className="space-y-16">
            {/* ── 2.2 B.3 Papa Proud Meter Gag Score ── */}
            <section aria-label="Papa Proud Meter" className="pt-2">
              <PapaProudMeter overallScore={result.overall_score} />
            </section>

            {/* ── 2.5 WhatsApp Voice Note Roast Module ── */}
            <section aria-label="WhatsApp Voice Note Roast" className="pt-2">
              <VoiceNoteBubble
                roastId={result.id}
                oneLineVerdict={result.one_line_verdict}
              />
            </section>

            {/* ── 2.7 B.7 Meme-able Worst-Line Badge ── */}
            {worstIssue && (
              <section aria-label="Worst Bullet Trophy">
                <WorstLineTrophy issue={worstIssue} />
              </section>
            )}

            {/* ── 2.8 Roast Back / Argue with AI (Interactive Comeback Chat) ── */}
            <section aria-label="Roast Back Chat" className="pt-2">
              <RoastBackChat
                roastId={result.id}
                overallScore={result.overall_score}
                verdict={result.one_line_verdict}
              />
            </section>

            {/* ── 5.5 Score Journey Roadmap ── */}
            <section aria-label="Score Journey Roadmap" className="pt-2">
              <ScoreJourney
                currentScore={result.overall_score}
                band={result.band}
                totalIssues={result.total_issues}
              />
            </section>

            {/* ── 5.6 Interview Hot-Seat Interactive Card ── */}
            <section
              aria-label="Interview Hot-Seat"
              className="max-w-[640px] mx-auto text-left border border-amber-500/30 bg-gradient-to-br from-[#1C160E] to-[#120F0C] rounded-sm p-6 shadow-xl relative overflow-hidden"
            >
              <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
                <div>
                  <div className="flex items-center gap-2 mb-1">
                    <span className="text-xl">🔥</span>
                    <span className="font-mono text-[10px] text-amber-400 uppercase tracking-widest font-bold">
                      INTERVIEW READINESS // AI HOT-SEAT
                    </span>
                  </div>
                  <h3 className="font-display text-lg sm:text-xl text-paper">
                    {isHinglish
                      ? "Interview Hot-Seat: Trap Questions & STAR Scripts"
                      : "Interview Hot-Seat: Trap Questions & STAR Scripts"}
                  </h3>
                  <p className="font-mono text-xs text-tan-dim mt-1 leading-relaxed">
                    {isHinglish
                      ? "Recruiters aapki resume ki kamzoriyon par kya grilling karenge? Hear interviewer audio & master winning answers."
                      : "Prepare for the exact tough questions hiring managers will ask based on your flagged flaws, complete with audio drills."}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setIsInterviewModalOpen(true)}
                  className="btn-primary shrink-0 !text-xs !py-2.5 !px-4 flex items-center gap-1.5 font-bold whitespace-nowrap !bg-amber-600 hover:!bg-amber-500 text-black"
                >
                  <span>🔥 Open Hot-Seat Drill</span>
                </button>
              </div>
            </section>

            {/* ── 5.7 Before vs After Makeover Card ── */}
            <section
              aria-label="Before vs After Makeover"
              className="max-w-[640px] mx-auto text-left border border-cyan-500/30 bg-gradient-to-br from-[#0E161C] to-[#0C1115] rounded-sm p-6 shadow-xl relative overflow-hidden"
            >
              <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
                <div>
                  <div className="flex items-center gap-2 mb-1">
                    <span className="text-xl">🔄</span>
                    <span className="font-mono text-[10px] text-cyan-400 uppercase tracking-widest font-bold">
                      SIDE-BY-SIDE MAKEOVER // BEFORE VS AFTER
                    </span>
                  </div>
                  <h3 className="font-display text-lg sm:text-xl text-paper">
                    {isHinglish
                      ? "Flawed Lines vs ATS Drop-In Rewrites"
                      : "Flawed Lines vs ATS Drop-In Rewrites"}
                  </h3>
                  <p className="font-mono text-xs text-tan-dim mt-1 leading-relaxed">
                    {isHinglish
                      ? "Dekhiye har kamzor line ka metric-backed drop-in replacement jo score ko 88+ tak le jaata hai."
                      : "Inspect each flagged flaw alongside its metric-backed STAR replacement to boost your score to 88+."}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setIsMakeoverModalOpen(true)}
                  className="btn-primary shrink-0 !text-xs !py-2.5 !px-4 flex items-center gap-1.5 font-bold whitespace-nowrap !bg-cyan-600 hover:!bg-cyan-500 text-black"
                >
                  <span>🔄 View Makeover</span>
                </button>
              </div>
            </section>

            {/* ── 5.8 Official Parody Certificate Download Card ── */}
            <section
              aria-label="Official Evaluation Diploma"
              className="max-w-[640px] mx-auto text-left border-2 border-dashed border-amber-500/40 bg-gradient-to-br from-[#1C160E] to-[#120F0C] rounded-sm p-6 shadow-xl relative overflow-hidden"
            >
              <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
                <div>
                  <div className="flex items-center gap-2 mb-1">
                    <span className="text-xl">📜</span>
                    <span className="font-mono text-[10px] text-amber-400 uppercase tracking-widest font-bold">
                      OFFICIAL EVALUATION DIPLOMA // PARODY PDF
                    </span>
                  </div>
                  <h3 className="font-display text-lg sm:text-xl text-paper">
                    {isHinglish
                      ? "Official Parody Certificate Download Karo"
                      : "Download Official Parody Certificate"}
                  </h3>
                  <p className="font-mono text-xs text-tan-dim mt-1 leading-relaxed">
                    {isHinglish
                      ? "High-res printable PDF with wax seal stamp, score verdict, and official parody title."
                      : "High-res printable PDF with wax seal stamp, score verdict, and official parody title."}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={handleDownloadCertificate}
                  disabled={downloadingCert}
                  className="btn-primary shrink-0 !text-xs !py-2.5 !px-4 flex items-center gap-1.5 font-bold whitespace-nowrap"
                >
                  <span>
                    {downloadingCert
                      ? isHinglish
                        ? "Generating PDF…"
                        : "Generating PDF…"
                      : isHinglish
                        ? "Download Certificate (PDF)"
                        : "Download Certificate (PDF)"}
                  </span>
                  <span>📥</span>
                </button>
              </div>
            </section>

            {/* ── LinkedIn 3-Slide Carousel PDF Card ── */}
            <section
              aria-label="LinkedIn Document Carousel"
              className="max-w-[640px] mx-auto text-left border-2 border-dashed border-cyan-500/40 bg-gradient-to-br from-[#0E171C] to-[#0A1014] rounded-sm p-6 shadow-xl relative overflow-hidden"
            >
              <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
                <div>
                  <div className="flex items-center gap-2 mb-1">
                    <span className="text-xl">📱</span>
                    <span className="font-mono text-[10px] text-cyan-400 uppercase tracking-widest font-bold">
                      LINKEDIN VIRAL CAROUSEL // 3-SLIDE PDF
                    </span>
                  </div>
                  <h3 className="font-display text-lg sm:text-xl text-paper">
                    {isHinglish
                      ? "LinkedIn Carousel PDF Download Karo"
                      : "Download LinkedIn Carousel PDF"}
                  </h3>
                  <p className="font-mono text-xs text-tan-dim mt-1 leading-relaxed">
                    {isHinglish
                      ? "1080x1080 swipeable PDF carousel ready to upload directly as a LinkedIn document post."
                      : "Square swipeable 3-slide PDF formatted for high-reach LinkedIn document posts."}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={handleDownloadCarousel}
                  disabled={downloadingCarousel}
                  className="btn-primary shrink-0 !bg-cyan-500 !text-black hover:!bg-cyan-400 !text-xs !py-2.5 !px-4 flex items-center gap-1.5 font-bold whitespace-nowrap"
                >
                  <span>
                    {downloadingCarousel
                      ? isHinglish
                        ? "Generating Carousel…"
                        : "Generating Carousel…"
                      : isHinglish
                        ? "Download Carousel (PDF)"
                        : "Download Carousel (PDF)"}
                  </span>
                  <span>📥</span>
                </button>
              </div>
            </section>

            {/* ── AI Bullet Improver Studio Card ── */}
            <section
              aria-label="AI Bullet Improver Studio"
              className="max-w-[640px] mx-auto text-left border border-amber-500/30 bg-gradient-to-r from-amber-500/10 via-[#1C160E] to-transparent rounded-sm p-5 shadow-xl relative overflow-hidden"
            >
              <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
                <div>
                  <div className="flex items-center gap-2 mb-1">
                    <span className="text-xl">⚡</span>
                    <span className="font-mono text-[10px] text-amber-400 uppercase tracking-widest font-bold">
                      STAR FORMULA REWRITER STUDIO
                    </span>
                  </div>
                  <h3 className="font-display text-lg text-paper">
                    {isHinglish
                      ? "Resume Bullets Ko Auto-Fix Karo"
                      : "Fix Any Bullet With AI"}
                  </h3>
                  <p className="font-mono text-xs text-tan-dim mt-0.5">
                    {isHinglish
                      ? "Apne resume ka koi bhi bullet point paste karo aur 3 high-impact versions pao."
                      : "Paste any weak line from your resume and generate 3 quantified, ATS-ready rewrites."}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setShowStudioRewriter(true)}
                  className="btn-ghost shrink-0 !border-amber-400/40 text-paper hover:!border-amber-400 !text-xs !py-2.5 !px-4 flex items-center gap-1.5 font-bold whitespace-nowrap"
                >
                  <span>⚡</span>
                  <span>
                    {isHinglish
                      ? "Open Rewriter Studio"
                      : "Open Rewriter Studio"}
                  </span>
                </button>
              </div>
            </section>

            {/* ── 5.9 Role-Specific JD Match CTA Card (ATS Reality Check) ── */}
            <section
              aria-label="Job Description Match CTA"
              className="max-w-[640px] mx-auto text-left border border-stamp/40 bg-gradient-to-r from-stamp/10 via-[#1C160E] to-transparent rounded-sm p-6 shadow-xl relative overflow-hidden"
            >
              <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-5">
                <div>
                  <div className="flex items-center gap-2 mb-1.5">
                    <span className="text-xl">🎯</span>
                    <span className="font-mono text-[10px] text-stamp uppercase tracking-widest font-bold">
                      {isHinglish
                        ? "ROLE TAILORING // ATS REALITY CHECK"
                        : "ROLE TAILORING // ATS REALITY CHECK"}
                    </span>
                    <span className="font-mono text-[9px] bg-stamp/20 text-paper border border-stamp/40 px-1.5 py-0.2 rounded-xs">
                      NEW
                    </span>
                  </div>
                  <h3 className="font-display text-lg sm:text-xl text-paper">
                    {isHinglish
                      ? "Kisi specific company mein apply kar rahe ho?"
                      : "Applying to a specific company or role?"}
                  </h3>
                  <p className="font-mono text-xs text-tan-dim mt-1 leading-relaxed">
                    {isHinglish
                      ? "Isi resume ko unke exact Job Description ke saath match karo bina re-upload kiye. Pata lagao kaunse keywords missing hain."
                      : "Match this roasted resume against their exact Job Description without re-uploading. Detect missing ATS keyword traps and get tailored rewrites."}
                  </p>
                </div>
                <Link
                  to={`/match?roast_id=${result.id}`}
                  className="btn-primary shrink-0 !text-xs !py-3 !px-5 flex items-center gap-2 font-display tracking-wider uppercase whitespace-nowrap shadow-lg shadow-stamp/20 hover:scale-[1.02] active:scale-[0.98] transition-transform"
                >
                  <span>
                    {isHinglish
                      ? "JD Se Match Karo →"
                      : "Match With Job Description →"}
                  </span>
                </Link>
              </div>
            </section>

            {/* ── 6. Live Share Card Generation Module ── */}
            <section aria-label="Share score card" className="pt-6">
              <div className="max-w-[640px] mx-auto text-left mb-6">
                <p className="section-label mb-1">
                  {isHinglish ? "DAMAGE SHARE KARO" : "SHARE THE DAMAGE"}
                </p>
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <h2 className="font-display text-xl text-paper">
                    {isHinglish
                      ? "Shareable Grade Card"
                      : "Shareable Grade Card"}
                  </h2>
                  {/* Quick 1-Click Viral Share Suite */}
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => {
                        const shareText = `My resume scored ${result.overall_score}/100 on Resume Roast 💀🔥!\n\nVerdict: "${result.one_line_verdict}"\n\nFind out how brutal yours is: ${getAppUrl()}`;
                        window.open(
                          `https://twitter.com/intent/tweet?text=${encodeURIComponent(shareText)}`,
                          "_blank",
                        );
                      }}
                      className="btn-ghost !text-xs !py-1.5 !px-3 flex items-center gap-1.5 hover:!border-sky-500 hover:text-sky-400 font-mono"
                      title="Share roast on X"
                    >
                      <span>𝕏 Share on X</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => setIsStoryModalOpen(true)}
                      className="btn-ghost !text-xs !py-1.5 !px-3 flex items-center gap-1.5 text-purple-300 border-purple-500/40 hover:bg-purple-500/10 font-mono"
                      title="Open 9:16 Story Card for Instagram & WhatsApp"
                    >
                      <span>📱 9:16 Story Card</span>
                    </button>
                  </div>
                </div>
              </div>

              <ShareCardGenerator result={result} />
            </section>

            {/* ── 6.2 B.5 Referral Dare Challenge ── */}
            <section aria-label="Referral Challenge" className="space-y-4">
              <ReferralChallenge />

              <div className="max-w-[640px] mx-auto border border-amber-500/30 bg-amber-500/[0.06] rounded-lg p-5 text-left">
                <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
                  <div>
                    <p className="font-display text-base text-paper">
                      ⚔️{" "}
                      {isHinglish
                        ? `Dost ko ${result.overall_score}/100 beat karne ka dare do`
                        : `Challenge a Friend to Beat ${result.overall_score}/100`}
                    </p>
                    <p className="font-mono text-xs text-tan-dim mt-1">
                      {isHinglish
                        ? "Direct Battle Arena link bhejo — dekhte hain kiska resume heavy hai."
                        : "Send a 1-click Battle Arena dare link and see whose resume survives."}
                    </p>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <button
                      type="button"
                      onClick={handleCopyChallenge}
                      className="btn-primary !text-xs !py-2 !px-3.5"
                    >
                      {challengeCopied
                        ? "✓ Copied!"
                        : "⚔️ Copy Battle Dare"}
                    </button>
                    <a
                      href={`https://api.whatsapp.com/send?text=${encodeURIComponent(
                        isHinglish
                          ? `Mera Resume Roast score ${result.overall_score}/100 aaya 🔥 Himmat hai toh mera score beat karke dikha: ${challengeBattleUrl}`
                          : `I scored ${result.overall_score}/100 on ResumeRoast 🔥 Think your resume is better? Beat my score: ${challengeBattleUrl}`,
                      )}`}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="btn-ghost !text-xs !py-2 !px-3 text-emerald-400 border-emerald-500/30 hover:border-emerald-400"
                    >
                      WhatsApp 📲
                    </a>
                  </div>
                </div>
              </div>
            </section>

            {/* ── 6.5 Wall of Shame / Wall of Fame Opt-in Widget ── */}
            <section
              aria-label="Post to Wall of Shame"
              className="max-w-[640px] mx-auto text-left border border-white/[0.08] bg-white/[0.02] rounded-lg p-6"
            >
              <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
                <div>
                  <p className="font-display text-base text-paper flex items-center gap-2">
                    <span>
                      {isHinglish
                        ? "📢 Public Wall pe anonymously daal do"
                        : "📢 Post anonymously to Public Wall"}
                    </span>
                  </p>
                  <p className="font-mono text-xs text-tan-dim mt-1 leading-relaxed">
                    {isHinglish
                      ? "Saare naam, email, aur company details publicly show hone se pehle sanitize ho jaate hain."
                      : "All names, emails, and company details are stripped and sanitized before public listing."}
                  </p>
                </div>

                <button
                  type="button"
                  disabled={wallPublishing || wallPublished}
                  onClick={async () => {
                    if (wallPublished || wallPublishing) return;
                    try {
                      setWallPublishing(true);
                      setWallError(null);
                      await axios.post("/api/wall/publish", {
                        roast_id: result.id,
                      });
                      setWallPublished(true);
                    } catch (err) {
                      console.error("Failed to post to wall:", err);
                      setWallError(
                        isHinglish
                          ? "Wall pe post karne mein dikkat aayi. Dobara try karein."
                          : "Could not publish to Wall right now. Please try again.",
                      );
                    } finally {
                      setWallPublishing(false);
                    }
                  }}
                  className="btn-ghost shrink-0 text-xs text-amber-400 hover:border-amber-400 disabled:opacity-60 disabled:cursor-not-allowed"
                >
                  {wallPublishing
                    ? isHinglish
                      ? "Publishing…"
                      : "Publishing…"
                    : wallPublished
                      ? isHinglish
                        ? "✓ Wall pe post ho gaya!"
                        : "✓ Added to Wall!"
                      : isHinglish
                        ? "Wall pe daal do"
                        : "Post to Wall"}
                </button>
              </div>
            </section>
          </div>
        )}

        {/* ── 7. Bottom Navigation ── */}
        <div className="pt-8 flex flex-wrap justify-center gap-4">
          <Link
            to={`/match?roast_id=${result.id}`}
            className="btn-ghost !border-stamp/50 text-paper hover:bg-stamp/10 font-mono"
          >
            {isHinglish
              ? "🎯 JD Match Mode Try Karo"
              : "🎯 Match with Job Description"}
          </Link>
          <Link to="/battle" className="btn-ghost">
            {isHinglish ? "⚔️ 1-on-1 Battle Try Karo" : "⚔️ Try 1-on-1 Battle"}
          </Link>
          <Link to="/wall" className="btn-ghost">
            {isHinglish
              ? "🔥 Wall of Shame/Fame Dekho"
              : "🔥 View Wall of Shame/Fame"}
          </Link>
          <Link to="/roast" className="btn-ghost">
            {isHinglish ? "Dusra resume roast karo" : "Roast Another Resume"}
          </Link>
        </div>
      </div>

      <div className="mt-20">
        <Footer />
      </div>

      {/* ── AI Interview Hot-Seat Modal ── */}
      <InterviewHotSeatModal
        isOpen={isInterviewModalOpen}
        onClose={() => setIsInterviewModalOpen(false)}
        roastId={result.id}
      />

      {/* ── Before vs After Makeover Modal ── */}
      <ResumeMakeoverModal
        isOpen={isMakeoverModalOpen}
        onClose={() => setIsMakeoverModalOpen(false)}
        overallScore={result.overall_score}
        oneLineVerdict={result.one_line_verdict}
        issues={result.issues || []}
        strengths={result.strengths || []}
      />

      {/* ── 9:16 Instagram & WhatsApp Story Card Modal ── */}
      <StoryCardModal
        isOpen={isStoryModalOpen}
        onClose={() => setIsStoryModalOpen(false)}
        result={result}
      />

      {/* ── AI Bullet Rewriter Studio Modal ── */}
      <BulletRewriterModal
        isOpen={showStudioRewriter}
        onClose={() => setShowStudioRewriter(false)}
      />

      {/* ── Pro Launching Soon Waitlist Modal ── */}
      <WaitlistModal
        isOpen={showWaitlistModal}
        onClose={() => setShowWaitlistModal(false)}
        source="results_page_hidden_flaws"
        headline="Pro Launching Soon 🔜"
        subheadline="All hidden flaws, drop-in bullet rewrites, and uncensored deep roasts unlock the moment Pro goes live. Join the waitlist for launch priority and early-bird perks."
      />
    </main>
  );
}
