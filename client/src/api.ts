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

export type PageLayout =
  "portrait" | "landscape" | "double_a5" | "a3_portrait" | "a3_landscape";

export interface AdaptationSettings {
  page_layout?: PageLayout | null;
  reading_aids?: ReadingAids | null;
  max_exercises_per_page?: number | null;
  font: string;
  font_size: number;
  line_spacing: number;
  bold: boolean;
  uppercase: boolean;
  letter_spacing: number | null;
  grayscale: boolean;
  preserve_script: boolean;
  box_source_bold: boolean;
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

export interface AdaptationJob {
  id: string;
  status: JobStatus;
  source_format: "pdf" | "docx";
  selected_pages: number[] | null;
  isbn_ean: string | null;
  attempts: number;
  error: string | null;
  result_url: string | null;
  pdf_available?: boolean;
  review_pages?: number[];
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
  if (body === null)
    throw new Error("Le serveur a renvoyé une réponse illisible.");
  return body as T;
}

export function listProfiles(signal?: AbortSignal): Promise<Profile[]> {
  return request("/profiles", { signal });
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

export function getResultUrl(
  id: string,
  format: "docx" | "pdf" = "docx",
): string {
  const url = `/api/adaptations/jobs/${encodeURIComponent(id)}/result`;
  return format === "pdf" ? `${url}?format=pdf` : url;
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
) {
  return request<ReviewPage>(reviewPath(id, page.number), {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ revision: page.revision, edits, validate }),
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
