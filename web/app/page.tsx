import Link from "next/link";

const features = [
  { title: "Encrypted at rest", body: "AES-256-GCM wraps every stored blob. Keys live in environment config, never in source." },
  { title: "Chunked transfers", body: "Large files split into checksummed chunks so a drop at 63% resumes instead of restarting." },
  { title: "Honest sync", body: "If local and remote hashes diverge, SFOS marks CONFLICT. Nothing is silently overwritten." },
  { title: "Version history", body: "Each overwrite keeps a restore point. Dedup shares identical ciphertext via content hash." },
  { title: "RBAC + audit", body: "Users own their tree. Admins see sessions, lockouts, and a security event log." },
  { title: "Works on Vercel", body: "This web vault is a Next.js app with API routes — deploy as a single project." },
];

export default function Landing() {
  return (
    <main className="grid-bg min-h-screen">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-6 py-6">
        <div className="flex items-center gap-3">
          <div className="h-9 w-9 rounded-xl bg-blue-500 shadow-glow" />
          <div>
            <p className="text-sm font-semibold tracking-wide">SFOS</p>
            <p className="text-[11px] text-slate-400">Secure File Orchestration</p>
          </div>
        </div>
        <div className="flex gap-3">
          <Link href="/login" className="rounded-xl px-4 py-2 text-sm text-slate-300 hover:text-white">
            Sign in
          </Link>
          <Link href="/register" className="rounded-xl bg-blue-500 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-400">
            Create vault
          </Link>
        </div>
      </header>

      <section className="mx-auto max-w-6xl px-6 pb-8 pt-16">
        <p className="mb-4 inline-flex rounded-full border border-white/10 bg-white/5 px-3 py-1 text-xs text-blue-200">
          TLS · Argon2-class hashing · SHA-256 integrity
        </p>
        <h1 className="max-w-3xl text-5xl font-semibold leading-tight tracking-tight text-white md:text-6xl">
          A private cloud vault that treats files like a distributed system.
        </h1>
        <p className="mt-6 max-w-2xl text-lg leading-relaxed text-slate-400">
          Upload, version, search, and synchronize with conflict detection — the same ideas used in Dropbox-class products,
          explained clearly enough for a 3rd-year internship interview.
        </p>
        <div className="mt-8 flex flex-wrap gap-4">
          <Link href="/login" className="rounded-2xl bg-blue-500 px-6 py-3 font-semibold text-white shadow-glow hover:bg-blue-400">
            Open the vault
          </Link>
          <a href="#how" className="rounded-2xl border border-white/10 px-6 py-3 text-slate-200 hover:bg-white/5">
            How it works
          </a>
        </div>
        <p className="mt-4 text-xs text-slate-500">
          Demo accounts (development): <span className="font-mono text-slate-300">demo / UserDemo!2345</span> and{" "}
          <span className="font-mono text-slate-300">admin / AdminDemo!234</span>
        </p>
      </section>

      <section id="how" className="mx-auto grid max-w-6xl gap-4 px-6 py-12 md:grid-cols-3">
        {features.map((f) => (
          <article key={f.title} className="glass rounded-3xl p-6">
            <h2 className="text-base font-semibold text-white">{f.title}</h2>
            <p className="mt-2 text-sm leading-relaxed text-slate-400">{f.body}</p>
          </article>
        ))}
      </section>
    </main>
  );
}
