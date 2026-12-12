"use client";

import { AlertCircle, CheckCircle2, RefreshCw, X } from "lucide-react";
import type { ReactNode } from "react";

export type OrbitStage =
  | "finding_scenes"
  | "preparing_area"
  | "retrieving_data"
  | "analyzing"
  | "preparing_results";

const STAGE_COPY: Record<OrbitStage, { title: string; subtitle: string; step: number }> = {
  finding_scenes: {
    title: "Finding satellite images",
    subtitle: "Searching public orbital archives for clear views of your area…",
    step: 1,
  },
  preparing_area: {
    title: "Preparing your selected area",
    subtitle: "Validating coordinates and aligning the 10-meter analysis grid…",
    step: 2,
  },
  retrieving_data: {
    title: "Retrieving satellite data",
    subtitle: "Downloading only the spectral bands covering your area…",
    step: 3,
  },
  analyzing: {
    title: "Analyzing the observation",
    subtitle: "Running verified remote-sensing calculations on real imagery…",
    step: 4,
  },
  preparing_results: {
    title: "Preparing your map and results",
    subtitle: "Generating georeferenced map overlays and clear explanations…",
    step: 5,
  },
};

export function OrbitBadge({
  tone = "neutral",
  children,
}: {
  tone?: "neutral" | "cyan" | "success" | "warning" | "error";
  children: ReactNode;
}) {
  const styles = {
    neutral: "border-[#263543] bg-[#0B1420] text-[#A1B3C5]",
    cyan: "border-[#8BD8F7]/40 bg-[#8BD8F7]/12 text-[#8BD8F7]",
    success: "border-[#69D6A4]/40 bg-[#69D6A4]/12 text-[#69D6A4]",
    warning: "border-[#E6B86A]/40 bg-[#E6B86A]/12 text-[#E6B86A]",
    error: "border-[#E87979]/40 bg-[#E87979]/12 text-[#E87979]",
  }[tone];

  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full border font-mono text-[10.5px] leading-tight ${styles}`}
    >
      {children}
    </span>
  );
}

/**
 * Branded, honest loading & processing status indicator driven by real
 * application stages. Uses indeterminate motion when exact completion
 * percentage is unknown — never invents fake percentages.
 */
export function OrbitProcessingBanner({
  stage,
  detail,
  onCancel,
}: {
  stage: OrbitStage;
  detail?: string | null;
  onCancel?: () => void;
}) {
  const info = STAGE_COPY[stage];

  return (
    <div
      className="rounded-xl border border-[#8BD8F7]/30 bg-[#0B1420] p-4 space-y-3"
      role="status"
      aria-live="polite"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="space-y-1 min-w-0">
          <div className="flex items-center gap-2">
            <span className="w-2 h-2 rounded-full bg-[#8BD8F7] animate-pulse shrink-0" />
            <span className="font-display text-sm font-medium text-[#EAF2F8]">
              {info.title}
            </span>
          </div>
          <p className="text-xs text-[#A1B3C5] leading-relaxed">
            {detail || info.subtitle}
          </p>
        </div>
        {onCancel && (
          <button
            type="button"
            onClick={onCancel}
            className="p-1 rounded-md text-[#A1B3C5] hover:text-[#EAF2F8] hover:bg-[#142331] transition-colors cursor-pointer shrink-0"
            aria-label="Cancel current operation"
            title="Cancel"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        )}
      </div>

      {/* Honest 5-stage progress dots + indeterminate orbital sweep bar */}
      <div className="space-y-2">
        <div className="h-1 w-full rounded-full bg-[#142331] overflow-hidden relative">
          <div className="absolute inset-y-0 w-2/5 rounded-full bg-gradient-to-r from-transparent via-[#8BD8F7] to-transparent animate-indeterminate-bar" />
        </div>
        <div className="flex items-center justify-between font-mono text-[10px] text-[#6F8398]">
          <span>Step {info.step} of 5</span>
          <span>Live satellite processing</span>
        </div>
      </div>
    </div>
  );
}

export function OrbitErrorCard({
  title = "We couldn't complete this analysis",
  message,
  suggestion,
  onRetry,
  onSecondaryAction,
  secondaryLabel,
}: {
  title?: string;
  message: string;
  suggestion?: string;
  onRetry?: () => void;
  onSecondaryAction?: () => void;
  secondaryLabel?: string;
}) {
  return (
    <div
      className="rounded-xl border border-[#E87979]/35 bg-[#0B1420] p-4 space-y-3"
      role="alert"
    >
      <div className="flex items-start gap-2.5">
        <AlertCircle className="w-4 h-4 text-[#E87979] shrink-0 mt-0.5" />
        <div className="space-y-1 min-w-0">
          <h4 className="font-display text-sm font-medium text-[#EAF2F8]">
            {title}
          </h4>
          <p className="text-xs text-[#A1B3C5] leading-relaxed">{message}</p>
          {suggestion && (
            <p className="text-xs text-[#E6B86A] leading-relaxed pt-0.5">
              {suggestion}
            </p>
          )}
        </div>
      </div>
      {(onRetry || onSecondaryAction) && (
        <div className="flex flex-wrap items-center gap-2 pt-1">
          {onRetry && (
            <button
              type="button"
              onClick={onRetry}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#142331] hover:bg-[#1c3042] border border-[#263543] text-xs font-medium text-[#EAF2F8] transition-colors cursor-pointer"
            >
              <RefreshCw className="w-3 h-3 text-[#8BD8F7]" />
              <span>Try again</span>
            </button>
          )}
          {onSecondaryAction && secondaryLabel && (
            <button
              type="button"
              onClick={onSecondaryAction}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[#263543] hover:border-[#8BD8F7]/50 text-xs text-[#A1B3C5] hover:text-[#EAF2F8] transition-colors cursor-pointer"
            >
              <span>{secondaryLabel}</span>
            </button>
          )}
        </div>
      )}
    </div>
  );
}

export function OrbitSuccessNotice({ message }: { message: string }) {
  return (
    <div className="flex items-center gap-2 px-3 py-2 rounded-lg border border-[#69D6A4]/30 bg-[#69D6A4]/10 text-xs text-[#EAF2F8]">
      <CheckCircle2 className="w-3.5 h-3.5 text-[#69D6A4] shrink-0" />
      <span>{message}</span>
    </div>
  );
}
