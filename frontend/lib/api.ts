export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type MediaSummary = {
  media_id: string;
  original_name: string;
  duration_s: number;
  width: number;
  height: number;
  fps: number;
  orientation: "vertical" | "horizontal" | "square" | "unknown";
  has_audio: boolean;
  info: {
    container: string;
    size_bytes: number;
    bitrate: number | null;
    video: {
      codec: string;
      pix_fmt: string | null;
      bit_depth: number | null;
      color_transfer: string | null;
      color_primaries: string | null;
    } | null;
    audio: { codec: string; sample_rate: number; channels: number } | null;
  };
};

export type Aspect = "source" | "9:16" | "16:9" | "1:1" | "4:5";

export type EditRequest = {
  aspect: Aspect;
  remove_silences: boolean;
  punch_ins: boolean;
  creative_cuts: boolean;
  // Optional pacing; set by "Match this style" from a reference video.
  padding_s?: number;
  keep_pauses_under_s?: number;
};

export type Segment = { src_in: number; src_out: number; zoom: number; focus_x?: number; focus_y?: number; reason: string };

export type RemovedPart = {
  start: number;
  end: number;
  kind: "filler" | "stutter" | "retake" | "repetition" | "off_message";
  text: string;
  reason: string;
};

export type CaptionStyle = "pop" | "karaoke" | "clean" | "boxed";

export type CaptionSettings = {
  enabled: boolean;
  style: CaptionStyle;
  position: number;
  size: number;
  words_per_line: number;
  uppercase: boolean;
  color: string;
  highlight: string;
};

export type CapLine = { start: number; end: number; words: { text: string; start: number; end: number }[] };

export type Plan = {
  version: string;
  media_id: string;
  brain: string;
  summary: string;
  message: string;
  segments: Segment[];
  removed: RemovedPart[];
  captions: CaptionSettings;
  output: { aspect: Aspect; width: number | null; height: number | null; fps: number | null; crf: number; audio_bitrate_k: number };
};

export type PlanResponse = {
  plan: Plan;
  validation: { ok: boolean; errors: string[]; warnings: string[] };
  source_duration_s: number;
};

export type Job = {
  job_id: string;
  media_id: string;
  status: "queued" | "running" | "done" | "failed";
  progress: number;
  message: string;
  error: string | null;
  output: string | null;
  stages?: string[]; // staged jobs (the auto edit): step names, and the one running now
  stage?: number;
};

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    });
  } catch {
    throw new Error(`Cannot reach the backend at ${API_URL}. Is it running?`);
  }
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const detail = body?.detail;
    const msg =
      typeof detail === "string"
        ? detail
        : detail?.errors
          ? `${detail.message}: ${detail.errors.join("; ")}`
          : `Request failed (HTTP ${res.status})`;
    throw new Error(msg);
  }
  return body as T;
}

export const planEdit = (mediaId: string, req: EditRequest) =>
  call<PlanResponse>(`/api/media/${mediaId}/plan`, { method: "POST", body: JSON.stringify(req) });

export const startRender = (mediaId: string, req: EditRequest, plan?: Plan) =>
  call<Job>(`/api/media/${mediaId}/render`, { method: "POST", body: JSON.stringify({ request: req, plan }) });

export type ChatResponse = {
  reply: string;
  changes: string[];
  plan: Plan;
  validation: { ok: boolean; errors: string[]; warnings: string[] };
  mode: "rules" | "claude";
};

export const sendChat = (mediaId: string, message: string, plan: Plan) =>
  call<ChatResponse>(`/api/media/${mediaId}/chat`, { method: "POST", body: JSON.stringify({ message, plan }) });

export const getMedia = (mediaId: string) => call<MediaSummary>(`/api/media/${mediaId}`);

export type Waveform = { rate: number; peaks: number[] };
export const getWaveform = (mediaId: string) => call<Waveform>(`/api/media/${mediaId}/waveform`);

export type Word = { i: number; start: number; end: number; text: string; prob: number };
export type Transcript = { model: string; language: string; words: Word[] };
export const getTranscript = (mediaId: string) => call<Transcript>(`/api/media/${mediaId}/transcript`);

export const getCaptions = (mediaId: string, plan: Plan) =>
  call<CapLine[]>(`/api/media/${mediaId}/captions`, { method: "POST", body: JSON.stringify({ plan }) });

export const fontUrl = (file: string) => `${API_URL}/api/fonts/${file}`;

export const proxyUrl = (mediaId: string) => `${API_URL}/api/media/${mediaId}/proxy.mp4`;

export const getJob = (jobId: string) => call<Job>(`/api/jobs/${jobId}`);

// ------------------------------------------------------------------ reference videos

export type ReferenceStyle = {
  duration_s: number;
  shot_count: number;
  cuts_per_minute: number;
  avg_shot_s: number;
  median_shot_s: number;
  speech_ratio: number | null;
  median_pause_s: number | null;
  orientation: string;
  pace: "fast" | "medium" | "slow";
  suggested: { aspect: Aspect; punch_ins: boolean; keep_pauses_under_s: number; padding_s: number };
  summary: string;
};

export type Reference = {
  media_id: string;
  url: string;
  site: "YouTube" | "Instagram";
  title: string;
  uploader: string | null;
  style: ReferenceStyle | null;
};

/** Start fetching a YouTube or Instagram link; poll the returned job, then getReference(job.media_id). */
export const importReference = (url: string) =>
  call<Job>(`/api/references`, { method: "POST", body: JSON.stringify({ url }) });
export const getReference = (mediaId: string) => call<Reference>(`/api/references/${mediaId}`);

export type Taste = {
  enabled: boolean;
  reference_ids: string[];
  profile: {
    references: number;
    pace: "fast" | "medium" | "slow";
    cuts_per_minute: number;
    median_shot_s: number;
    median_pause_s: number | null;
    aspect: Aspect;
    suggested: ReferenceStyle["suggested"];
    summary: string;
    notes: string[];
  } | null;
};
export const getTaste = () => call<Taste>(`/api/taste`);
export const setTaste = (referenceIds: string[], enabled: boolean) =>
  call<Taste>(`/api/taste`, { method: "PUT", body: JSON.stringify({ reference_ids: referenceIds, enabled }) });

// ------------------------------------------------------------------ staged auto edit

export const startAutoEdit = (mediaId: string, req: EditRequest) =>
  call<Job>(`/api/media/${mediaId}/autoedit`, { method: "POST", body: JSON.stringify(req) });
export const getAutoEdit = (mediaId: string, jobId: string) =>
  call<PlanResponse>(`/api/media/${mediaId}/autoedit/${jobId}`);

/** Run the auto edit as a background job, reporting each poll, and resolve with the plan. */
export async function runAutoEdit(mediaId: string, req: EditRequest, onJob: (job: Job) => void): Promise<PlanResponse> {
  let job = await startAutoEdit(mediaId, req);
  onJob(job);
  while (job.status === "queued" || job.status === "running") {
    await new Promise((r) => setTimeout(r, 700));
    job = await getJob(job.job_id);
    onJob(job);
  }
  if (job.status === "failed") throw new Error(job.error ?? "The auto edit failed");
  return getAutoEdit(mediaId, job.job_id);
}

export const contactSheetUrl = (mediaId: string) => `${API_URL}/api/media/${mediaId}/contact.jpg`;
export const listReferences = () => call<Reference[]>(`/api/references`);

export const exportUrl = (job: Job) => `${API_URL}/api/media/${job.media_id}/exports/${job.output}`;

/** Upload a video with progress reporting. Uses XHR because fetch has no upload progress. */
export function uploadMedia(file: File, onProgress: (pct: number) => void): Promise<MediaSummary> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_URL}/api/media`);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onProgress(Math.round((e.loaded / e.total) * 100));
    };
    xhr.onload = () => {
      let body: unknown = null;
      try {
        body = JSON.parse(xhr.responseText);
      } catch {
        /* non-JSON error page */
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as MediaSummary);
      else {
        const detail = (body as { detail?: string } | null)?.detail;
        reject(new Error(detail ?? `Upload failed (HTTP ${xhr.status})`));
      }
    };
    xhr.onerror = () => reject(new Error(`Cannot reach the backend at ${API_URL}. Is it running?`));
    const form = new FormData();
    form.append("file", file);
    xhr.send(form);
  });
}
