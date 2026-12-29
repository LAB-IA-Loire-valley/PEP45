export type PageLayout =
  "portrait" | "landscape" | "double_a5" | "a3_portrait" | "a3_landscape";

export type EmphasisRendering =
  "preserve" | "box" | "underline" | "black_highlight";

export interface ReadingPhoneme {
  sound: string;
  color: string | null;
  style: "bold" | "underline" | null;
}

export interface LineMarking {
  mode: "color" | "highlight";
  palette: string[];
  cadence: number;
}

export interface ReadingAids {
  color_mode: "off" | "words" | "syllables";
  palette: string[];
  cadence: number;
  lines?: LineMarking | null;
  arcs: boolean;
  arc_color: string;
  silent_color: string | null;
  preserve_source: boolean;
  phonemes: ReadingPhoneme[];
}

export interface AdaptationSettings {
  reading_aids?: ReadingAids | null;
  transcriber_note?: string | null;
  page_layout?: PageLayout | null;
  max_exercises_per_page?: number | null;
  fit_tables?: boolean;
  table_border_width?: number | null;
  font: string;
  font_size: number;
  line_spacing: number;
  bold: boolean;
  uppercase: boolean;
  letter_spacing: number | null;
  grayscale: boolean;
  preserve_script: boolean;
  box_source_bold: boolean;
  source_bold_emphasis?: EmphasisRendering | null;
  source_underline_emphasis?: EmphasisRendering;
  heading_font_size: number | null;
  black_title_banner: boolean;
  simplify_instructions: boolean;
}

export interface Profile extends AdaptationSettings {
  id: string;
  name: string;
  author: string | null;
}

export type ProfileSettings = Omit<Profile, "id">;
export type ProfileOverrides = Partial<AdaptationSettings>;

export type JobStatus = "queued" | "running" | "succeeded" | "failed";

export interface FontFamily {
  family: string;
  installed: boolean;
}
export interface JobProgress {
  stage: string;
  page: number | null;
  started_at?: number | null;
  server_time?: number;
  total_pages?: number | null;
  completed_pages?: number | null;
}
export type Format = "docx" | "pdf" | "xml" | "pptx";
export interface Conversion {
  id: string;
  target: Format;
  status: JobStatus;
  document_name: string;
  source_format: "pdf" | "docx" | "xml";
  result_name?: string | null;
  duration_seconds?: number | null;
  result_url: string | null;
  error?: string | null;
  progress?: JobProgress | null;
  alerts: string[];
}

export function createConversion(file: File, target: Format) {
  const body = new FormData();
  body.append("document", file);
  body.append("target", target);
  return request<Conversion>("/conversions", { method: "POST", body });
}

export function fetchConversion(id: string, signal?: AbortSignal) {
  return request<Conversion>("/conversions/" + encodeURIComponent(id), {
    signal,
  });
}
export function listFonts(signal?: AbortSignal): Promise<FontFamily[]> {
  return request("/fonts", { signal });
}

export interface AdaptationJob {
  progress?: JobProgress | null;
  duration_seconds?: number | null;
  id: string;
  status: JobStatus;
  source_format: "pdf" | "docx" | "xml";
  selected_pages: number[] | null;
  isbn_ean: string | null;
  attempts: number;
  error: string | null;
  result_url: string | null;
  pdf_available?: boolean;
  final_pdf_available?: boolean;
  review_pages?: number[];
  review_alerts?: string[];
  review_available?: boolean;
  validated?: boolean;
}

export interface PdfPreview {
  page_count: number;
  page: number;
  text: string | null;
  limitation: string | null;
}

interface CreateJobInput {
  profileId: string;
  file: File;
  pages: string;
  isbnEan: string;
  overrides?: ProfileOverrides;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, init).catch((error: unknown) => {
    if (init?.signal?.aborted) throw error;
    throw new Error("Impossible de joindre le serveur PEP45.");
  });
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    if (
      body &&
      typeof body === "object" &&
      "detail" in body &&
      typeof body.detail === "string"
    ) {
      throw new Error(body.detail);
    }
    if (response.status === 422)
      throw new Error("Vérifiez les champs du formulaire.");
    if (response.status >= 500)
      throw new Error("Le serveur PEP45 est indisponible.");
    throw new Error("La demande n’a pas pu être traitée.");
  }
  if (response.status === 204) return undefined as T;
  if (body === null)
    throw new Error("Le serveur a renvoyé une réponse illisible.");
  return body as T;
}

export function listProfiles(signal?: AbortSignal): Promise<Profile[]> {
  return request("/profiles?limit=20", { signal });
}

export function createProfile(settings: ProfileSettings): Promise<Profile> {
  return request("/profiles", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(settings),
  });
}

export function updateProfile(
  id: string,
  settings: ProfileSettings,
): Promise<Profile> {
  return request(`/profiles/${encodeURIComponent(id)}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(settings),
  });
}

export function createJob(input: CreateJobInput): Promise<AdaptationJob> {
  const body = new FormData();
  body.append("profile_id", input.profileId);
  body.append("document", input.file);
  if (input.pages.trim()) body.append("pages", input.pages.trim());
  if (input.isbnEan.trim()) body.append("isbn_ean", input.isbnEan.trim());
  if (input.overrides)
    body.append("profile_overrides", JSON.stringify(input.overrides));
  return request("/adaptations/jobs", { method: "POST", body });
}

export function fetchJob(
  id: string,
  signal?: AbortSignal,
): Promise<AdaptationJob> {
  return request(`/adaptations/jobs/${encodeURIComponent(id)}`, { signal });
}

export function previewPdf(
  file: File,
  signal?: AbortSignal,
): Promise<PdfPreview> {
  const body = new FormData();
  body.append("document", file);
  return request("/adaptations/jobs/pdf-preview", {
    method: "POST",
    body,
    signal,
  });
}

export interface VisualPreview {
  preview_id: string;
  page_count: number;
}

export function openPdfPreview(file: File, signal: AbortSignal) {
  const body = new FormData();
  body.append("document", file);
  body.append("visual", "true");
  return request<VisualPreview>("/adaptations/jobs/pdf-preview", {
    method: "POST",
    body,
    signal,
  });
}

export function closePdfPreview(id: string) {
  return fetch("/api/adaptations/jobs/pdf-preview/" + encodeURIComponent(id), {
    method: "DELETE",
    keepalive: true,
  }).catch(() => undefined);
}

export async function renderPdfPage(
  id: string,
  page: number,
  canvas: HTMLCanvasElement,
  signal: AbortSignal,
) {
  const response = await fetch(
    `/api/adaptations/jobs/pdf-preview/${encodeURIComponent(id)}/${page}`,
    { signal },
  );
  if (!response.ok) throw new Error("Page indisponible");
  const image = await createImageBitmap(await response.blob());
  try {
    if (signal.aborted) return;
    canvas.width = image.width;
    canvas.height = image.height;
    canvas.style.aspectRatio = `${image.width} / ${image.height}`;
    canvas.getContext("2d")?.drawImage(image, 0, 0);
  } finally {
    image.close();
  }
}

export function getResultUrl(
  id: string,
  format: "docx" | "pdf" | "final-pdf" | "pptx" | "xml" = "docx",
): string {
  const url = `/api/adaptations/jobs/${encodeURIComponent(id)}/result`;
  if (format === "final-pdf") return `${url}?format=pdf&final=true`;
  return format === "docx" ? url : `${url}?format=${format}`;
}

export function validatePdf(id: string) {
  return request<AdaptationJob>(
    `/adaptations/jobs/${encodeURIComponent(id)}/validate-pdf`,
    { method: "POST" },
  );
}

export interface ReviewPageSummary {
  number: number;
  label: string | null;
  needs_review: boolean;
  output_pages: number[];
}

export interface ReviewPage {
  revision: string;
  number: number;
  label: string | null;
  pages: number[];
  validated: number[];
  blocks: { index: number; text?: string; role: string }[];
  alerts: string[];
  preview: number;
  warning: string;
  output_pages: number[];
  page_index?: ReviewPageSummary[];
  settings?: AdaptationSettings | null;
  profile_name?: string | null;
  transcriber_note?: string | null;
  final_pdf_available?: boolean;
}

export function reviewPath(id: string, number: number) {
  return "/adaptations/jobs/" + encodeURIComponent(id) + "/review/" + number;
}

export function getReview(id: string, number: number) {
  return request<ReviewPage>(reviewPath(id, number));
}

export function saveReview(
  id: string,
  page: ReviewPage,
  edits: Record<number, string>,
  validate: boolean,
  note?: string | null,
) {
  return request<ReviewPage>(reviewPath(id, page.number), {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      revision: page.revision,
      edits,
      validate,
      transcriber_note: note,
    }),
  });
}

export function applyReviewSettings(
  id: string,
  page: ReviewPage,
  settings: AdaptationSettings,
) {
  return request<ReviewPage>(reviewPath(id, page.number), {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      revision: page.revision,
      edits: {},
      validate: false,
      settings,
    }),
  });
}

export interface PageResult<T> {
  items: T[];
  next_cursor: string | null;
}
export interface SavedAdaptation {
  id: string;
  document_name: string;
  profile_name: string | null;
  created_at: number;
  job: AdaptationJob;
}
function searchPath(path: string, q: string, cursor: string | null) {
  const params = new URLSearchParams({ q, limit: "20" });
  if (cursor) params.set("cursor", cursor);
  return path + "?" + params;
}
export function searchProfiles(
  q: string,
  cursor: string | null,
  signal: AbortSignal,
) {
  return request<PageResult<Profile>>(
    searchPath("/profiles/search", q, cursor),
    { signal },
  );
}
export function searchJobs(
  q: string,
  cursor: string | null,
  signal: AbortSignal,
) {
  return request<PageResult<SavedAdaptation>>(
    searchPath("/adaptations/jobs", q, cursor),
    { signal },
  );
}
export function deleteProfile(id: string) {
  return request<void>("/profiles/" + encodeURIComponent(id), {
    method: "DELETE",
  });
}

export interface ReadingPreview {
  words: {
    arc: string | null;
    parts: {
      text: string;
      color: string | null;
      style: "bold" | "underline" | null;
    }[];
  }[];
  unresolved: string[];
  protected: boolean;
}

export function previewReading(
  text: string,
  aids: ReadingAids,
  grayscale: boolean,
  signal: AbortSignal,
): Promise<ReadingPreview> {
  return request("/profiles/reading-preview", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, aids, grayscale }),
    signal,
  });
}
