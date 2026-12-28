import { useEffect, useRef, useState } from "react";
import { Icon } from "./Icon";

export type RenderPage = (
  page: number,
  canvas: HTMLCanvasElement,
  signal: AbortSignal,
) => Promise<void>;

export function PdfReader({
  pageCount,
  renderPage,
}: {
  pageCount: number;
  renderPage: RenderPage;
}) {
  const viewport = useRef<HTMLDivElement>(null);
  const [failed, setFailed] = useState<number[]>([]);
  useEffect(() => {
    const root = viewport.current;
    if (!root) return;
    const active = new Map<HTMLCanvasElement, AbortController>();
    setFailed([]);
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          const canvas = entry.target as HTMLCanvasElement;
          if (!entry.isIntersecting) {
            active.get(canvas)?.abort();
            active.delete(canvas);
            canvas.width = canvas.height = 0;
            continue;
          }
          if (active.has(canvas)) continue;
          const controller = new AbortController();
          active.set(canvas, controller);
          const page = Number(canvas.dataset.page);
          void renderPage(page, canvas, controller.signal).catch(() => {
            if (!controller.signal.aborted)
              setFailed((pages) => [...pages, page]);
          });
        }
      },
      { root, rootMargin: "200px 0px" },
    );
    root
      .querySelectorAll("canvas")
      .forEach((canvas) => observer.observe(canvas));
    return () => {
      observer.disconnect();
      active.forEach((controller) => controller.abort());
    };
  }, [pageCount, renderPage]);

  return (
    <div className="pdf-reader">
      <div className="reader-heading">
        <Icon name="document" size={18} />
        <strong>
          {pageCount} {pageCount === 1 ? "page" : "pages"}
        </strong>
      </div>
      <div
        ref={viewport}
        className="reader-viewport"
        tabIndex={0}
        role="region"
        aria-label="Aperçu du PDF"
      >
        {Array.from({ length: pageCount }, (_, index) => (
          <figure key={index}>
            <figcaption>Page {index + 1}</figcaption>
            <canvas
              role="img"
              aria-label={"Page " + (index + 1)}
              data-page={index + 1}
            />
            {failed.includes(index + 1) && (
              <p role="alert">Cette page n’a pas pu être affichée.</p>
            )}
          </figure>
        ))}
      </div>
    </div>
  );
}
