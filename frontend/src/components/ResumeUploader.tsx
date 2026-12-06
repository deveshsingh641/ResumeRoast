import React, { useCallback, useRef, useState } from "react";
import axios from "axios";
import { useNavigate, Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { normalizeLang } from "@/i18n/detector";
import { useAppStore } from "@/store/useAppStore";
import ProcessingState from "./ProcessingState";
import WaitlistModal from "./WaitlistModal";

const MAX_SIZE = 5 * 1024 * 1024; // 5MB
const ALLOWED_EXTENSIONS = [".pdf", ".docx"];

function validateFile(file: File, isHinglish = false): string | null {
  if (!file) {
    return isHinglish
      ? "Kripya upload karne ke liye file chunein."
      : "Please select a file to upload.";
  }
  if (file.size === 0) {
    return isHinglish
      ? "Ye file empty hai (0 bytes). Kripya poora resume document upload karein."
      : "That file is empty (0 bytes). Please upload a complete resume document.";
  }
  const lastDot = file.name.lastIndexOf(".");
  const ext = lastDot !== -1 ? file.name.slice(lastDot).toLowerCase() : "";
  if ([".ppt", ".pptx", ".pps", ".ppsx", ".key", ".odp"].includes(ext)) {
    return isHinglish
      ? "Presentation slides (.ppt/.pptx) supported nahi hain. Kripya apna resume PDF ya DOCX format mein upload karein."
      : "Presentation slides (.ppt/.pptx) are not accepted. Resume Roast only grades candidate resumes in PDF or Word (DOCX) format.";
  }
  if (!ALLOWED_EXTENSIONS.includes(ext)) {
    return isHinglish
      ? "Sirf PDF aur DOCX formats supported hain. Text-based resume document upload karein."
      : "Only PDF and DOCX files are supported. Please ensure your resume is in PDF or Word (DOCX) format.";
  }
  if (file.size > MAX_SIZE) {
    return isHinglish
      ? "File size 5MB se chhota hona chahiye."
      : "File size exceeds 5MB limit. Please upload a smaller resume document.";
  }
  return null;
}

export default function ResumeUploader() {
  const navigate = useNavigate();
  const { i18n } = useTranslation();
  const isHinglish = normalizeLang(i18n.language) === "hi-IN";
  const {
    setUploadStatus,
    setUploadError,
    setResult,
    uploadStatus,
    uploadError,
  } = useAppStore();
  const [isDragOver, setIsDragOver] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [showWaitlist, setShowWaitlist] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [persona, setPersona] = useState<
    "default" | "faang_staff" | "yc_founder" | "desi_hr"
  >("default");
  const fileInputRef = useRef<HTMLInputElement>(null);

  const activeError = errorMessage || uploadError;

  const isProcessing =
    isSubmitting ||
    uploadStatus === "uploading" ||
    uploadStatus === "analyzing";

  const processFile = useCallback(
    async (file: File) => {
      if (isProcessing) return; // Prevent double-submit

      const valError = validateFile(file, isHinglish);
      if (valError) {
        setUploadError(null);
        setErrorMessage(valError);
        return;
      }

      setIsSubmitting(true);
      setErrorMessage(null);
      setUploadError(null);
      setUploadStatus("uploading");

      const formData = new FormData();
      formData.append("file", file);
      formData.append("persona", persona);

      try {
        setUploadStatus("analyzing");
        const { data } = await axios.post("/api/roast", formData, {
          headers: { "Content-Type": "multipart/form-data" },
          timeout: 65000,
        });
        setResult(data);
        setUploadStatus("done");
        navigate(`/roast/${data.id}`);
      } catch (err: any) {
        setUploadStatus("idle");
        setIsSubmitting(false);

        let msg: string;
        const detail = err?.response?.data?.detail;

        if (
          typeof detail === "object" &&
          detail?.error === "daily_limit_reached"
        ) {
          msg = detail.message;
        } else if (typeof detail === "string") {
          msg = detail;
        } else if (
          err?.code === "ECONNABORTED" ||
          err?.message?.includes("timeout")
        ) {
          msg = isHinglish
            ? "Grading process time out ho gaya. Dobara try karein — aam taur par ~15 seconds lagte hain."
            : "The grading process timed out. Try again — it usually finishes in ~15 seconds.";
        } else if (!err?.response) {
          msg = isHinglish
            ? "Grading server se connect nahi ho pa rahe hain. Internet check karein aur dobara try karein."
            : "Unable to reach the grading server. Please check your internet connection and try again.";
        } else {
          msg = isHinglish
            ? "Resume analyze karne mein dikkat aayi. Kripya fresh text PDF ya standard DOCX export karke upload karein."
            : "Failed to analyze resume. Please try exporting fresh as a PDF or standard DOCX.";
        }

        setUploadError(msg);
        setErrorMessage(msg);
      } finally {
        setIsSubmitting(false);
      }
    },
    [isProcessing, navigate, persona, setResult, setUploadError, setUploadStatus],
  );

  const handleDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      setIsDragOver(false);
      if (isProcessing) return;
      const file = e.dataTransfer.files[0];
      if (file) {
        processFile(file);
      }
    },
    [isProcessing, processFile],
  );

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (isProcessing) return;
    const file = e.target.files?.[0];
    e.target.value = "";
    if (file) {
      processFile(file);
    }
  };

  // Morph into slim horizontal state when processing
  if (isProcessing) {
    return <ProcessingState />;
  }

  return (
    <div className="w-full">
      {/* Choose Your Judge Persona Selector */}
      <div className="mb-3 text-left">
        <div className="flex items-center justify-between mb-1.5">
          <span className="font-mono text-[10px] sm:text-[11px] uppercase tracking-wider text-tan-dim font-bold">
            ⚖️ {isHinglish ? "Apna Judge Chuno:" : "Choose Your Judge:"}
          </span>
          <span className="font-mono text-[10px] text-amber-400/90">
            {persona === "faang_staff"
              ? "Scale & Systems"
              : persona === "yc_founder"
                ? "Speed & Ownership"
                : persona === "desi_hr"
                  ? "Savage Hinglish"
                  : "Balanced Brutal"}
          </span>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5">
          {[
            { id: "default", icon: "🔥", label: "Desk Grader" },
            { id: "faang_staff", icon: "🏢", label: "FAANG Staff" },
            { id: "yc_founder", icon: "🚀", label: "YC Founder" },
            { id: "desi_hr", icon: "💀", label: "Desi HR" },
          ].map((p) => (
            <button
              key={p.id}
              type="button"
              onClick={() => setPersona(p.id as typeof persona)}
              className={`px-2.5 py-2 rounded-sm font-mono text-[11px] font-semibold border transition-all cursor-pointer flex items-center justify-center gap-1.5 ${
                persona === p.id
                  ? "bg-amber-500/20 border-amber-400 text-amber-300 shadow-sm"
                  : "bg-[#F5EFE0]/[0.03] border-white/10 text-tan-dim hover:text-paper hover:border-white/25"
              }`}
            >
              <span>{p.icon}</span>
              <span className="truncate">{p.label}</span>
            </button>
          ))}
        </div>
      </div>

      {/* Empty Document Slot Dropzone */}
      <div
        role="button"
        tabIndex={0}
        aria-label="Upload resume: drag and drop or press Enter to browse"
        onDragOver={(e) => {
          e.preventDefault();
          if (!isProcessing) setIsDragOver(true);
        }}
        onDragLeave={() => setIsDragOver(false)}
        onDrop={handleDrop}
        onClick={() => !isProcessing && fileInputRef.current?.click()}
        onKeyDown={(e) => {
          if ((e.key === "Enter" || e.key === " ") && !isProcessing) {
            e.preventDefault();
            fileInputRef.current?.click();
          }
        }}
        className={`w-full text-center px-6 py-12 sm:py-16 select-none cursor-pointer transition-all duration-120 ${
          isDragOver
            ? "border border-dashed border-stamp bg-[#E8422D]/[0.08]"
            : "border border-dashed border-tan-dim bg-[#F5EFE0]/[0.04] hover:border-tan hover:bg-[#F5EFE0]/[0.07]"
        } rounded-sm`}
      >
        {/* Document Icon */}
        <div className="flex justify-center mb-4 text-tan-dim">
          <svg
            width="36"
            height="36"
            viewBox="0 0 24 24"
            fill="none"
            stroke={isDragOver ? "#E8422D" : "#8A8168"}
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
            <polyline points="14 2 14 8 20 8" />
            <line x1="12" y1="18" x2="12" y2="12" />
            <polyline points="9 15 12 12 15 15" />
          </svg>
        </div>

        <p className="font-mono text-sm text-paper mb-1">
          {isDragOver
            ? isHinglish
              ? "Abhi chhod do desk pe!"
              : "Drop it on the desk now!"
            : isHinglish
              ? "Apna resume yahan drop karo"
              : "Drop your resume here"}
        </p>
        <p className="font-mono text-xs text-tan-dim mb-6">
          {isHinglish
            ? "PDF ya DOCX format · Max 5MB"
            : "PDF or DOCX format · Max 5MB"}
        </p>

        {/* Primary verb-first button */}
        <button
          type="button"
          tabIndex={-1}
          disabled={isProcessing}
          className="btn-primary"
          onClick={(e) => {
            e.stopPropagation();
            if (!isProcessing) fileInputRef.current?.click();
          }}
        >
          {isHinglish ? "File choose karo" : "Choose File"}
        </button>

        <input
          ref={fileInputRef}
          type="file"
          accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
          className="sr-only"
          disabled={isProcessing}
          onChange={handleFileChange}
          aria-label="Resume file input"
        />
      </div>

      {/* Inline specific error message */}
      {activeError && (
        <div
          role="alert"
          className="mt-3 text-left font-mono text-[13px] text-stamp leading-relaxed flex flex-col gap-1.5 border border-stamp/30 bg-stamp/[0.06] p-3 rounded-sm"
        >
          <div className="flex items-start gap-2">
            <span aria-hidden="true">⚠</span>
            <span>{activeError}</span>
          </div>
          {(activeError.toLowerCase().includes("daily") ||
            activeError.toLowerCase().includes("limit")) && (
            <Link
              to="/pricing"
              className="text-ember underline text-xs font-semibold hover:text-amber-300 ml-5 inline-block text-left"
            >
              {isHinglish
                ? "Get Pro for unlimited daily roasts (₹99) →"
                : "Get Pro for unlimited daily roasts ($1.20 / ₹99) →"}
            </Link>
          )}
        </div>
      )}

      <WaitlistModal
        isOpen={showWaitlist}
        onClose={() => setShowWaitlist(false)}
        source="daily_limit_uploader"
        headline="Pro Launching Soon 🔜"
        subheadline="Unlimited daily submissions will unlock the instant Pro is live. Join the waitlist for launch priority and early-bird perks."
      />
    </div>
  );
}
