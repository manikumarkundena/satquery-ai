"use client";

import {
  ArrowRight,
  Compass,
  Sparkles,
  X,
} from "lucide-react";
import { useState } from "react";

interface GuidedTourProps {
  open: boolean;
  onClose: () => void;
  onExploreExample: () => void;
}

const TOUR_STEPS = [
  {
    step: "01",
    title: "Search any place on Earth",
    body: "Type a city, river, park, or coastline — or pick one of our quick destinations like Bengaluru, Munich, or Lake Constance.",
  },
  {
    step: "02",
    title: "Choose an exploration area",
    body: "Click “Use Default Area Here” for an instant ready-to-analyze zone, or draw your own custom polygon directly on the map.",
  },
  {
    step: "03",
    title: "Pick a discovery or ask a question",
    body: "Explore vegetation, find water bodies, identify land types, compare radar imagery, or ask a plain question in the bar below the map.",
  },
  {
    step: "04",
    title: "Real satellites, live processing",
    body: "SatQuery AI automatically finds the clearest compatible Sentinel-2 optical or Sentinel-1 radar image and computes verified metrics.",
  },
  {
    step: "05",
    title: "Plain answers + full science",
    body: "Every result explains what was found and how reliable it is — and you can switch to Advanced Mode anytime without losing your map.",
  },
];

export function GuidedTour({
  open,
  onClose,
  onExploreExample,
}: GuidedTourProps) {
  const [idx, setIdx] = useState(0);

  if (!open) return null;
  const current = TOUR_STEPS[idx];
  const isLast = idx === TOUR_STEPS.length - 1;

  return (
    <div
      className="fixed bottom-16 right-4 sm:bottom-14 sm:right-6 z-40 w-[calc(100vw-2rem)] max-w-[356px] rounded-2xl border border-[#8BD8F7]/35 bg-[#0B1420]/96 backdrop-blur-md shadow-[0_24px_64px_rgba(0,0,0,0.7)] p-5 space-y-4"
      role="dialog"
      aria-label="Quick start guide"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-2 font-mono text-[10.5px] uppercase tracking-[0.18em] text-[#8BD8F7]">
          <Compass className="w-3.5 h-3.5" />
          <span>
            Quick Guide · {current.step} / 0{TOUR_STEPS.length}
          </span>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="p-1 rounded-md text-[#A1B3C5] hover:text-[#EAF2F8] hover:bg-[#142331] transition-colors cursor-pointer"
          aria-label="Skip guide"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      </div>

      <div className="space-y-1.5">
        <h3 className="font-display text-base font-medium text-[#EAF2F8]">
          {current.title}
        </h3>
        <p className="text-xs leading-relaxed text-[#A1B3C5]">{current.body}</p>
      </div>

      {/* Step indicator dots */}
      <div className="flex items-center gap-1.5">
        {TOUR_STEPS.map((s, i) => (
          <button
            key={s.step}
            type="button"
            onClick={() => setIdx(i)}
            aria-label={`Go to step ${i + 1}`}
            className={`h-1.5 rounded-full transition-all cursor-pointer ${
              i === idx ? "w-6 bg-[#8BD8F7]" : "w-1.5 bg-[#263543] hover:bg-[#6F8398]"
            }`}
          />
        ))}
      </div>

      <div className="flex items-center justify-between gap-2 pt-1 border-t border-[#263543]">
        <button
          type="button"
          onClick={() => {
            onClose();
            onExploreExample();
          }}
          className="inline-flex items-center gap-1.5 text-xs font-medium text-[#69D6A4] hover:text-[#EAF2F8] transition-colors cursor-pointer"
        >
          <Sparkles className="w-3.5 h-3.5" />
          <span>Explore an Example</span>
        </button>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onClose}
            className="px-2.5 py-1.5 rounded-lg text-xs text-[#A1B3C5] hover:text-[#EAF2F8] cursor-pointer"
          >
            Skip
          </button>
          <button
            type="button"
            onClick={() => (isLast ? onClose() : setIdx((v) => v + 1))}
            className="inline-flex items-center gap-1 px-3.5 py-1.5 rounded-lg bg-[#EAF2F8] hover:bg-white text-[#04070D] text-xs font-semibold transition-colors cursor-pointer"
          >
            <span>{isLast ? "Start Exploring" : "Next"}</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
}
