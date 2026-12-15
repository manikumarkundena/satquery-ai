"use client";

import { ArrowLeft, Lock, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useState } from "react";
import { SatQueryLogo } from "@/components/SatQueryLogo";
import { loginAccount, registerAccount } from "@/lib/authApi";

export default function AuthPage() {
  const router = useRouter();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      if (mode === "register") {
        await registerAccount({ email, display_name: displayName, password });
      } else {
        await loginAccount({ email, password });
      }
      router.push("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen bg-[#05080E] text-[#EAF2F8] flex flex-col">
      <header className="h-14 border-b border-[#263543] px-5 sm:px-8 flex items-center justify-between">
        <Link href="/" className="inline-flex items-center gap-2">
          <SatQueryLogo size={24} showWordmark />
        </Link>
        <Link
          href="/workspace"
          className="inline-flex items-center gap-1.5 text-xs text-[#A1B3C5] hover:text-[#EAF2F8]"
        >
          <ArrowLeft className="w-3.5 h-3.5" />
          <span>Continue anonymously in Explorer</span>
        </Link>
      </header>

      <main className="flex-1 flex items-center justify-center p-5">
        <div className="w-full max-w-md rounded-2xl border border-[#263543] bg-[#0B1420] p-6 sm:p-8 space-y-6 shadow-2xl">
          <div className="space-y-1.5">
            <div className="inline-flex items-center gap-1.5 font-mono text-[10.5px] uppercase tracking-[0.18em] text-[#8BD8F7]">
              <Lock className="w-3.5 h-3.5" />
              <span>Personal Workspace</span>
            </div>
            <h1 className="font-display text-2xl font-medium tracking-[-0.02em]">
              {mode === "login" ? "Sign in to SatQuery AI" : "Create your account"}
            </h1>
            <p className="text-xs text-[#A1B3C5] leading-relaxed">
              Save geographical regions, organize monitoring timelines, and manage
              your analytical reports. Exploration remains open without an account.
            </p>
          </div>

          <div className="grid grid-cols-2 gap-1 p-1 rounded-xl bg-[#05080E] border border-[#263543]">
            <button
              type="button"
              onClick={() => {
                setMode("login");
                setError(null);
              }}
              className={`py-2 rounded-lg text-xs font-medium cursor-pointer transition-colors ${
                mode === "login"
                  ? "bg-[#192B3B] text-[#EAF2F8]"
                  : "text-[#A1B3C5] hover:text-[#EAF2F8]"
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => {
                setMode("register");
                setError(null);
              }}
              className={`py-2 rounded-lg text-xs font-medium cursor-pointer transition-colors ${
                mode === "register"
                  ? "bg-[#192B3B] text-[#EAF2F8]"
                  : "text-[#A1B3C5] hover:text-[#EAF2F8]"
              }`}
            >
              Register
            </button>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            {mode === "register" && (
              <div>
                <label className="block text-xs text-[#A1B3C5] mb-1.5">
                  Display Name
                </label>
                <input
                  type="text"
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  placeholder="Alex Rivera"
                  className="w-full px-3.5 py-2.5 rounded-xl bg-[#05080E] border border-[#263543] focus:border-[#8BD8F7] text-sm text-[#EAF2F8] focus:outline-none"
                />
              </div>
            )}

            <div>
              <label className="block text-xs text-[#A1B3C5] mb-1.5">
                Email Address
              </label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
                className="w-full px-3.5 py-2.5 rounded-xl bg-[#05080E] border border-[#263543] focus:border-[#8BD8F7] text-sm text-[#EAF2F8] focus:outline-none"
              />
            </div>

            <div>
              <label className="block text-xs text-[#A1B3C5] mb-1.5">
                Password {mode === "register" && "(min. 8 characters)"}
              </label>
              <input
                type="password"
                required
                minLength={mode === "register" ? 8 : 1}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••"
                className="w-full px-3.5 py-2.5 rounded-xl bg-[#05080E] border border-[#263543] focus:border-[#8BD8F7] text-sm text-[#EAF2F8] focus:outline-none"
              />
            </div>

            {error && (
              <div className="px-3.5 py-2.5 rounded-xl border border-[#E87979]/40 bg-[#E87979]/10 text-xs text-[#E87979]">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={loading}
              className="w-full py-3 rounded-xl bg-[#EAF2F8] hover:bg-white text-[#05080E] text-sm font-semibold transition-colors cursor-pointer disabled:opacity-50"
            >
              {loading
                ? "Please wait…"
                : mode === "login"
                ? "Sign In"
                : "Create Account"}
            </button>
          </form>

          <div className="pt-3 border-t border-[#263543] flex items-center gap-2 font-mono text-[10.5px] text-[#6F8398]">
            <ShieldCheck className="w-3.5 h-3.5 text-[#69D6A4] shrink-0" />
            <span>
              Argon2id password hashing · HttpOnly session cookies · CSRF protected
            </span>
          </div>
        </div>
      </main>
    </div>
  );
}
