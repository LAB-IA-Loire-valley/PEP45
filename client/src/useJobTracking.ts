import { useEffect, useState } from "react";

import { fetchJob, type AdaptationJob } from "./api";

const ACTIVE_JOB = "pep45-active-job";

function saveJob(id: string | null) {
  try {
    if (id) sessionStorage.setItem(ACTIVE_JOB, id);
    else sessionStorage.removeItem(ACTIVE_JOB);
  } catch {
    // Tracking still works in this view if the browser blocks storage.
  }
}

function readJob(): string | null {
  try {
    return sessionStorage.getItem(ACTIVE_JOB);
  } catch {
    return null;
  }
}

export function messageFrom(error: unknown): string {
  return error instanceof Error
    ? error.message
    : "Une erreur est survenue. Réessayez.";
}

export function useJobTracking() {
  const [id, setId] = useState(readJob);
  const [job, setJob] = useState<AdaptationJob | null>(null);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    if (!id) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function refresh(jobId: string) {
      try {
        const next = await fetchJob(jobId, controller.signal);
        if (controller.signal.aborted) return;
        setJob(next);
        if (next.status === "queued" || next.status === "running") {
          timer = setTimeout(() => void refresh(jobId), 1500);
        }
      } catch (failure) {
        if (!controller.signal.aborted) setError(messageFrom(failure));
      }
    }
    void refresh(id);
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [id, retry]);

  return {
    id,
    job,
    error,
    track(next: AdaptationJob) {
      setError("");
      setJob(next);
      setId(next.id);
      saveJob(next.id);
    },
    retry() {
      setError("");
      setRetry((previous) => previous + 1);
    },
    reset() {
      setId(null);
      setJob(null);
      setError("");
      saveJob(null);
    },
  };
}
