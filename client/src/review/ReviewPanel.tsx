import { Icon } from "../components/Icon";
import type { AdaptationJob } from "../api";
export function ReviewPanel({
  job,
}: {
  job: AdaptationJob;
  onUpdate: () => void;
}) {
  return (
    <button
      className="secondary-button"
      type="button"
      onClick={() => {
        window.location.hash = "editeur/" + encodeURIComponent(job.id);
      }}
    >
      <Icon name="eye" size={18} />
      {job.validated ? "Revoir" : "Relire"}
    </button>
  );
}
