import { useEffect, useRef, useState } from "react";
import { Icon } from "./Icon";
import { getResultUrl, type AdaptationJob, type Format } from "../api";

export const formats = [
  { id: "docx", label: "Word", color: "#205ab1", mark: "W" },
  { id: "pdf", label: "PDF", color: "#bd3436", mark: "PDF" },
  { id: "xml", label: "XML", color: "#13775c", mark: "</>" },
  { id: "pptx", label: "PowerPoint", color: "#bf4a1f", mark: "P" },
] as const;

export function FormatIcon({ format }: { format: (typeof formats)[number] }) {
  return (
    <svg
      aria-hidden="true"
      width="30"
      height="32"
      viewBox="0 0 30 32"
      fill={format.color}
    >
      <path d="M7 1h12l8 8v19a3 3 0 0 1-3 3H7a3 3 0 0 1-3-3V4a3 3 0 0 1 3-3Z" />
      <path d="M19 1v8h8" fill="#ffffff85" />
      <text
        x="15.5"
        y="23"
        textAnchor="middle"
        fill="white"
        fontWeight="750"
        fontSize={format.mark.length > 1 ? 10 : 16}
      >
        {format.mark}
      </text>
    </svg>
  );
}

export function DownloadMenu({ job }: { job: AdaptationJob }) {
  const [open, setOpen] = useState(false);
  const [notice, setNotice] = useState("");
  const [pending, setPending] = useState(false);
  const container = useRef<HTMLDivElement>(null);
  const toggle = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    function close(e: Event) {
      if (!container.current?.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener("pointerdown", close);
    document.addEventListener("focusin", close);
    return () => {
      document.removeEventListener("pointerdown", close);
      document.removeEventListener("focusin", close);
    };
  }, [open]);

  async function download(url: string, format: Format) {
    setOpen(false);
    toggle.current?.focus();
    if (format !== "pptx" && format !== "xml") return;
    setNotice("");
    setPending(true);
    try {
      const result = await fetch(url);
      if (!result.ok) throw new Error((await result.json()).detail);
      const overflow = result.headers.get("X-PEP-Overflow");
      if (overflow)
        setNotice(
          "Débordement à vérifier sur les diapositives " +
            overflow.split(",").join(", ") +
            ".",
        );
      const blob = await result.blob();
      const link = document.createElement("a");
      link.href = URL.createObjectURL(blob);
      const disposition = result.headers.get("Content-Disposition") || "";
      const encoded = disposition.match(/filename\*=utf-8''([^;]+)/i)?.[1];
      const plain = disposition.match(/filename="([^"]+)"/i)?.[1];
      link.download = encoded
        ? decodeURIComponent(encoded)
        : (plain ??
          "adaptation." + (blob.type === "application/zip" ? "zip" : format));
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 30000);
    } catch (error) {
      setNotice(
        error instanceof Error ? error.message : "Le téléchargement a échoué.",
      );
    } finally {
      setPending(false);
    }
  }

  return (
    <div
      ref={container}
      className="downloads"
      onKeyDown={(event) => {
        if (event.key === "Escape" && open) {
          event.stopPropagation();
          setOpen(false);
          toggle.current?.focus();
        }
      }}
    >
      <button
        ref={toggle}
        type="button"
        className="primary-button"
        aria-expanded={open}
        disabled={pending}
        onClick={() => setOpen(!open)}
      >
        <Icon name="download" size={18} />
        {pending ? "Préparation…" : "Télécharger"}
        <Icon name="chevron" size={15} />
      </button>
      {open && (
        <div
          className="download-options"
          role="group"
          aria-label="Formats de téléchargement"
        >
          {formats.map((format) => {
            const pdf = format.id === "pdf";
            const url = getResultUrl(
              job.id,
              pdf && job.final_pdf_available ? "final-pdf" : format.id,
            );
            const disabled =
              pdf && !job.pdf_available && !job.final_pdf_available;
            return (
              <div key={format.id}>
                <a
                  href={disabled ? undefined : url}
                  aria-disabled={disabled}
                  onClick={(event) => {
                    if (disabled) return;
                    if (format.id === "xml" || format.id === "pptx")
                      event.preventDefault();
                    void download(url, format.id);
                  }}
                >
                  <FormatIcon format={format} />
                  <span>
                    {format.label}
                    {disabled && <small>Indisponible</small>}
                    {pdf && job.final_pdf_available && <small>Validé</small>}
                  </span>
                </a>
                {pdf &&
                  job.pdf_available &&
                  job.final_pdf_available &&
                  !job.validated && (
                    <a
                      className="draft-pdf"
                      href={getResultUrl(job.id, "pdf")}
                      onClick={() => setOpen(false)}
                    >
                      Version en cours
                    </a>
                  )}
              </div>
            );
          })}
        </div>
      )}
      {notice && (
        <p role="alert" className="download-notice">
          {notice}
        </p>
      )}
    </div>
  );
}
