import { useCallback, useEffect, useState } from "react";

import { fetchJob, type AdaptationJob } from "../api";

const STORAGE_KEY = "pep45-tracked-jobs";
const LEGACY_KEY = "pep45-active-job";

type JobReference = {
  id: string;
  documentName: string;
  profileName: string | null;
};

export type TrackedJob = JobReference & {
  createdAt?: number;
  job: AdaptationJob | null;
  error: string;
  refresh: number;
};

function isJobReference(value: unknown): value is JobReference {
  if (typeof value !== "object" || value === null) return false;
  const entry = value as Partial<JobReference>;
  return (
    typeof entry.id === "string" &&
    typeof entry.documentName === "string" &&
    (typeof entry.profileName === "string" || entry.profileName === null)
  );
}

function readJobs(): TrackedJob[] {
  try {
    const saved: unknown = JSON.parse(
      sessionStorage.getItem(STORAGE_KEY) ?? "[]",
    );
    const references = Array.isArray(saved) ? saved.filter(isJobReference) : [];
    const legacy = sessionStorage.getItem(LEGACY_KEY);
    if (legacy && !references.some(({ id }) => id === legacy)) {
      references.push({
        id: legacy,
        documentName: "Adaptation précédente",
        profileName: null,
      });
    }
    return references.map((job) => ({
      ...job,
      job: null,
      error: "",
      refresh: 0,
    }));
  } catch {
    return [];
  }
}

export function messageFrom(error: unknown): string {
  return error instanceof Error
    ? error.message
    : "Une erreur est survenue. Réessayez.";
}

export function isActive(job: TrackedJob) {
  return (
    !job.error &&
    (!job.job || job.job.status === "queued" || job.job.status === "running")
  );
}

type JobUpdate = Pick<TrackedJob, "job" | "error">;

export function useJobTracking() {
  const [items, setItems] = useState(readJobs);

  useEffect(() => {
    try {
      const references = items.map(({ id, documentName, profileName }) => ({
        id,
        documentName,
        profileName,
      }));
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(references));
      sessionStorage.removeItem(LEGACY_KEY);
    } catch {
      // The current view can track jobs when browser storage is unavailable.
    }
  }, [items]);

  const report = useCallback((id: string, update: JobUpdate) => {
    setItems((previous) =>
      previous.map((entry) =>
        entry.id === id ? { ...entry, ...update } : entry,
      ),
    );
  }, []);

  return {
    items,
    report,
    track(job: AdaptationJob, documentName: string, profileName: string) {
      setItems((previous) => [
        { id: job.id, job, documentName, profileName, error: "", refresh: 0 },
        ...previous.filter((entry) => entry.id !== job.id),
      ]);
    },
    retry(id: string) {
      setItems((previous) =>
        previous.map((entry) =>
          entry.id === id
            ? { ...entry, error: "", refresh: entry.refresh + 1 }
            : entry,
        ),
      );
    },
  };
}

export function useJobPolling(
  id: string,
  refresh: number,
  report: (id: string, update: JobUpdate) => void,
) {
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let latest: AdaptationJob | null = null;

    async function poll() {
      try {
        latest = await fetchJob(id, controller.signal);
        if (controller.signal.aborted) return;
        report(id, { job: latest, error: "" });
        if (latest.status === "queued" || latest.status === "running") {
          timer = setTimeout(() => void poll(), 1500);
        }
      } catch (failure) {
        if (!controller.signal.aborted) {
          report(id, { job: latest, error: messageFrom(failure) });
        }
      }
    }

    void poll();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [id, refresh, report]);
}
