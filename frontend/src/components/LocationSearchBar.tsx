"use client";

import { Loader2, MapPin, Search, X } from "lucide-react";
import { FormEvent, useEffect, useRef, useState } from "react";
import { geocodeLocation } from "@/lib/api";
import type { GeocodeResult } from "@/types/geospatial";

interface LocationSearchBarProps {
  onSelectLocation: (result: GeocodeResult) => void;
}

export function LocationSearchBar({ onSelectLocation }: LocationSearchBarProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<GeocodeResult[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    const handleOutside = (e: MouseEvent) => {
      if (
        containerRef.current &&
        !containerRef.current.contains(e.target as Node)
      ) {
        setOpen(false);
      }
    };
    const handleEsc = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", handleOutside);
    document.addEventListener("keydown", handleEsc);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      document.removeEventListener("keydown", handleEsc);
    };
  }, []);

  async function handleSearch(e: FormEvent) {
    e.preventDefault();
    const trimmed = query.trim();
    if (trimmed.length < 2) return;

    setLoading(true);
    setError(null);
    setOpen(true);
    try {
      const items = await geocodeLocation(trimmed);
      setResults(items);
      if (items.length === 0) {
        setError("No matching places found.");
      }
    } catch (err) {
      setResults([]);
      setError(err instanceof Error ? err.message : "Location search failed.");
    } finally {
      setLoading(false);
    }
  }

  function handleSelect(item: GeocodeResult) {
    setQuery(item.display_name.split(",")[0] || item.display_name);
    setOpen(false);
    setResults([]);
    onSelectLocation(item);
  }

  function handleClear() {
    setQuery("");
    setResults([]);
    setError(null);
    setOpen(false);
  }

  return (
    <div ref={containerRef} className="relative w-72 sm:w-[348px]">
      <form
        onSubmit={handleSearch}
        className="flex items-center bg-[#0B1420]/94 backdrop-blur-xl border border-[#263543] rounded-xl shadow-lg focus-within:border-[#8BD8F7] transition-colors"
      >
        <Search className="w-4 h-4 text-slate-400 ml-3 shrink-0" />
        <input
          type="text"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search city, region, or coordinates…"
          aria-label="Search geographical location"
          className="w-full bg-transparent text-xs text-slate-100 placeholder:text-slate-400 px-2.5 py-2.5 focus:outline-none"
        />
        {loading && (
          <Loader2 className="w-3.5 h-3.5 text-amber-400 animate-spin mr-2.5 shrink-0" />
        )}
        {!loading && query && (
          <button
            type="button"
            onClick={handleClear}
            className="text-slate-400 hover:text-slate-200 mr-2 p-0.5 cursor-pointer"
            aria-label="Clear search"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        )}
      </form>

      {open && (results.length > 0 || error) && (
        <div className="absolute left-0 right-0 mt-1.5 bg-[#0B1420]/98 backdrop-blur-xl border border-[#263543] rounded-xl shadow-2xl overflow-hidden z-50">
          {error && (
            <div className="px-3 py-2.5 text-xs text-slate-400">{error}</div>
          )}
          {results.map((item, idx) => (
            <button
              key={`${item.lat}-${item.lon}-${idx}`}
              type="button"
              onClick={() => handleSelect(item)}
              className="w-full text-left px-3 py-2 hover:bg-slate-700/40 border-b border-slate-400/10 last:border-b-0 flex items-start gap-2 transition-colors cursor-pointer"
            >
              <MapPin className="w-3.5 h-3.5 text-[#8BD8F7] mt-0.5 shrink-0" />
              <div className="min-w-0">
                <p className="text-xs text-slate-100 truncate">
                  {item.display_name}
                </p>
                <p className="text-[10px] font-mono text-slate-400 mt-0.5">
                  {item.lat.toFixed(4)}, {item.lon.toFixed(4)}
                  {item.place_type ? ` · ${item.place_type}` : ""}
                </p>
              </div>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
