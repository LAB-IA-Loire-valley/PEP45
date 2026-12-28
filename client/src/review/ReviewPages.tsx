import { useEffect, useRef } from "react";
import { Icon } from "../components/Icon";
import type { ReviewPage } from "../api";

export function ReviewPages({
  jobId,
  page,
  output,
  busy,
  onClose,
  onPage,
  onSheet,
}: {
  jobId: string;
  page: ReviewPage;
  output: number;
  busy: boolean;
  onClose: () => void;
  onPage: (number: number) => void;
  onSheet: (number: number, output: number) => void;
}) {
  const active = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    active.current?.scrollIntoView?.({ block: "nearest" });
  }, [page.number]);

  const validated = new Set(page.validated);
  const entries =
    page.page_index ??
    page.pages.map((number) => ({
      number,
      label: number === page.number ? page.label : null,
      needs_review: number === page.number && page.alerts.length > 0,
      output_pages: number === page.number ? (page.output_pages ?? []) : [],
    }));
  const assigned = new Set(entries.flatMap((entry) => entry.output_pages));
  const otherSheets = Array.from(
    { length: page.preview },
    (_, index) => index + 1,
  ).filter((sheet) => !assigned.has(sheet));

  function sheetButton(number: number, sheet: number) {
    return (
      <button
        type="button"
        className="editor-sheet-choice"
        key={sheet}
        disabled={busy}
        aria-pressed={page.number === number && output === sheet}
        onClick={() => onSheet(number, sheet)}
      >
        Feuille adaptée {sheet}
      </button>
    );
  }

  return (
    <nav
      id="editor-pages"
      className="editor-pages"
      aria-label="Pages de l’adaptation"
    >
      <header className="editor-pages-title">
        <h2>Pages</h2>
        <button
          type="button"
          className="icon-button"
          aria-label="Replier les pages"
          onClick={onClose}
        >
          <Icon name="close" size={17} />
        </button>
      </header>
      {page.preview > 0 && (
        <p className="editor-page-position">
          Feuille {output} / {page.preview}
        </p>
      )}
      <div className="editor-page-list">
        <ol>
          {entries.map((entry) => {
            const status = validated.has(entry.number)
              ? "Validée"
              : entry.needs_review
                ? "À vérifier"
                : "À relire";
            const current = entry.number === page.number;
            return (
              <li key={entry.number}>
                <button
                  ref={current ? active : undefined}
                  type="button"
                  className="editor-source-choice"
                  disabled={busy}
                  aria-current={current ? "page" : undefined}
                  aria-label={`Ouvrir la page source ${entry.number} · ${status}`}
                  onClick={() => onPage(entry.number)}
                >
                  <img
                    src={`/api/adaptations/jobs/${encodeURIComponent(jobId)}/source-thumbnail?page=${entry.number}&size=144`}
                    alt=""
                    width={40}
                    height={53}
                    loading="lazy"
                    decoding="async"
                    className="editor-page-thumbnail"
                  />
                  <span>
                    <strong>Page {entry.number}</strong>
                    {entry.label && entry.label !== String(entry.number) && (
                      <small>Manuel {entry.label}</small>
                    )}
                    <small
                      className={
                        validated.has(entry.number)
                          ? "page-checked"
                          : entry.needs_review
                            ? "page-alert"
                            : ""
                      }
                    >
                      {validated.has(entry.number) && (
                        <Icon name="check" size={13} />
                      )}
                      {status}
                    </small>
                  </span>
                </button>
                {entry.output_pages.length > 1 && (
                  <div className="editor-page-sheets">
                    {entry.output_pages.map((sheet) =>
                      sheetButton(entry.number, sheet),
                    )}
                  </div>
                )}
              </li>
            );
          })}
        </ol>
        {!!otherSheets.length && (
          <details className="editor-other-sheets">
            <summary>Autres feuilles adaptées</summary>
            <div className="editor-page-sheets">
              {otherSheets.map((sheet) => sheetButton(page.number, sheet))}
            </div>
          </details>
        )}
      </div>
    </nav>
  );
}
