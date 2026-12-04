"use client";

// "Style" tab. Paste a YouTube or Instagram link to a video whose editing you like: the backend
// downloads a small copy and measures how often it cuts and how long its pauses are.
// Every reference you study joins your taste profile, which new edits follow automatically and
// which the AI director reads. Untick a reference to leave it out of your taste.

import { useEffect, useRef, useState } from "react";
import {
  getJob, getReference, getTaste, importReference, listReferences, setTaste,
  type Job, type Reference, type ReferenceStyle, type Taste,
} from "@/lib/api";

const ASPECT_LABEL: Record<string, string> = { "9:16": "Vertical 9:16", "16:9": "Horizontal 16:9", "1:1": "Square 1:1", source: "Original size" };

type Match = Pick<ReferenceStyle, "suggested" | "summary">;

export default function ReferencePanel({ disabled, onMatch }: { disabled: boolean; onMatch: (m: Match) => void }) {
  const [url, setUrl] = useState("");
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refs, setRefs] = useState<Reference[]>([]);
  const [taste, setTasteState] = useState<Taste | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);

  const refresh = () => {
    listReferences().then(setRefs).catch(() => setRefs([]));
    getTaste().then(setTasteState).catch(() => setTasteState(null));
  };
  useEffect(() => {
    refresh();
    return () => { if (timer.current) clearInterval(timer.current); };
  }, []);

  const fail = (e: unknown) => setError(e instanceof Error ? e.message : String(e));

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
          if (next.status === "done" || next.status === "failed") {
            if (timer.current) clearInterval(timer.current);
            setJob(null);
            if (next.status === "failed") { setError(next.error ?? "Couldn't study that video"); return; }
            const ref = await getReference(next.media_id);
            setUrl("");
            setOpen(ref.media_id);
            refresh();
          }
        } catch (e) {
          if (timer.current) clearInterval(timer.current);
          setJob(null);
          fail(e);
        }
      }, 1000);
    } catch (e) {
      fail(e);
    }
  }

  async function updateTaste(ids: string[], enabled: boolean) {
    try { setTasteState(await setTaste(ids, enabled)); } catch (e) { fail(e); }
  }
  const inTaste = (id: string) => taste?.reference_ids.includes(id) ?? false;
  const toggle = (id: string) => {
    if (!taste) return;
    const ids = inTaste(id) ? taste.reference_ids.filter((x) => x !== id) : [...taste.reference_ids, id];
    void updateTaste(ids, taste.enabled);
  };

  const working = !!job;
  const profile = taste?.profile;

  return (
    <div className="space-y-4 text-xs">
      {/* Taste profile */}
      <div className="rounded border border-violet-400/30 bg-violet-500/5 p-2.5">
        <p className="mb-1 text-sm font-medium text-white">Your taste</p>
        {profile ? (
          <>
            <p className="text-neutral-300">{profile.summary}</p>
            <label className="mt-2 flex items-center gap-2 text-neutral-300">
              <input type="checkbox" checked={taste!.enabled} onChange={(e) => void updateTaste(taste!.reference_ids, e.target.checked)} />
              Use it for new edits and the AI director
            </label>
            <button disabled={disabled} onClick={() => onMatch(profile)}
              className="mt-2 w-full rounded bg-violet-600 px-3 py-1.5 font-medium text-white hover:bg-violet-500 disabled:opacity-50">
              Edit this video with my taste
            </button>
          </>
        ) : (
          <p className="text-neutral-400">Study a few videos you like below. FRAMEWORK learns your taste from them and new edits follow it.</p>
        )}
      </div>

      {/* Study a new reference */}
      <div>
        <p className="mb-2 text-neutral-400">Paste a YouTube or Instagram link to a video whose editing you like.</p>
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

      {/* References */}
      {refs.length > 0 && (
        <ul className="space-y-1.5">
          {refs.map((ref) => {
            const st = ref.style!;
            const expanded = open === ref.media_id;
            return (
              <li key={ref.media_id} className="rounded border border-white/10 bg-white/[0.02]">
                <div className="flex items-center gap-2 p-2">
                  <input type="checkbox" title="Part of my taste" checked={inTaste(ref.media_id)} onChange={() => toggle(ref.media_id)} />
                  <button className="min-w-0 flex-1 text-left" onClick={() => setOpen(expanded ? null : ref.media_id)}>
                    <span className="block truncate text-neutral-200">{ref.title}</span>
                    <span className="text-neutral-500">{ref.site} · {st.pace} · {st.cuts_per_minute} cuts/min</span>
                  </button>
                </div>
                {expanded && (
                  <div className="space-y-2 border-t border-white/5 p-2">
                    <p className="text-neutral-300">{st.summary}</p>
                    <dl className="grid grid-cols-2 gap-y-1 text-neutral-400">
                      <dt>Typical shot</dt><dd className="text-right tabular-nums text-neutral-200">{st.median_shot_s}s</dd>
                      {st.median_pause_s !== null && (<><dt>Typical pause</dt><dd className="text-right tabular-nums text-neutral-200">{st.median_pause_s}s</dd></>)}
                      <dt>Shape</dt><dd className="text-right text-neutral-200">{ASPECT_LABEL[st.suggested.aspect] ?? st.suggested.aspect}</dd>
                    </dl>
                    <div className="flex gap-2">
                      <button disabled={disabled} onClick={() => onMatch(st)}
                        className="flex-1 rounded border border-white/10 py-1.5 hover:bg-white/5 disabled:opacity-50">Match just this one</button>
                      <a href={ref.url} target="_blank" rel="noreferrer noopener" className="rounded border border-white/10 px-2 py-1.5 hover:bg-white/5">Open ↗</a>
                    </div>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
      <p className="text-[11px] text-neutral-600">Use public videos for study only. Downloads stay on this computer and never go into your export. Matching redoes the auto edit; Ctrl+Z undoes it.</p>
    </div>
  );
}
