import type { JobProgress } from "../api";
import { TaskProgress } from "./TaskProgress";
const stages: Record<string, { title: string; description: string }> = {
  extraction: {
    title: "Lecture du document",
    description: "Récupération du texte et des éléments de la page.",
  },
  ocr: {
    title: "Lecture et structure",
    description: "Lecture du texte et repérage de la structure.",
  },
  vision: {
    title: "Analyse des images",
    description: "Qwen Vision examine les figures et les exercices.",
  },
  language: {
    title: "Adaptation des consignes",
    description: "Qwen adapte les consignes selon le profil.",
  },
  composition: {
    title: "Composition du Word",
    description: "Mise en forme du document avec les réglages du profil.",
  },
  preview: {
    title: "Vérification du rendu PDF",
    description: "Préparation des pages à relire.",
  },
};
export function ProcessingAnimation({
  progress,
  jobId,
}: {
  progress?: JobProgress | null;
  jobId?: string;
}) {
  const stage = progress?.stage ?? "extraction";
  const content = stages[stage] ?? stages.extraction;
  return (
    <div className={"processing-banner phase-" + stage}>
      <div className="processing-paper" aria-hidden="true">
        {jobId && progress?.page && (
          <img
            className="processing-thumbnail"
            src={`/api/adaptations/jobs/${encodeURIComponent(jobId)}/source-thumbnail?page=${progress.page}`}
            alt=""
            onError={(e) => {
              e.currentTarget.style.visibility = "hidden";
            }}
            onLoad={(e) => {
              e.currentTarget.style.visibility = "visible";
            }}
          />
        )}
        <div className="paper-lines">
          <i />
          <i />
          <i />
        </div>
        <div className="paper-figure" />
        <div className="scan-beam" />
        <div className="vision-frame">
          <span className="vision-corner top-left" />
          <span className="vision-corner top-right" />
          <span className="vision-corner bottom-left" />
          <span className="vision-corner bottom-right" />
        </div>
        <div className="language-cursor" />
      </div>
      <div className="processing-copy">
        <span className="processing-eyebrow">
          {progress?.page
            ? `Page source ${progress.page}`
            : "Traitement du document"}
        </span>
        <p role="status">
          {content.title}
          <span className="activity-dots" aria-hidden="true">
            {" "}
            ···
          </span>
        </p>
        <span className="processing-description">{content.description}</span>
        <TaskProgress progress={progress} />
      </div>
    </div>
  );
}
