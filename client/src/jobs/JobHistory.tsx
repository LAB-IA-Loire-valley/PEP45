import { useCallback, useState } from "react";
import { searchJobs, type AdaptationJob } from "../api";
import { usePagedSearch, LoadMore } from "../hooks/usePagedSearch";
import { useJobPolling, type TrackedJob } from "./useJobTracking";
import { JobList } from "./JobList";
import { Icon, IconButton } from "../components/Icon";
function Monitor({
  id,
  report,
}: {
  id: string;
  report: (
    id: string,
    update: { job: AdaptationJob | null; error: string },
  ) => void;
}) {
  useJobPolling(id, 0, report);
  return null;
}
export function JobHistory({
  tracked,
  onRetry,
}: {
  tracked: TrackedJob[];
  onRetry: (id: string) => void;
}) {
  const [query, setQuery] = useState("");
  const data = usePagedSearch(searchJobs, query);
  const { patch } = data;
  const report = useCallback(
    (id: string, update: { job: AdaptationJob | null }) => {
      if (update.job) patch(id, { job: update.job });
    },
    [patch],
  );
  const known = new Set(data.items.map((item) => item.id));
  const fresh = tracked.filter(
    (item) =>
      !known.has(item.id) &&
      [item.documentName, item.profileName ?? ""]
        .join(" ")
        .toLocaleLowerCase()
        .includes(query.toLocaleLowerCase()),
  );
  const jobs = [
    ...fresh,
    ...data.items.map((item) => ({
      id: item.id,
      documentName: item.document_name,
      createdAt: item.created_at,
      profileName: item.profile_name,
      job: tracked.find((t) => t.id === item.id)?.job ?? item.job,
      error: "",
      refresh: 0,
    })),
  ];
  return (
    <>
      <div className="library-search">
        <Icon name="search" />
        <input
          type="search"
          aria-label="Rechercher une adaptation"
          placeholder="Un document, un profil, un ISBN…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        {query && (
          <IconButton
            icon="close"
            label="Effacer la recherche"
            onClick={() => setQuery("")}
          />
        )}
      </div>
      {data.items
        .filter(
          (item) =>
            item.job.status === "running" || item.job.status === "queued",
        )
        .map((item) => (
          <Monitor key={item.id} id={item.id} report={report} />
        ))}
      {jobs.length > 0 && <JobList jobs={jobs} onRetry={onRetry} />}
      <LoadMore {...data} onMore={data.more} />
      {!jobs.length && !data.loading && !data.error && (
        <p className="panel">
          {query
            ? "Aucune adaptation ne correspond à la recherche."
            : "Aucune adaptation enregistrée."}
        </p>
      )}
    </>
  );
}
