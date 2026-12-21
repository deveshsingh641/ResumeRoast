import { useState, useEffect, useRef } from "react";
import { Link } from "react-router-dom";
import axios from "axios";
import { useTranslation } from "react-i18next";
import { normalizeLang } from "@/i18n/detector";
import { useAppStore, type Issue } from "@/store/useAppStore";
import { getHinglishTag } from "@/utils/categoryTags";
import WaitlistModal from "@/components/WaitlistModal";
import BulletRewriterModal from "@/components/BulletRewriterModal";

export function getCategoryColor(category: string): string {
  switch (category) {
    case "buzzword":
    case "no-metrics":
    case "typo":
      return "#E8422D"; // --stamp
    case "formatting":
    case "length":
      return "#FFB93C"; // --ember
    default:
      return "#8A8168"; // --tan-dim
  }
}

interface IssueCardProps {
  issue: Issue;
  rank: number;
  locked?: boolean;
  roastId?: string;
}

export function IssueCard({
  issue,
  rank,
  locked = false,
  roastId = "default",
}: IssueCardProps) {
  const { i18n } = useTranslation();
  const isHinglish = normalizeLang(i18n.language) === "hi-IN";
  const isPro = useAppStore((state) => state.usage?.is_pro) ?? false;
  const isDemo =
    roastId === "demo" ||
    roastId === "demo-roast" ||
    roastId === "sample-roast-1" ||
    roastId.startsWith("demo-");
  const isFixLocked = !isPro && !isDemo && rank > 1;
  const [showFix, setShowFix] = useState(false);
  const [showWaitlist, setShowWaitlist] = useState(false);
  const [showRewriter, setShowRewriter] = useState(false);
  const [showTryLive, setShowTryLive] = useState(false);
  const [editedBullet, setEditedBullet] = useState(issue.quoted_text || "");
  const [rescoring, setRescoring] = useState(false);
  const [rescoreResult, setRescoreResult] = useState<{
    before_score: number;
    after_score: number;
    delta: number;
    feedback: string;
  } | null>(null);
  const categoryColor = getCategoryColor(issue.category);
  const tagLabel =
    issue.badge_label?.trim() ||
    (isHinglish
      ? getHinglishTag(issue.category)
      : (issue.category || "FLAGGED").toUpperCase().replace(/-/g, " "));

  // 1.2 WhatsApp "Typing..." Indicator State & Session Cache
  const cardRef = useRef<HTMLDivElement>(null);
  const cacheKey = `seen_roast_${roastId}_issue_${rank}_${issue?.quoted_text ? issue.quoted_text.slice(0, 20) : "empty"}`;
  const alreadySeen =
    typeof window !== "undefined" && Boolean(sessionStorage.getItem(cacheKey));

  const [isTyping, setIsTyping] = useState(false);
  const [isRevealed, setIsRevealed] = useState(alreadySeen || locked);

  useEffect(() => {
    if (alreadySeen || locked || isRevealed) return;

    // Fallback safety timer so cards are always revealed even in fast-scroll or headless viewports
    const fallbackTimer = setTimeout(() => {
      setIsTyping(false);
      setIsRevealed(true);
    }, 850);

    let revealTimer: ReturnType<typeof setTimeout> | null = null;
    const observer = new IntersectionObserver(
      (entries) => {
        const [entry] = entries;
        if (entry.isIntersecting) {
          setIsTyping(true);
          revealTimer = setTimeout(() => {
            setIsTyping(false);
            setIsRevealed(true);
            try {
              sessionStorage.setItem(cacheKey, "true");
            } catch {}
          }, 450);
          observer.disconnect();
        }
      },
      { threshold: 0.05 },
    );

    if (cardRef.current) {
      observer.observe(cardRef.current);
    }

    return () => {
      clearTimeout(fallbackTimer);
      if (revealTimer) clearTimeout(revealTimer);
      observer.disconnect();
    };
  }, [alreadySeen, locked, isRevealed, cacheKey]);

  return (
    <div
      ref={cardRef}
      className="relative bg-bg border border-white/[0.08] rounded-r-sm rounded-l-none p-5 transition-colors duration-150 hover:border-white/[0.2] hover:bg-white/[0.015] hover:shadow-xl group"
      style={{
        borderLeft: `3px solid ${categoryColor}`,
      }}
    >
      {/* Locked overlay (Frosted blur over real content) */}
      {locked && (
        <div className="absolute inset-0 z-10 flex flex-col items-center justify-center gap-3 backdrop-blur-[6px] bg-bg/70 px-4 text-center rounded-r-sm">
          <svg
            width="24"
            height="24"
            viewBox="0 0 24 24"
            fill="none"
            stroke="#8A8168"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <rect x="3" y="11" width="18" height="11" rx="2" ry="2" />
            <path d="M7 11V7a5 5 0 0 1 10 0v4" />
          </svg>
          <p className="font-mono text-xs text-tan">
            Issue #{rank} Free tier mein locked hai bhai 🔒
          </p>
          <Link
            to="/pricing"
            className="btn-ghost btn-ghost-sm !border-stamp/40 text-paper hover:!border-stamp transition-colors flex items-center gap-1.5"
          >
            <span>Unlock Full Fix (₹29) →</span>
          </Link>

          <WaitlistModal
            isOpen={showWaitlist}
            onClose={() => setShowWaitlist(false)}
            source={`issue_card_locked_${rank}`}
            headline="Pro Launching Soon 🔜"
            subheadline="Locked issues, all hidden flaws, and drop-in bullet rewrites unlock the second Pro goes live. Join the waitlist for launch priority and early-bird perks."
          />
        </div>
      )}

      {/* Main card content */}
      <div className={locked ? "select-none pointer-events-none" : ""}>
        {/* Header Row */}
        <div className="flex items-center justify-between gap-2 mb-3">
          <span
            className="font-mono text-[10px] font-semibold tracking-wider uppercase px-2 py-0.5 rounded-sm transition-all duration-200 group-hover:brightness-125"
            style={{
              color: categoryColor,
              backgroundColor: `${categoryColor}15`,
              border: `1px solid ${categoryColor}40`,
            }}
          >
            {tagLabel}
          </span>
          <span className="font-mono text-xs text-tan-dim">
            #{String(rank).padStart(2, "0")}
          </span>
        </div>

        {/* Monospace Quoted Original Text with subtle --paper wash */}
        <div className="font-mono text-xs text-paper bg-[#F5EFE0]/[0.06] border border-white/[0.04] rounded-sm px-3 py-2 mb-3 leading-relaxed">
          <span className="text-tan-dim select-none mr-1">"</span>
          <span className="text-paper">{issue.quoted_text}</span>
          <span className="text-tan-dim select-none ml-1">"</span>
        </div>

        {/* 1.2 WhatsApp Typing Indicator Understated Bouncing Dots Bubble */}
        {isTyping && !isRevealed && (
          <div
            role="status"
            aria-label="Roast line typing..."
            className="flex items-center gap-2 py-1 px-3 bg-white/[0.04] border border-white/[0.08] rounded-full w-fit mb-3 select-none"
          >
            <span className="font-mono text-[10px] text-tan-dim tracking-wider">
              typing…
            </span>
            <div className="flex items-center gap-1.5 py-0.5">
              <span
                className="w-1.5 h-1.5 rounded-full bg-tan-dim typing-dot"
                style={{ animationDelay: "0ms" }}
              />
              <span
                className="w-1.5 h-1.5 rounded-full bg-tan-dim typing-dot"
                style={{ animationDelay: "150ms" }}
              />
              <span
                className="w-1.5 h-1.5 rounded-full bg-tan-dim typing-dot"
                style={{ animationDelay: "300ms" }}
              />
            </div>
          </div>
        )}

        {/* Brutally honest critique text (Revealed once typing completes) */}
        {isRevealed && (
          <p className="font-body text-sm text-tan mb-3 leading-relaxed animate-fadeIn">
            {issue.roast}
          </p>
        )}

        {/* Fix button & toggleable suggested rewrite (Issue #1 & demo free; #2+ locked behind ₹29 pass) */}
        {isRevealed && issue.fix && isFixLocked ? (
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2 bg-stamp/[0.06] border border-stamp/25 rounded-sm px-3 py-2">
            <span className="font-mono text-[11px] text-tan">
              🔒{" "}
              {isHinglish
                ? "Exact rewrite, AI STAR & Live Re-score locked hai."
                : "Exact rewrite, AI STAR & Live Re-score locked."}
            </span>
            <Link
              to="/pricing"
              className="font-mono text-[11px] font-bold text-amber-300 hover:text-amber-200 underline underline-offset-2 shrink-0"
            >
              {isHinglish ? "Unlock Fix (₹29) →" : "Unlock Fix — ₹29 →"}
            </Link>
          </div>
        ) : isRevealed && issue.fix ? (
          <div>
            <div className="flex flex-wrap items-center gap-2 sm:gap-3">
              <button
                type="button"
                onClick={() => setShowFix((v) => !v)}
                className="font-mono text-xs text-ember hover:underline flex items-center gap-1.5 focus:outline-none"
                aria-expanded={showFix}
              >
                <span className="select-none">{showFix ? "−" : "+"}</span>
                <span>
                  {showFix
                    ? isHinglish
                      ? "Fix chhupao (−)"
                      : "Hide Fix (−)"
                    : isHinglish
                      ? "Fix dekh le (+)"
                      : "Show Fix (+)"}
                </span>
              </button>

              <button
                type="button"
                onClick={() => setShowRewriter(true)}
                className="font-mono text-[11px] text-amber-400/90 hover:text-amber-300 flex items-center gap-1 px-2 py-0.5 rounded bg-amber-400/10 border border-amber-400/20 hover:border-amber-400/40 transition-all focus:outline-none"
                title="Generate 3 AI STAR rewrites"
              >
                <span>⚡</span>
                <span>{isHinglish ? "AI Rewrite" : "AI Rewrite"}</span>
              </button>

              <button
                type="button"
                onClick={() => setShowTryLive((v) => !v)}
                className="font-mono text-[11px] text-emerald-400/90 hover:text-emerald-300 flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-400/10 border border-emerald-400/20 hover:border-emerald-400/40 transition-all focus:outline-none cursor-pointer"
                title="Edit this bullet and test your new score live"
              >
                <span>🧪</span>
                <span>{isHinglish ? "Try Fix Live" : "Try Fix Live"}</span>
              </button>
            </div>

            {showTryLive && (
              <div className="mt-3 bg-black/40 border border-emerald-500/25 rounded-sm p-3 space-y-2.5">
                <p className="font-mono text-[10px] uppercase tracking-wider text-emerald-400 font-bold">
                  🧪{" "}
                  {isHinglish
                    ? "Apni Line Edit Karke Score Test Karo:"
                    : "Edit Bullet & Re-Score Live:"}
                </p>
                <textarea
                  rows={2}
                  value={editedBullet}
                  onChange={(e) => setEditedBullet(e.target.value)}
                  className="w-full bg-black/60 border border-white/15 rounded px-2.5 py-1.5 text-xs font-mono text-paper focus:outline-none focus:border-emerald-400 resize-none"
                />
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <button
                    type="button"
                    disabled={rescoring || editedBullet.trim().length < 5}
                    onClick={async () => {
                      try {
                        setRescoring(true);
                        const { data } = await axios.post(
                          "/api/roast/rescore-bullet",
                          {
                            original_bullet: issue.quoted_text || "",
                            edited_bullet: editedBullet.trim(),
                            language: isHinglish ? "hi-IN" : "en-US",
                          },
                        );
                        if (data && data.ok) {
                          setRescoreResult(data);
                        }
                      } catch {
                        // ignore
                      } finally {
                        setRescoring(false);
                      }
                    }}
                    className="px-3 py-1 rounded text-[11px] font-mono font-bold bg-emerald-500 hover:bg-emerald-400 text-black transition cursor-pointer disabled:opacity-50"
                  >
                    {rescoring ? "Scoring..." : "Re-score ⚡"}
                  </button>

                  {rescoreResult && (
                    <span
                      className={`font-mono text-xs font-bold ${
                        rescoreResult.delta > 0
                          ? "text-emerald-400"
                          : "text-amber-300"
                      }`}
                    >
                      {rescoreResult.before_score} → {rescoreResult.after_score}{" "}
                      ({rescoreResult.delta >= 0 ? `+${rescoreResult.delta}` : rescoreResult.delta} pts)
                    </span>
                  )}
                </div>
                {rescoreResult && (
                  <p className="font-mono text-[11px] text-tan leading-relaxed">
                    {rescoreResult.feedback}
                  </p>
                )}
              </div>
            )}

            {showFix && (
              <div className="mt-2 bg-[#F5EFE0]/[0.04] border border-white/[0.08] rounded-sm p-3">
                <p className="font-mono text-xs text-tan-dim mb-1 uppercase tracking-wider">
                  {isHinglish
                    ? "Aise Likhna Chahiye Tha:"
                    : "Recommended Rewrite:"}
                </p>
                <p className="font-mono text-xs text-paper leading-relaxed">
                  {issue.fix}
                </p>
              </div>
            )}
          </div>
        ) : null}

        {/* AI Bullet Rewriter Modal */}
        <BulletRewriterModal
          isOpen={showRewriter}
          onClose={() => setShowRewriter(false)}
          initialBullet={issue.quoted_text}
        />
      </div>
    </div>
  );
}

interface IssueListProps {
  issues: Issue[];
  totalIssues?: number;
  isTruncated: boolean;
  roastId?: string;
}

export function IssueList({
  issues = [],
  totalIssues,
  isTruncated,
  roastId,
}: IssueListProps) {
  const isPro = useAppStore((state) => state.usage?.is_pro) ?? false;
  const safeIssues = Array.isArray(issues) ? issues : [];
  const effectiveTotal = totalIssues ?? safeIssues.length;
  const lockedCount =
    isTruncated && !isPro ? Math.max(0, effectiveTotal - safeIssues.length) : 0;

  // Real placeholder locked cards for layout-shift-free preview
  const lockedCards: Issue[] = [
    {
      quoted_text:
        "Assisted team members with various ad-hoc engineering duties as needed.",
      category: "no-metrics",
      roast:
        '"Assisted" likh ke credit kyu gawa rahe ho yaar? Exact metric batao na.',
      fix: 'Rewrite karo: "Resolved 45+ critical production bugs in PostgreSQL, reducing ticket backlog by 40%".',
      start_offset: null,
      end_offset: null,
      severity_rank: 4,
    },
    {
      quoted_text:
        "Passionate self-starter with deep enthusiasm for next-generation technology.",
      category: "buzzword",
      roast:
        "Pure buzzword filler hai bhai, recruiter eye-tracking mein instantly skip hota hai 🥱",
      fix: "Adjectives hatao aur shipped projects ke live stack aur metrics daalo.",
      start_offset: null,
      end_offset: null,
      severity_rank: 5,
    },
    {
      quoted_text: "Curriculum Vitae — References available upon request.",
      category: "formatting",
      roast:
        "Prime resume space waste ho raha hai bhai, standard baatein likh ke 💀",
      fix: "Ye line delete karke vertical whitespace ko project links ke liye use karo.",
      start_offset: null,
      end_offset: null,
      severity_rank: 6,
    },
  ].slice(0, lockedCount);

  return (
    <div className="space-y-3 w-full max-w-[640px] mx-auto text-left">
      {safeIssues.map((issue, idx) => (
        <IssueCard
          key={idx}
          issue={issue}
          rank={idx + 1}
          locked={false}
          roastId={roastId}
        />
      ))}
      {lockedCards.map((issue, idx) => (
        <IssueCard
          key={`locked-${idx}`}
          issue={issue}
          rank={safeIssues.length + idx + 1}
          locked={true}
          roastId={roastId}
        />
      ))}
    </div>
  );
}
