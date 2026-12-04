"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useMemo, useState } from "react";
import { api, ApiError, setSession } from "@/lib/client";

export default function RegisterPage() {
  const router = useRouter();
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [terms, setTerms] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const strength = useMemo(() => {
    let s = 0;
    if (password.length >= 10) s += 1;
    if (/[A-Z]/.test(password) && /[a-z]/.test(password)) s += 1;
    if (/\d/.test(password)) s += 1;
    if (/[^A-Za-z0-9]/.test(password)) s += 1;
    return ["very weak", "weak", "fair", "good", "strong"][s];
  }, [password]);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError("");
    if (!terms) return setError("Please confirm the terms.");
    if (password !== confirm) return setError("Passwords do not match.");
    setLoading(true);
    try {
      await api.register(username, email, password);
      const data = await api.login(username, password, true);
      setSession(data.token, data);
      router.push("/vault");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Registration failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="grid-bg flex min-h-screen items-center justify-center px-4">
      <form onSubmit={onSubmit} className="glass w-full max-w-md rounded-[28px] p-8">
        <h1 className="text-2xl font-semibold">Create account</h1>
        <p className="mt-1 text-sm text-slate-400">Your files stay encrypted at rest.</p>
        {[
          ["Username", username, setUsername, "text"],
          ["Email", email, setEmail, "email"],
          ["Password", password, setPassword, "password"],
          ["Confirm", confirm, setConfirm, "password"],
        ].map(([label, value, setter, type]) => (
          <div key={String(label)} className="mt-4">
            <label className="text-xs text-slate-400">{label}</label>
            <input
              type={String(type)}
              className="mt-1 w-full rounded-xl border border-white/10 bg-black/30 px-3 py-2.5 outline-none ring-blue-500 focus:ring-2"
              value={String(value)}
              onChange={(e) => (setter as (v: string) => void)(e.target.value)}
            />
          </div>
        ))}
        <p className="mt-3 text-xs text-slate-500">Password strength: {strength}</p>
        <label className="mt-3 flex gap-2 text-sm text-slate-400">
          <input type="checkbox" checked={terms} onChange={(e) => setTerms(e.target.checked)} />
          I understand this is a private vault and files are encrypted at rest.
        </label>
        {error ? <p className="mt-3 text-sm text-rose-400">{error}</p> : null}
        <button disabled={loading} className="mt-6 w-full rounded-xl bg-blue-500 py-2.5 font-semibold text-white">
          {loading ? "Creating…" : "Register and sign in"}
        </button>
        <Link href="/login" className="mt-4 block text-center text-sm text-slate-400 hover:text-white">
          Back to sign in
        </Link>
      </form>
    </main>
  );
}
