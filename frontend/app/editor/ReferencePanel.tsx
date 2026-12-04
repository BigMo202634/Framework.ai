"use client";

// "Style" tab: paste a YouTube or Instagram link to a video whose editing you like. The backend
// downloads a small copy, measures how often it cuts and how long its pauses are, and suggests
// auto-edit settings. "Match this style" redoes the auto edit with them (undo brings it back).

import { useEffect, useRef, useState } from "react";
import { getJob, getReference, importReference, listReferences, type Job, type Reference, type ReferenceStyle } from "@/lib/api";

const ASPECT_LABEL: Record<string, string> = { "9:16": "Vertical 9:16", "16:9": "Horizontal 16:9", "1:1": "Square 1:1", source: "Original size" };

export default function ReferencePanel({ disabled, onMatch }: {
  disabled: boolean;
  onMatch: (style: ReferenceStyle) => void;
}) {
  const [url, setUrl] = useState("");
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refs, setRefs] = useState<Reference[]>([]);
  const [chosen, setChosen] = useState<string | null>(null);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);

  useEffect(() => {
    listReferences().then((r) => { setRefs(r); if (r[0]) setChosen(r[0].media_id); }).catch(() => setRefs([]));
    return () => { if (timer.current) clearInterval(timer.current); };
  }, []);

  async function study() {
    const link = url.trim();
    if (!link) return;
    setError(null);
    try {
      const j = await importReference(link);
      setJob(j);
      timer.current = setInterval(async () => {
        try {
          const next = await getJob(j.job_id);
          setJob(next);
          if (next.status === "done") {
            if (timer.current) clearInterval(timer.current);
            const ref = await getReference(next.media_id);
            setRefs((r) => [ref, ...r.filter((x) => x.media_id !== ref.media_id)]);
            setChosen(ref.media_id);
            setUrl("");
            setJob(null);
          } else if (next.status === "failed") {
            if (timer.current) clearInterval(timer.current);
            setError(next.error ?? "Couldn't study that video");
            setJob(null);
          }
        } catch (e) {
          if (timer.current) clearInterval(timer.current);
          setError(e instanceof Error ? e.message : String(e));
          setJob(null);
        }
      }, 1000);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  const working = !!job;
  const ref = refs.find((r) => r.media_id === chosen) ?? null;
  const st = ref?.style;

  return (
    <div className="space-y-4 text-xs">
      <div>
        <p className="mb-2 text-neutral-400">Paste a YouTube or Instagram link to a video whose editing you like. I&apos;ll study how it&apos;s cut.</p>
        <form className="flex gap-1.5" onSubmit={(e) => { e.preventDefault(); void study(); }}>
          <input value={url} onChange={(e) => setUrl(e.target.value)} disabled={working}
            placeholder="https://youtube.com/…"
            className="min-w-0 flex-1 rounded border border-white/10 bg-[#1b1e26] px-2 py-1.5 outline-none focus:border-violet-400" />
          <button type="submit" disabled={working || !url.trim()}
            className="rounded bg-violet-600 px-2.5 font-medium text-white hover:bg-violet-500 disabled:opacity-40">Study</button>
        </form>
        {working && (
          <div className="mt-2">
            <div className="h-1 overflow-hidden rounded bg-white/10">
              <div className="h-full bg-violet-400 transition-all" style={{ width: `${Math.round((job?.progress ?? 0) * 100)}%` }} />
            </div>
            <p className="mt-1 text-neutral-400">{job?.message || "Starting…"}</p>
          </div>
        )}
        {error && <p className="mt-2 text-red-300">{error}</p>}
      </div>

      {refs.length > 1 && (
        <select value={chosen ?? ""} onChange={(e) => setChosen(e.target.value)}
          className="w-full rounded border border-white/10 bg-[#1b1e26] px-2 py-1">
          {refs.map((r) => <option key={r.media_id} value={r.media_id}>{r.title}</option>)}
        </select>
      )}

      {ref && st && (
        <div className="space-y-3 rounded border border-white/10 bg-white/[0.02] p-2.5">
          <div>
            <a href={ref.url} target="_blank" rel="noreferrer noopener" className="font-medium text-white hover:underline">{ref.title}</a>
            <p className="text-neutral-500">{ref.site}{ref.uploader ? ` · ${ref.uploader}` : ""}</p>
          </div>
          <p className="text-neutral-300">{st.summary}</p>
          <dl className="grid grid-cols-2 gap-y-1 text-neutral-400">
            <dt>Pace</dt><dd className="text-right capitalize text-neutral-200">{st.pace}</dd>
            <dt>Cuts a minute</dt><dd className="text-right tabular-nums text-neutral-200">{st.cuts_per_minute}</dd>
            <dt>Typical shot</dt><dd className="text-right tabular-nums text-neutral-200">{st.median_shot_s}s</dd>
            {st.median_pause_s !== null && (<><dt>Typical pause</dt><dd className="text-right tabular-nums text-neutral-200">{st.median_pause_s}s</dd></>)}
            <dt>Shape</dt><dd className="text-right text-neutral-200">{ASPECT_LABEL[st.suggested.aspect] ?? st.suggested.aspect}</dd>
          </dl>
          <button disabled={disabled} onClick={() => onMatch(st)}
            className="w-full rounded bg-violet-600 px-3 py-1.5 font-medium text-white hover:bg-violet-500 disabled:opacity-50">
            Match this style
          </button>
          <p className="text-[11px] text-neutral-500">Redoes the auto edit with this pacing and shape. You can undo it.</p>
        </div>
      )}
      {!refs.length && !working && <p className="text-neutral-500">No reference videos yet.</p>}
      <p className="text-[11px] text-neutral-600">Use public videos for study only. Downloads are kept on this computer and never put in your export.</p>
    </div>
  );
}
