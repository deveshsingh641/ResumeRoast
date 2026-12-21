import { create } from "zustand";
import axios from "axios";

export type UploadStatus =
  "idle" | "uploading" | "analyzing" | "done" | "error";
export type ScoreBand = "weak" | "mid" | "strong";

export interface Issue {
  quoted_text: string;
  category: string;
  badge_label?: string;
  roast: string;
  fix: string;
  start_offset: number | null;
  end_offset: number | null;
  severity_rank: number | null;
}

export interface RoastResult {
  id: string;
  overall_score: number;
  band: ScoreBand;
  one_line_verdict: string;
  experience_header_line?: string | null;
  issues: Issue[];
  total_issues?: number;
  strengths: string[];
  is_truncated: boolean;
  was_document_truncated?: boolean;
  persona?: string;
  ats_compatibility?: {
    score?: number;
    label?: string;
    remarks?: string[];
  };
  created_at?: string;
}

export interface UsageInfo {
  used: number;
  remaining: number;
  limit: number;
  is_pro: boolean;
}

interface AppState {
  uploadStatus: UploadStatus;
  uploadError: string | null;
  result: RoastResult | null;
  usage: UsageInfo | null;
  userEmail: string | null;

  setUploadStatus: (status: UploadStatus) => void;
  setUploadError: (error: string | null) => void;
  setResult: (result: RoastResult | null) => void;
  setUsage: (usage: UsageInfo) => void;
  setUserEmail: (email: string | null) => void;
  logout: () => void;
  reset: () => void;
}

export const useAppStore = create<AppState>((set) => ({
  uploadStatus: "idle",
  uploadError: null,
  result: null,
  usage: null,
  userEmail: (() => {
    if (typeof window === "undefined") return null;
    try {
      return localStorage.getItem("resumeroast_user_email");
    } catch {
      return null;
    }
  })(),

  setUploadStatus: (status) => set({ uploadStatus: status }),
  setUploadError: (error) => set({ uploadError: error }),
  setResult: (result) => set({ result }),
  setUsage: (usage) => set({ usage }),
  setUserEmail: (email) => {
    if (typeof window !== "undefined") {
      try {
        if (email) {
          localStorage.setItem("resumeroast_user_email", email);
        } else {
          localStorage.removeItem("resumeroast_user_email");
        }
      } catch {}
    }
    set({ userEmail: email });
  },
  logout: () => {
    if (typeof window !== "undefined") {
      const headers: Record<string, string> = {};
      try {
        const tok =
          localStorage.getItem("resumeroast_pro_token") ||
          sessionStorage.getItem("resumeroast_pro_token");
        const em = localStorage.getItem("resumeroast_user_email");
        if (tok) headers["X-Pro-Token"] = tok;
        if (em) headers["X-User-Email"] = em;
      } catch {}
      axios.post("/api/auth/logout", {}, { headers }).catch(() => {});
      try {
        localStorage.removeItem("resumeroast_pro_token");
        sessionStorage.removeItem("resumeroast_pro_token");
        localStorage.removeItem("resumeroast_user_email");
      } catch {}
    }
    set({
      userEmail: null,
      usage: { used: 0, remaining: 1, limit: 1, is_pro: false },
    });
  },
  reset: () =>
    set({
      uploadStatus: "idle",
      uploadError: null,
      result: null,
    }),
}));
