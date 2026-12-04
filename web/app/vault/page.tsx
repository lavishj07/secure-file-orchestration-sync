"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import {
  api,
  ApiError,
  clearSession,
  downloadFile,
  getSession,
  previewFile,
  uploadFile,
} from "@/lib/client";

type FileNode = {
  id: string;
  name: string;
  logical_path: string;
  is_dir: boolean;
  size: number;
  mime_type: string | null;
  content_hash: string | null;
  version: number;
  updated_at: string;
};

const NAV = [
  ["dashboard", "Dashboard"],
  ["files", "Files"],
  ["transfers", "Transfers"],
  ["sync", "Sync"],
  ["security", "Security"],
  ["admin", "Admin"],
] as const;

function fmtBytes(n: number) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

export default function VaultPage() {
  const router = useRouter();
  const [page, setPage] = useState<(typeof NAV)[number][0]>("dashboard");
  const [toast, setToast] = useState("");
  const [me, setMe] = useState<any>(null);
  const [session, setSess] = useState<any>(null);
  const [path, setPath] = useState("/");
  const [files, setFiles] = useState<FileNode[]>([]);
  const [stats, setStats] = useState<any>(null);
  const [transfers, setTransfers] = useState<any[]>([]);
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<FileNode | null>(null);
  const [preview, setPreview] = useState<{ text?: string; url?: string; name: string } | null>(null);
  const [versions, setVersions] = useState<any[] | null>(null);
  const [syncRows, setSyncRows] = useState<any[]>([]);
  const [sessions, setSessions] = useState<any[]>([]);
  const [admin, setAdmin] = useState<any>(null);
  const [uploadPct, setUploadPct] = useState<number | null>(null);
  const [grid, setGrid] = useState(true);
  const [curPw, setCurPw] = useState("");
  const [newPw, setNewPw] = useState("");

  const notify = (t: string) => {
    setToast(t);
    setTimeout(() => setToast(""), 2800);
  };

  const refreshFiles = useCallback(async () => {
    try {
      setFiles(await api.list(path));
    } catch (e) {
      notify(e instanceof ApiError ? e.message : "Could not list files");
    }
  }, [path]);

  const refreshDash = useCallback(async () => {
    try {
      const [s, t, u] = await Promise.all([api.stats(), api.transfers(), api.me()]);
      setStats(s);
      setTransfers(t);
      setMe(u);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) {
        clearSession();
        router.push("/login");
      }
    }
  }, [router]);

  useEffect(() => {
    const s = getSession();
    if (!s) {
      router.push("/login");
      return;
    }
    setSess(s);
    refreshDash();
  }, [router, refreshDash]);

  useEffect(() => {
    if (page === "files") refreshFiles();
    if (page === "dashboard") refreshDash();
    if (page === "transfers") api.transfers().then(setTransfers).catch(() => null);
    if (page === "security") {
      api.me().then(setMe).catch(() => null);
      api.sessions().then(setSessions).catch(() => null);
    }
    if (page === "admin") loadAdmin();
    if (page === "sync") runSync();
  }, [page, refreshFiles, refreshDash]);

  async function loadAdmin() {
    try {
      const [overview, users, audit, config] = await Promise.all([
        api.adminOverview(),
        api.adminUsers(),
        api.adminAudit(),
        api.adminConfig(),
      ]);
      setAdmin({ overview, users, audit, config });
    } catch (e) {
      notify(e instanceof ApiError ? e.message : "Admin only");
    }
  }

  async function runSync() {
    const local = files.filter((f) => !f.is_dir).map((f) => ({
      path: f.logical_path,
      hash: f.content_hash,
      size: f.size,
      version: f.version,
      modified_at: f.updated_at,
    }));
    try {
      setSyncRows(await api.compare(local));
    } catch (e) {
      notify(e instanceof ApiError ? e.message : "Sync failed");
    }
  }

  async function onUpload(list: FileList | null) {
    if (!list?.length) return;
    for (const file of Array.from(list)) {
      const remote = path === "/" ? `/${file.name}` : `${path}/${file.name}`;
      try {
        setUploadPct(0);
        await uploadFile(file, remote, setUploadPct);
        notify(`Uploaded ${file.name}`);
      } catch (e) {
        notify(e instanceof ApiError ? e.message : "Upload failed");
      }
    }
    setUploadPct(null);
    refreshFiles();
    refreshDash();
  }

  async function doSearch() {
    if (!search.trim()) return refreshFiles();
    setFiles(await api.search(search.trim()));
    setPage("files");
  }

  const crumbs = useMemo(() => {
    if (path === "/") return ["/"];
    return ["/", ...path.split("/").filter(Boolean)];
  }, [path]);

  function goCrumb(i: number) {
    if (i === 0) setPath("/");
    else setPath("/" + crumbs.slice(1, i + 1).join("/"));
  }

  async function openItem(item: FileNode) {
    if (item.is_dir) {
      setPath(item.logical_path);
      setSelected(null);
      return;
    }
    setSelected(item);
    try {
      const { blob, type } = await previewFile(item.id);
      if (type.startsWith("image/")) {
        setPreview({ url: URL.createObjectURL(blob), name: item.name });
      } else {
        setPreview({ text: await blob.text(), name: item.name });
      }
    } catch {
      notify("Preview not available for this type");
    }
  }

  return (
    <div className="grid-bg flex min-h-screen">
      <aside className="glass m-3 hidden w-60 flex-col rounded-3xl p-5 md:flex">
        <div className="mb-8">
          <p className="text-lg font-semibold tracking-wide">SFOS</p>
          <p className="text-xs text-slate-400">Encrypted vault</p>
        </div>
        {NAV.map(([key, label]) => (
          <button
            key={key}
            onClick={() => setPage(key)}
            className={`mb-1 rounded-xl px-3 py-2 text-left text-sm ${page === key ? "bg-blue-500/20 text-white" : "text-slate-400 hover:bg-white/5"}`}
          >
            {label}
          </button>
        ))}
        <div className="mt-auto text-xs uppercase tracking-widest text-slate-500">{String(session?.role || me?.role || "user")}</div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="m-3 flex items-center gap-3 rounded-3xl glass px-4 py-3">
          <span className="h-2 w-2 rounded-full bg-emerald-400" />
          <span className="text-xs text-slate-400">CONNECTED · encrypted session</span>
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && doSearch()}
            placeholder="Search files…"
            className="ml-4 flex-1 rounded-xl border border-white/10 bg-black/20 px-3 py-2 text-sm outline-none"
          />
          <button
            onClick={() => {
              clearSession();
              router.push("/");
            }}
            className="rounded-xl border border-white/10 px-3 py-2 text-sm text-slate-300"
          >
            Sign out
          </button>
        </header>

        <main className="min-w-0 flex-1 px-4 pb-8">
          {page === "dashboard" && (
            <section>
              <h1 className="mb-4 text-2xl font-semibold">Dashboard</h1>
              <div className="grid gap-3 md:grid-cols-4">
                {[
                  ["Storage used", stats ? `${(stats.used / (1024 * 1024)).toFixed(1)} MB` : "—", stats ? `${Math.round((stats.used * 100) / (stats.quota || 1))}% of quota` : ""],
                  ["Files", stats?.file_count ?? "—", "in your vault"],
                  ["Sync status", "Idle", "compare in Sync"],
                  ["Server", "TLS / HTTPS", "Vercel edge + Node API"],
                ].map(([t, v, h]) => (
                  <div key={t} className="glass rounded-3xl p-5">
                    <p className="text-xs text-slate-400">{t}</p>
                    <p className="mt-2 text-2xl font-semibold">{v}</p>
                    <p className="mt-1 text-xs text-slate-500">{h}</p>
                  </div>
                ))}
              </div>
              <div className="mt-4 grid gap-4 md:grid-cols-3">
                <div className="glass rounded-3xl p-5 md:col-span-2">
                  <p className="mb-4 text-sm font-medium">File type distribution</p>
                  <div className="flex h-40 items-end gap-3">
                    {Object.entries(stats?.types || { files: stats?.file_count || 0 }).map(([k, v], i) => (
                      <div key={k} className="flex flex-1 flex-col items-center gap-2">
                        <div
                          className="w-full rounded-xl bg-blue-500/80"
                          style={{ height: `${8 + ((Number(v) || 0) / Math.max(1, stats?.file_count || 1)) * 120}px`, background: ["#3b82f6", "#22c55e", "#a855f7", "#f59e0b"][i % 4] }}
                        />
                        <span className="text-[10px] text-slate-400">{k}</span>
                      </div>
                    ))}
                  </div>
                </div>
                <div className="glass rounded-3xl p-5">
                  <p className="mb-3 text-sm font-medium">Recent transfers</p>
                  <ul className="space-y-2 text-sm text-slate-400">
                    {(transfers || []).slice(0, 8).map((t) => (
                      <li key={t.id} className="flex justify-between">
                        <span className="truncate pr-2">{t.filename}</span>
                        <span>{t.status}</span>
                      </li>
                    ))}
                    {!transfers.length ? <li>No transfers yet</li> : null}
                  </ul>
                </div>
              </div>
            </section>
          )}

          {page === "files" && (
            <section
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault();
                onUpload(e.dataTransfer.files);
              }}
            >
              <div className="mb-4 flex flex-wrap items-center gap-2">
                <div className="flex flex-1 flex-wrap gap-1 text-sm">
                  {crumbs.map((c, i) => (
                    <button key={`${c}-${i}`} onClick={() => goCrumb(i)} className="rounded-lg px-2 py-1 text-slate-300 hover:bg-white/10">
                      {c === "/" ? "Home" : c} {i < crumbs.length - 1 ? "/" : ""}
                    </button>
                  ))}
                </div>
                <button onClick={() => setGrid(!grid)} className="rounded-xl border border-white/10 px-3 py-2 text-sm">
                  {grid ? "List" : "Grid"}
                </button>
                <button
                  onClick={async () => {
                    const name = prompt("Folder name");
                    if (!name) return;
                    try {
                      await api.mkdir(path === "/" ? `/${name}` : `${path}/${name}`);
                      refreshFiles();
                    } catch (e) {
                      notify(e instanceof ApiError ? e.message : "Failed");
                    }
                  }}
                  className="rounded-xl border border-white/10 px-3 py-2 text-sm"
                >
                  New folder
                </button>
                <label className="cursor-pointer rounded-xl bg-blue-500 px-3 py-2 text-sm font-semibold">
                  Upload
                  <input type="file" multiple className="hidden" onChange={(e) => onUpload(e.target.files)} />
                </label>
              </div>
              {uploadPct != null ? (
                <div className="mb-3 h-2 overflow-hidden rounded-full bg-white/10">
                  <div className="h-full bg-emerald-400" style={{ width: `${uploadPct}%` }} />
                </div>
              ) : null}
              {grid ? (
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  {path !== "/" ? (
                    <button
                      onClick={() => setPath(path.split("/").slice(0, -1).join("/") || "/")}
                      className="glass rounded-3xl p-4 text-left text-slate-400"
                    >
                      ← Parent
                    </button>
                  ) : null}
                  {files.map((f) => (
                    <button
                      key={f.id}
                      onDoubleClick={() => openItem(f)}
                      onClick={() => setSelected(f)}
                      onContextMenu={(e) => {
                        e.preventDefault();
                        setSelected(f);
                      }}
                      className={`glass rounded-3xl p-4 text-left ${selected?.id === f.id ? "ring-2 ring-blue-400" : ""}`}
                    >
                      <div className="mb-3 text-2xl">{f.is_dir ? "📁" : "📄"}</div>
                      <p className="truncate font-medium">{f.name}</p>
                      <p className="mt-1 text-xs text-slate-500">{f.is_dir ? "Folder" : fmtBytes(f.size)}</p>
                    </button>
                  ))}
                </div>
              ) : (
                <div className="glass overflow-hidden rounded-3xl">
                  <table className="w-full text-sm">
                    <thead className="text-left text-xs text-slate-500">
                      <tr>
                        <th className="px-4 py-3">Name</th>
                        <th>Type</th>
                        <th>Size</th>
                        <th>Modified</th>
                        <th>Hash</th>
                      </tr>
                    </thead>
                    <tbody>
                      {files.map((f) => (
                        <tr
                          key={f.id}
                          className={`cursor-pointer border-t border-white/5 hover:bg-white/5 ${selected?.id === f.id ? "bg-blue-500/10" : ""}`}
                          onClick={() => setSelected(f)}
                          onDoubleClick={() => openItem(f)}
                        >
                          <td className="px-4 py-3">{f.name}</td>
                          <td>{f.is_dir ? "Folder" : f.mime_type || "File"}</td>
                          <td>{fmtBytes(f.size)}</td>
                          <td>{String(f.updated_at).slice(0, 19)}</td>
                          <td className="font-mono text-xs">{(f.content_hash || "").slice(0, 12)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {!files.length ? <p className="mt-8 text-center text-slate-500">Drop files here or click Upload.</p> : null}
              {selected && !selected.is_dir ? (
                <div className="mt-4 flex flex-wrap gap-2">
                  <button className="rounded-xl bg-blue-500 px-3 py-2 text-sm" onClick={() => downloadFile(selected.id, selected.name)}>
                    Download
                  </button>
                  <button className="rounded-xl border border-white/10 px-3 py-2 text-sm" onClick={() => openItem(selected)}>
                    Preview
                  </button>
                  <button
                    className="rounded-xl border border-white/10 px-3 py-2 text-sm"
                    onClick={async () => {
                      const name = prompt("New name", selected.name);
                      if (!name) return;
                      await api.rename(selected.id, name);
                      refreshFiles();
                    }}
                  >
                    Rename
                  </button>
                  <button
                    className="rounded-xl border border-white/10 px-3 py-2 text-sm"
                    onClick={async () => {
                      const dest = prompt("Move to directory", "/");
                      if (!dest) return;
                      await api.move(selected.id, dest);
                      refreshFiles();
                    }}
                  >
                    Move
                  </button>
                  <button
                    className="rounded-xl border border-white/10 px-3 py-2 text-sm"
                    onClick={async () => {
                      await api.copy(selected.id, path);
                      refreshFiles();
                    }}
                  >
                    Copy
                  </button>
                  <button
                    className="rounded-xl border border-white/10 px-3 py-2 text-sm"
                    onClick={async () => setVersions(await api.versions(selected.id))}
                  >
                    Versions
                  </button>
                  <button
                    className="rounded-xl bg-rose-600 px-3 py-2 text-sm"
                    onClick={async () => {
                      if (!confirm(`Delete ${selected.name}?`)) return;
                      await api.delete(selected.id);
                      setSelected(null);
                      refreshFiles();
                    }}
                  >
                    Delete
                  </button>
                </div>
              ) : null}
            </section>
          )}

          {page === "transfers" && (
            <section>
              <h1 className="mb-4 text-2xl font-semibold">Transfer manager</h1>
              <div className="space-y-3">
                {transfers.map((t) => (
                  <div key={t.id} className="glass rounded-3xl p-4">
                    <div className="flex justify-between text-sm">
                      <span>{t.filename}</span>
                      <span className="text-slate-400">{t.status}</span>
                    </div>
                    <div className="mt-2 h-2 overflow-hidden rounded-full bg-white/10">
                      <div
                        className="h-full bg-emerald-400"
                        style={{ width: `${t.bytes_total ? Math.round((t.bytes_done * 100) / t.bytes_total) : 0}%` }}
                      />
                    </div>
                    <p className="mt-2 text-xs text-slate-500">
                      {t.bytes_done} / {t.bytes_total} bytes
                    </p>
                  </div>
                ))}
                {!transfers.length ? <p className="text-slate-500">No transfers yet.</p> : null}
              </div>
            </section>
          )}

          {page === "sync" && (
            <section>
              <div className="mb-4 flex items-center justify-between">
                <h1 className="text-2xl font-semibold">Sync center</h1>
                <button onClick={runSync} className="rounded-xl bg-blue-500 px-3 py-2 text-sm">
                  Compare with server
                </button>
              </div>
              <div className="glass overflow-x-auto rounded-3xl">
                <table className="w-full text-sm">
                  <thead className="text-left text-xs text-slate-500">
                    <tr>
                      <th className="px-4 py-3">Path</th>
                      <th>Status</th>
                      <th>Local hash</th>
                      <th>Remote hash</th>
                    </tr>
                  </thead>
                  <tbody>
                    {syncRows.map((r) => (
                      <tr key={r.logical_path} className="border-t border-white/5">
                        <td className="px-4 py-3">{r.logical_path}</td>
                        <td>
                          <span className={`rounded-full px-2 py-0.5 text-xs ${r.status === "CONFLICT" ? "bg-amber-500/20 text-amber-200" : "bg-white/10"}`}>
                            {r.status}
                          </span>
                        </td>
                        <td className="font-mono text-xs">{(r.local_hash || "").slice(0, 10)}</td>
                        <td className="font-mono text-xs">{(r.remote_hash || "").slice(0, 10)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="mt-3 flex gap-2">
                {["keep_local", "keep_remote", "save_both", "rename"].map((res) => (
                  <button
                    key={res}
                    className="rounded-xl border border-white/10 px-3 py-2 text-sm"
                    onClick={async () => {
                      const row = syncRows.find((r) => r.status === "CONFLICT") || syncRows[0];
                      if (!row) return;
                      await api.resolve(row.logical_path, res);
                      notify(`Resolved ${row.logical_path}`);
                      runSync();
                    }}
                  >
                    {res.replace("_", " ")}
                  </button>
                ))}
              </div>
            </section>
          )}

          {page === "security" && (
            <section className="max-w-2xl">
              <h1 className="mb-4 text-2xl font-semibold">Profile & security</h1>
              <p className="mb-4 text-slate-400">
                {me?.username} · {me?.email} · last login {me?.last_login_at || "—"}
              </p>
              <div className="glass space-y-3 rounded-3xl p-5">
                <input
                  type="password"
                  placeholder="Current password"
                  className="w-full rounded-xl border border-white/10 bg-black/20 px-3 py-2"
                  value={curPw}
                  onChange={(e) => setCurPw(e.target.value)}
                />
                <input
                  type="password"
                  placeholder="New password"
                  className="w-full rounded-xl border border-white/10 bg-black/20 px-3 py-2"
                  value={newPw}
                  onChange={(e) => setNewPw(e.target.value)}
                />
                <button
                  className="rounded-xl bg-blue-500 px-4 py-2 text-sm"
                  onClick={async () => {
                    try {
                      await api.changePassword(curPw, newPw);
                      notify("Password changed. Sign in again.");
                    } catch (e) {
                      notify(e instanceof ApiError ? e.message : "Failed");
                    }
                  }}
                >
                  Change password
                </button>
                <button
                  className="ml-2 rounded-xl border border-white/10 px-4 py-2 text-sm"
                  onClick={async () => {
                    const data = await api.revokeOthers();
                    notify(`Revoked ${data.revoked} sessions`);
                    setSessions(await api.sessions());
                  }}
                >
                  Log out other sessions
                </button>
              </div>
              <div className="glass mt-4 overflow-hidden rounded-3xl">
                <table className="w-full text-sm">
                  <thead className="text-left text-xs text-slate-500">
                    <tr>
                      <th className="px-4 py-3">Created</th>
                      <th>Last seen</th>
                      <th>IP</th>
                      <th>Current</th>
                    </tr>
                  </thead>
                  <tbody>
                    {sessions.map((s) => (
                      <tr key={s.id} className="border-t border-white/5">
                        <td className="px-4 py-2">{String(s.created_at).slice(0, 19)}</td>
                        <td>{String(s.last_seen_at).slice(0, 19)}</td>
                        <td>{s.ip_address}</td>
                        <td>{s.current ? "yes" : ""}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          {page === "admin" && admin && (
            <section>
              <h1 className="mb-4 text-2xl font-semibold">Admin control plane</h1>
              <div className="grid gap-3 md:grid-cols-4">
                {[
                  ["Users", admin.overview.total_users],
                  ["Sessions", admin.overview.active_sessions],
                  ["Failed logins (24h)", admin.overview.failed_logins_24h],
                  ["Uploads", admin.overview.metrics?.uploads],
                ].map(([t, v]) => (
                  <div key={String(t)} className="glass rounded-3xl p-5">
                    <p className="text-xs text-slate-400">{t}</p>
                    <p className="mt-2 text-2xl font-semibold">{v}</p>
                  </div>
                ))}
              </div>
              <div className="glass mt-4 overflow-hidden rounded-3xl">
                <table className="w-full text-sm">
                  <thead className="text-left text-xs text-slate-500">
                    <tr>
                      <th className="px-4 py-3">User</th>
                      <th>Email</th>
                      <th>Role</th>
                      <th>Active</th>
                      <th></th>
                    </tr>
                  </thead>
                  <tbody>
                    {admin.users.map((u: any) => (
                      <tr key={u.id} className="border-t border-white/5">
                        <td className="px-4 py-2">{u.username}</td>
                        <td>{u.email}</td>
                        <td>{u.role}</td>
                        <td>{u.is_active ? "yes" : "no"}</td>
                        <td>
                          <button
                            className="text-xs text-rose-300"
                            onClick={async () => {
                              await api.setActive(u.id, !u.is_active);
                              loadAdmin();
                            }}
                          >
                            {u.is_active ? "Disable" : "Enable"}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <ul className="glass mt-4 max-h-56 space-y-1 overflow-auto rounded-3xl p-4 text-xs text-slate-400">
                {admin.audit.slice(0, 40).map((a: any) => (
                  <li key={a.id}>
                    {String(a.created_at).slice(0, 19)} {a.event} {a.result} {a.resource || ""}
                  </li>
                ))}
              </ul>
            </section>
          )}
        </main>
      </div>

      {toast ? (
        <div className="fixed bottom-6 right-6 rounded-2xl bg-slate-900 px-4 py-3 text-sm font-medium shadow-glow">{toast}</div>
      ) : null}

      {preview ? (
        <div className="fixed inset-0 z-20 flex items-center justify-center bg-black/70 p-6" onClick={() => setPreview(null)}>
          <div className="glass max-h-[80vh] w-full max-w-3xl overflow-auto rounded-3xl p-6" onClick={(e) => e.stopPropagation()}>
            <div className="mb-3 flex justify-between">
              <p className="font-medium">{preview.name}</p>
              <button onClick={() => setPreview(null)}>Close</button>
            </div>
            {preview.url ? <img src={preview.url} alt="" className="max-h-[60vh] rounded-xl" /> : <pre className="whitespace-pre-wrap text-sm text-slate-300">{preview.text?.slice(0, 100000)}</pre>}
          </div>
        </div>
      ) : null}

      {versions && selected ? (
        <div className="fixed inset-0 z-20 flex items-center justify-center bg-black/70 p-6" onClick={() => setVersions(null)}>
          <div className="glass w-full max-w-xl rounded-3xl p-6" onClick={(e) => e.stopPropagation()}>
            <p className="mb-3 font-medium">Version history</p>
            {versions.map((v) => (
              <div key={v.version} className="mb-2 flex items-center justify-between text-sm">
                <span>
                  v{v.version} · {fmtBytes(v.size)} · {String(v.created_at).slice(0, 19)}
                </span>
                <button
                  className="text-blue-300"
                  onClick={async () => {
                    await api.restore(selected.id, v.version);
                    setVersions(null);
                    refreshFiles();
                  }}
                >
                  Restore
                </button>
              </div>
            ))}
          </div>
        </div>
      ) : null}
    </div>
  );
}
