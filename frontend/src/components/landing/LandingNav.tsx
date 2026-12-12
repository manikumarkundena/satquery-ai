"use client";

import { ArrowUpRight, Menu, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { SatQueryLogo } from "@/components/SatQueryLogo";

interface LandingNavProps {
  onExploreEarth?: () => void;
}

const NAV_ITEMS = [
  { label: "How it works", href: "#how-it-works" },
  { label: "Layers", href: "#layers" },
  { label: "Ask Earth", href: "#capabilities" },
  { label: "Research", href: "#research" },
];

export function LandingNav({ onExploreEarth }: LandingNavProps) {
  const [scrolled, setScrolled] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 36);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  const handleLaunchClick = (e: React.MouseEvent<HTMLAnchorElement>) => {
    setMenuOpen(false);
    if (onExploreEarth) {
      e.preventDefault();
      onExploreEarth();
    }
  };

  return (
    <header
      className={`fixed top-0 inset-x-0 z-50 transition-all duration-300 ${
        scrolled || menuOpen
          ? "bg-[#04070D]/90 backdrop-blur-md border-b border-[#263543]"
          : "bg-transparent border-b border-transparent"
      }`}
    >
      <nav
        className="mx-auto max-w-[1440px] h-16 px-5 sm:px-8 lg:px-12 flex items-center justify-between"
        aria-label="Primary navigation"
      >
        <Link
          href="/"
          className="inline-flex items-center rounded"
          aria-label="SatQuery AI home"
        >
          <SatQueryLogo size={28} />
        </Link>

        <div className="hidden md:flex items-center gap-8">
          {NAV_ITEMS.map((item) => (
            <a
              key={item.href}
              href={item.href}
              className="text-[13.5px] font-medium text-[#A1B3C5] hover:text-[#EAF2F8] transition-colors"
            >
              {item.label}
            </a>
          ))}
        </div>

        <div className="flex items-center gap-3">
          <Link
            href="/workspace"
            onClick={handleLaunchClick}
            className="hidden sm:inline-flex items-center gap-1.5 px-4 py-2 rounded-full border border-[#8BD8F7]/45 bg-[#0B1420]/85 hover:bg-[#8BD8F7]/15 hover:border-[#8BD8F7] text-[12.5px] font-medium text-[#EAF2F8] transition-colors"
          >
            <span>Explore Earth</span>
            <ArrowUpRight className="w-3.5 h-3.5 text-[#8BD8F7]" />
          </Link>

          <button
            type="button"
            onClick={() => setMenuOpen((v) => !v)}
            className="md:hidden p-2 rounded-lg border border-[#263543] bg-[#0B1420]/80 text-[#EAF2F8] hover:border-[#8BD8F7]/60 transition-colors cursor-pointer"
            aria-label={menuOpen ? "Close navigation menu" : "Open navigation menu"}
            aria-expanded={menuOpen}
          >
            {menuOpen ? <X className="w-4 h-4" /> : <Menu className="w-4 h-4" />}
          </button>
        </div>
      </nav>

      {menuOpen && (
        <div className="md:hidden border-t border-[#263543] bg-[#04070D]/98 px-6 py-5 space-y-4">
          <div className="flex flex-col space-y-3">
            {NAV_ITEMS.map((item) => (
              <a
                key={item.href}
                href={item.href}
                onClick={() => setMenuOpen(false)}
                className="text-sm font-medium text-[#EAF2F8] hover:text-[#8BD8F7] py-1"
              >
                {item.label}
              </a>
            ))}
          </div>
          <div className="pt-3 border-t border-[#263543]">
            <Link
              href="/workspace"
              onClick={handleLaunchClick}
              className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-full bg-[#EAF2F8] text-[#04070D] text-sm font-semibold"
            >
              <span>Explore Earth</span>
              <ArrowUpRight className="w-4 h-4" />
            </Link>
          </div>
        </div>
      )}
    </header>
  );
}
