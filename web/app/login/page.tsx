"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";
import { api, ApiError, setSession } from "@/lib/client";

export default function LoginPage() {
  const router = useRouter();
  const [username, setUsername] = useState("demo");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [remember, setRemember] = useState(true);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [health, setHealth] = useState("checking…");

  useEffect(() => {
    api
      .health()
      .then(() => setHealth("encrypted API ready"))
      .catch(() => setHealth("API unreachable"));
  }, []);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const data = await api.login(username, password, remember);
      setSession(data.token, data);
      router.push("/vault");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Sign in failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="grid-bg flex min-h-screen items-center justify-center px-4">
      <form onSubmit={onSubmit} className="glass w-full max-w-md rounded-[28px] p-8">
        <p className="text-xs uppercase tracking-[0.2em] text-blue-300">SFOS</p>
        <h1 className="mt-2 text-2xl font-semibold">Sign in to your vault</h1>
        <p className="mt-1 text-sm text-slate-400">TLS-protected file orchestration</p>
        <label className="mt-6 block text-xs text-slate-400">Username</label>
        <input
          className="mt-1 w-full rounded-xl border border-white/10 bg-black/30 px-3 py-2.5 outline-none ring-blue-500 focus:ring-2"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
        />
        <label className="mt-4 block text-xs text-slate-400">Password</label>
        <input
          type={show ? "text" : "password"}
          className="mt-1 w-full rounded-xl border border-white/10 bg-black/30 px-3 py-2.5 outline-none ring-blue-500 focus:ring-2"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        <label className="mt-3 flex items-center gap-2 text-sm text-slate-400">
          <input type="checkbox" checked={show} onChange={(e) => setShow(e.target.checked)} />
          Show password
        </label>
        <label className="mt-2 flex items-center gap-2 text-sm text-slate-400">
          <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
          Remember session
        </label>
        <p className="mt-3 text-xs text-slate-500">Connection: {health}</p>
        {error ? <p className="mt-3 text-sm text-rose-400">{error}</p> : null}
        <button
          disabled={loading}
          className="mt-6 w-full rounded-xl bg-blue-500 py-2.5 font-semibold text-white hover:bg-blue-400 disabled:opacity-60"
        >
          {loading ? "Signing in…" : "Continue"}
        </button>
        <p className="mt-4 text-center text-sm text-slate-400">
          New here?{" "}
          <Link href="/register" className="text-blue-300 hover:underline">
            Create an account
          </Link>
        </p>
      </form>
    </main>
  );
}
