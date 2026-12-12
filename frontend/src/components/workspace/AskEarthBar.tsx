"use client";

import { ArrowUp, Loader2, Plus, Sparkles, X } from "lucide-react";
import { FormEvent, useState } from "react";

interface AskEarthBarProps {
  locationLabel?: string | null;
  hasAoi: boolean;
  hasResult?: boolean;
  loading: boolean;
  onSubmitQuestion: (question: string) => void;
}

const PRIMARY_QUESTIONS = [
  "How green is this place?",
  "Where are the lakes and rivers?",
  "How much of this area is urban?",
];

const EXTRA_QUESTIONS = [
  "What has changed over time?",
  "What can radar reveal here?",
  "What are the limitations of this analysis?",
];

export function AskEarthBar({
  locationLabel,
  hasAoi,
  hasResult = false,
  loading,
  onSubmitQuestion,
}: AskEarthBarProps) {
  const [input, setInput] = useState("");
  const [showMore, setShowMore] = useState(false);

  const visibleChips = hasResult
    ? [
        "How green is this place?",
        "What has changed over time?",
        "What are the limitations of this analysis?",
      ]
    : PRIMARY_QUESTIONS;

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    const q = input.trim();
    if (!q || loading) return;
    onSubmitQuestion(q);
    setInput("");
    setShowMore(false);
  };

  return (
    <div className="pointer-events-auto w-full max-w-[580px] mx-auto space-y-1.5">
      {/* Contextual Compact Question Suggestions (3 primary + expandable "+ More") */}
      <div className="flex flex-wrap items-center justify-center gap-1.5 px-1">
        {visibleChips.map((q) => (
          <button
            key={q}
            type="button"
            disabled={loading}
            onClick={() => onSubmitQuestion(q)}
            className="px-2.5 py-1 rounded-full border border-[#263543] bg-[#04070D]/92 hover:border-[#8BD8F7]/80 hover:bg-[#142331] text-[11px] text-[#EAF2F8] transition-colors cursor-pointer shadow-md disabled:opacity-50"
          >
            {q}
          </button>
        ))}

        {showMore &&
          EXTRA_QUESTIONS.filter((q) => !visibleChips.includes(q)).map((q) => (
            <button
              key={q}
              type="button"
              disabled={loading}
              onClick={() => {
                onSubmitQuestion(q);
                setShowMore(false);
              }}
              className="px-2.5 py-1 rounded-full border border-[#263543] bg-[#04070D]/92 hover:border-[#8BD8F7]/80 hover:bg-[#142331] text-[11px] text-[#A1B3C5] hover:text-[#EAF2F8] transition-colors cursor-pointer shadow-md disabled:opacity-50"
            >
              {q}
            </button>
          ))}

        <button
          type="button"
          onClick={() => setShowMore((v) => !v)}
          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full border border-[#263543]/80 bg-[#0B1420]/90 hover:border-[#8BD8F7]/60 text-[11px] text-[#8BD8F7] transition-colors cursor-pointer shadow-md"
          aria-expanded={showMore}
          aria-label={showMore ? "Show fewer questions" : "More questions"}
        >
          {showMore ? (
            <>
              <X className="w-3 h-3" />
              <span>Less</span>
            </>
          ) : (
            <>
              <Plus className="w-3 h-3" />
              <span>More</span>
            </>
          )}
        </button>
      </div>

      {/* Prominent Natural Language Input Pill */}
      <form
        onSubmit={handleSubmit}
        className="flex items-center gap-2 rounded-full border border-[#263543] focus-within:border-[#8BD8F7] bg-[#0B1420]/95 backdrop-blur-xl pl-3.5 pr-1.5 py-1.5 shadow-[0_14px_40px_rgba(0,0,0,0.68)] transition-colors"
      >
        <Sparkles className="w-4 h-4 text-[#8BD8F7] shrink-0" />

        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="What would you like to discover?"
          aria-label="What would you like to discover?"
          title={
            locationLabel
              ? `Ask about ${locationLabel}`
              : hasAoi
              ? "Ask about your selected area"
              : "Ask a question — we will guide you if an area is needed"
          }
          className="flex-1 min-w-0 bg-transparent text-xs sm:text-[13px] text-[#EAF2F8] placeholder-[#6F8398] focus:outline-none"
        />

        <button
          type="submit"
          disabled={!input.trim() || loading}
          aria-label="Ask question"
          className="w-8 h-8 rounded-full bg-[#EAF2F8] hover:bg-white disabled:bg-[#142331] disabled:text-[#6F8398] text-[#04070D] flex items-center justify-center transition-colors cursor-pointer shrink-0"
        >
          {loading ? (
            <Loader2 className="w-4 h-4 animate-spin text-[#8BD8F7]" />
          ) : (
            <ArrowUp className="w-4 h-4" />
          )}
        </button>
      </form>
    </div>
  );
}
