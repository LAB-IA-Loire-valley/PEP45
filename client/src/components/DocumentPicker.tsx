import { useRef, useState } from "react";
import { Icon, IconButton } from "./Icon";

const fileSize = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 1 });

export function DocumentPicker({
  file,
  locked,
  onSelect,
  onRename,
}: {
  file: File | null;
  locked: boolean;
  onSelect: (file: File) => void;
  onRename: (file: File) => void;
}) {
  const [dragging, setDragging] = useState(false);
  const [draft, setDraft] = useState<string | null>(null);
  const [error, setError] = useState("");
  const renameButton = useRef<HTMLButtonElement>(null);
  const extension = file?.name.match(/\.[^.]+$/)?.[0] ?? "";
  const editing = draft !== null && file && !locked;

  function closeEditor() {
    setDraft(null);
    setError("");
    renameButton.current?.focus();
  }

  function saveName() {
    if (!file || draft === null) return;
    let name = draft.trim();
    if (name.toLowerCase().endsWith(extension.toLowerCase())) {
      name = name.slice(0, -extension.length).trim();
    }
    if (!name || name.endsWith(".") || /[<>:"/\\|?*\p{Cc}]/u.test(name)) {
      setError("Choisissez un nom de fichier sans caractères interdits.");
      return;
    }
    onRename(
      new File([file], name + extension, {
        type: file.type,
        lastModified: file.lastModified,
      }),
    );
    closeEditor();
  }

  function pick(next: File) {
    setDraft(null);
    setError("");
    onSelect(next);
  }

  return (
    <div className="document-picker">
      <label
        className={`dropzone${dragging ? " dragging" : ""}${locked ? " locked" : ""}`}
        onDragOver={(event) => {
          event.preventDefault();
          if (!locked) setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(event) => {
          event.preventDefault();
          setDragging(false);
          if (!locked && event.dataTransfer.files[0])
            pick(event.dataTransfer.files[0]);
        }}
      >
        <input
          type="file"
          className="visually-hidden"
          disabled={locked}
          accept=".pdf,.docx,.xml,.zip"
          aria-label={file ? "Changer le fichier" : "Choisir un fichier"}
          onChange={(event) => {
            const next = event.target.files?.[0];
            if (next) pick(next);
            event.target.value = "";
          }}
        />
        <span className="upload-icon" aria-hidden="true">
          <Icon name={file ? "check" : "upload"} />
        </span>
        <span className="drop-copy">
          <strong>{file ? file.name : "Choisir un fichier"}</strong>
          <span>
            {file
              ? `${fileSize.format(file.size / 1024)} Kio${locked ? "" : " · Cliquer pour remplacer"}`
              : "ou le glisser ici · PDF, Word, DTBook (XML ou ZIP)"}
          </span>
        </span>
      </label>
      {file && !locked && (
        <IconButton
          ref={renameButton}
          className="rename-button"
          icon="edit"
          label="Renommer le fichier"
          aria-expanded={!!editing}
          onClick={() => {
            if (editing) closeEditor();
            else setDraft(file.name.slice(0, -extension.length));
          }}
        />
      )}
      {editing && (
        <div className="rename-editor">
          <div className="rename-controls">
            <input
              type="text"
              aria-label="Nom du fichier"
              aria-invalid={!!error}
              autoFocus
              onFocus={(event) => event.currentTarget.select()}
              maxLength={255 - extension.length}
              value={draft}
              onChange={(event) => {
                setDraft(event.target.value);
                setError("");
              }}
              onKeyDown={(event) => {
                if (event.key === "Enter" || event.key === "Escape") {
                  event.preventDefault();
                  if (event.key === "Enter") saveName();
                  else closeEditor();
                }
              }}
            />
            <span>{extension}</span>
            <IconButton
              icon="check"
              label="Valider le nom"
              onClick={saveName}
            />
            <IconButton
              icon="close"
              label="Annuler le renommage"
              onClick={closeEditor}
            />
          </div>
          {error && (
            <p role="alert" className="form-error">
              {error}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
