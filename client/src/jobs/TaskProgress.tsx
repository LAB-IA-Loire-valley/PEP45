import { useEffect, useState } from "react";
import type { JobProgress } from "../api";
import { Icon } from "../components/Icon";

export function duration(seconds: number) {
  const pad = (value: number) => String(value).padStart(2, "0");
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor(seconds / 60) % 60;
  return (
    (hours ? hours + " h " : "") +
    pad(minutes) +
    " min " +
    pad(seconds % 60) +
    " s"
  );
}

function Elapsed({
  startedAt,
  serverTime,
}: {
  startedAt: number;
  serverTime?: number;
}) {
  // Keep the worker's time base even if the workstation clock differs.
  const [offset] = useState(() =>
    serverTime == null ? 0 : serverTime - Date.now() / 1000,
  );
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  const elapsed = Math.max(0, Math.floor(now / 1000 + offset - startedAt));
  return (
    <span className="task-clock" role="timer">
      <Icon name="history" size={16} />
      {duration(elapsed)} écoulées
    </span>
  );
}

export function TaskProgress({ progress }: { progress?: JobProgress | null }) {
  const total = progress?.total_pages;
  const completed = progress?.completed_pages;
  const remaining = total && completed != null ? total - completed : null;
  return (
    <div className="task-progress">
      {remaining != null && total && completed != null && (
        <div className="task-pages">
          <div className="task-count">
            <span>
              {completed} {completed === 1 ? "page traitée" : "pages traitées"}{" "}
              sur {total}
            </span>
            <span>
              {remaining} {remaining === 1 ? "restante" : "restantes"}
            </span>
          </div>
          <progress aria-label="Pages traitées" value={completed} max={total} />
        </div>
      )}
      {progress?.started_at != null && (
        <Elapsed
          key={progress.started_at}
          startedAt={progress.started_at}
          serverTime={progress.server_time}
        />
      )}
    </div>
  );
}
