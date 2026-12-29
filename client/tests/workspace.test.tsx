import {
  cleanup,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import * as api from "../src/api";
import { Workspace } from "../src/Workspace";

vi.mock("../src/api", async (importOriginal) => ({
  ...(await importOriginal<typeof api>()),
  listProfiles: vi.fn(),
  listFonts: vi.fn(),
  searchProfiles: vi.fn(),
  searchJobs: vi.fn(),
  createProfile: vi.fn(),
  updateProfile: vi.fn(),
  createJob: vi.fn(),
  fetchJob: vi.fn(),
  openPdfPreview: vi.fn(),
  closePdfPreview: vi.fn(),
  createConversion: vi.fn(),
  fetchConversion: vi.fn(),
}));

const profile = {
  id: "profile-1",
  name: "Lecture confort",
  author: "Camille Dupont",
  font: "Luciole",
  font_size: 22,
  line_spacing: 1.5,
  bold: true,
  uppercase: false,
  letter_spacing: null,
  grayscale: false,
  preserve_script: false,
  box_source_bold: false,
  heading_font_size: null,
  black_title_banner: false,
  simplify_instructions: false,
};

const queued: api.AdaptationJob = {
  id: "job-1",
  status: "queued",
  source_format: "pdf",
  selected_pages: [2],
  isbn_ean: null,
  error: null,
  result_url: null,
  attempts: 0,
};

beforeEach(() => {
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.resetAllMocks();
  sessionStorage.clear();
  window.history.replaceState(null, "", "/#adapter");
  vi.mocked(api.listProfiles).mockResolvedValue([profile]);
  vi.mocked(api.searchProfiles).mockImplementation(async (q) => ({
    items: (await api.listProfiles()).filter((p) =>
      (p.name + " " + p.author)
        .toLocaleLowerCase()
        .includes(q.toLocaleLowerCase()),
    ),
    next_cursor: null,
  }));
  vi.mocked(api.searchJobs).mockResolvedValue({ items: [], next_cursor: null });
  vi.mocked(api.listFonts).mockResolvedValue([
    { family: "Arial", installed: true },
    { family: "Luciole", installed: true },
    { family: "Verdana", installed: true },
  ]);
});

Object.assign(HTMLDialogElement.prototype, {
  showModal(this: HTMLDialogElement) {
    this.open = true;
  },
  close(this: HTMLDialogElement) {
    this.open = false;
  },
});
afterEach(cleanup);

it("uses a persistent sidebar for all views and lists shortcuts in settings", async () => {
  window.history.replaceState(null, "", "/");
  const user = userEvent.setup();
  render(<Workspace />);
  expect(screen.getByRole("heading", { name: "Accueil" })).toBeTruthy();
  const nav = screen.getByRole("navigation", {
    name: "Navigation de l’atelier",
  });
  expect(nav.closest("aside")).toBeTruthy();
  expect(
    within(nav)
      .getAllByRole("link")
      .map((link) => link.textContent),
  ).toEqual([
    "Accueil",
    "Adapter",
    "Convertir",
    "Profils",
    "Suivi",
    "Paramètres",
  ]);
  await user.keyboard("{Alt>}4{/Alt}");
  await screen.findByRole("heading", { name: "Raccourcis clavier" });
  expect(screen.getByText("Alt + 4")).toBeTruthy();
  expect(screen.getByText("Alt + 5")).toBeTruthy();
  expect(
    within(nav)
      .getByRole("link", { name: "Paramètres" })
      .getAttribute("aria-current"),
  ).toBe("page");
  await user.click(within(nav).getByRole("link", { name: "Adapter" }));
  await screen.findByRole("heading", { name: "Adapter un document" });
  await user.keyboard("{Alt>}{Home}{/Alt}");
  await screen.findByRole("heading", { name: "Accueil" });
});

it("identifies the workshop with a link to the official PEP Loiret website", async () => {
  render(<Workspace />);
  const link = screen.getByRole("link", { name: /les pep 45/i });
  expect(link.getAttribute("href")).toBe("https://www.peploiret.fr/");
  expect(within(link).getByRole("img", { name: /les pep 45/i })).toBeTruthy();
  expect(
    screen.getByRole("link", { name: /service pla.net/i }).getAttribute("href"),
  ).toBe(
    "https://www.peploiret.fr/esms/plateforme-adaptation-numerique-transition/",
  );
  await screen.findByRole("option", { name: /lecture confort/i });
});

it("shows the profile name and author, and handles profiles with no author", async () => {
  vi.mocked(api.listProfiles).mockResolvedValue([
    profile,
    { ...profile, id: "ancien", name: "Profil ancien", author: null },
  ]);
  const user = userEvent.setup();
  render(<Workspace />);
  const select = screen.getByLabelText(/profil d’adaptation/i);
  await screen.findByRole("option", {
    name: /lecture confort.*camille dupont/i,
  });
  await user.selectOptions(select, profile.id);
  expect(screen.getByText("Auteur : Camille Dupont")).toBeTruthy();
  expect(screen.getByText("Luciole · 22 pt")).toBeTruthy();
  expect(screen.getByText("Interligne 1,5")).toBeTruthy();
  for (const name of [
    "Créer un profil",
    "Modifier le profil",
    "Ajuster pour ce document",
  ]) {
    expect(
      screen.getByRole("button", { name }).querySelector("svg"),
    ).toBeTruthy();
  }
  await user.selectOptions(select, "ancien");
  expect(screen.getByText("Auteur non renseigné")).toBeTruthy();
});

it("prepares a PDF and offers the Word download after successful processing", async () => {
  vi.mocked(api.openPdfPreview).mockResolvedValue({
    page_count: 42,
    preview_id: "preview-1",
  });
  vi.mocked(api.createJob).mockResolvedValue(queued);
  vi.mocked(api.fetchJob).mockResolvedValue({
    ...queued,
    status: "succeeded",
    pdf_available: true,
    result_url: "/adaptations/jobs/job-1/result",
  });
  const user = userEvent.setup();
  render(<Workspace />);
  await screen.findByRole("option", { name: /lecture confort/i });
  await user.selectOptions(
    screen.getByLabelText(/profil d’adaptation/i),
    profile.id,
  );
  const file = new File(["sample"], "manuel.pdf", { type: "application/pdf" });
  Object.defineProperty(file, "size", { value: 12 * 1024 * 1024 });
  await user.upload(screen.getByLabelText(/choisir un fichier/i), file);
  await user.click(screen.getByRole("button", { name: /aperçu du pdf/i }));
  expect(
    await screen.findByRole("region", { name: "Aperçu du PDF" }),
  ).toBeTruthy();
  expect(screen.getByRole("img", { name: "Page 42" })).toBeTruthy();
  await user.type(screen.getByLabelText(/pages à adapter/i), "2");
  await user.click(
    screen.getByRole("button", { name: /lancer l’adaptation/i }),
  );
  expect(api.createJob).toHaveBeenCalledWith({
    profileId: profile.id,
    file,
    pages: "2",
    isbnEan: "",
  });
  expect(window.location.hash).toBe("#suivi");
  expect(api.closePdfPreview).toHaveBeenCalledWith("preview-1");
  expect(
    screen.getByRole("heading", { name: "Suivi des adaptations" }),
  ).toBeTruthy();
  expect(screen.getByText("Adaptation ajoutée à la file.")).toBeTruthy();
  expect(screen.queryByRole("link", { name: "Voir le suivi" })).toBeNull();
  const download = await screen.findByRole("button", { name: "Télécharger" });
  expect(screen.queryByRole("link", { name: "Word" })).toBeNull();
  await user.click(download);
  const menu = screen.getByRole("group", { name: "Formats de téléchargement" });
  const base = "/api/adaptations/jobs/job-1/result";
  for (const [label, suffix] of [
    ["Word", ""],
    ["PDF", "?format=pdf"],
    ["XML", "?format=xml"],
    ["PowerPoint", "?format=pptx"],
  ]) {
    const link = within(menu).getByRole("link", { name: label });
    expect(link.getAttribute("href")).toBe(base + suffix);
    expect(link.querySelector("svg")).toBeTruthy();
  }
  await user.keyboard("{Escape}");
  expect(download.getAttribute("aria-expanded")).toBe("false");
  expect(document.activeElement).toBe(download);
});

it("recovers a job after reload and lets the user retry a failed status refresh", async () => {
  sessionStorage.setItem("pep45-active-job", "job-1");
  vi.mocked(api.fetchJob)
    .mockRejectedValueOnce(new Error("Le serveur est indisponible."))
    .mockResolvedValue({
      ...queued,
      status: "failed",
      error: "L’OCR local est indisponible.",
    });
  const user = userEvent.setup();
  render(<Workspace />);
  await user.click(screen.getByRole("link", { name: /^suivi$/i }));
  expect(await screen.findByText("Le serveur est indisponible.")).toBeTruthy();
  await user.click(screen.getByRole("button", { name: /réessayer le suivi/i }));
  expect(await screen.findByText("L’OCR local est indisponible.")).toBeTruthy();
  await user.click(
    screen.getByRole("button", { name: /nouvelle adaptation/i }),
  );
  await waitFor(() =>
    expect(sessionStorage.getItem("pep45-active-job")).toBeNull(),
  );
  expect(
    screen.getByRole("heading", { name: /adapter un document/i }),
  ).toBeTruthy();
});

it("keeps the first job visible after sending a second one and reloading", async () => {
  const second = { ...queued, id: "job-2" };
  vi.mocked(api.createJob)
    .mockResolvedValueOnce(queued)
    .mockResolvedValueOnce(second);
  vi.mocked(api.fetchJob).mockImplementation(async (id) => ({
    ...(id === queued.id ? queued : second),
    status: id === queued.id ? "running" : "queued",
  }));
  const user = userEvent.setup();
  const { unmount } = render(<Workspace />);
  await screen.findByRole("option", { name: /lecture confort/i });
  await user.selectOptions(
    screen.getByLabelText(/profil d’adaptation/i),
    profile.id,
  );
  await user.upload(
    screen.getByLabelText(/choisir un fichier/i),
    new File(["a"], "premier.pdf"),
  );
  await user.click(
    screen.getByRole("button", { name: /lancer l’adaptation/i }),
  );
  await user.click(screen.getByRole("button", { name: "Nouvelle adaptation" }));
  await user.upload(
    screen.getByLabelText(/choisir un fichier/i),
    new File(["b"], "second.pdf"),
  );
  await user.click(
    screen.getByRole("button", { name: /lancer l’adaptation/i }),
  );
  expect(
    await screen.findByRole("heading", { name: "premier.pdf" }),
  ).toBeTruthy();
  expect(
    await screen.findByRole("heading", { name: "second.pdf" }),
  ).toBeTruthy();
  expect(api.createJob).toHaveBeenCalledTimes(2);
  unmount();
  render(<Workspace />);
  expect(
    await screen.findByRole("heading", { name: "premier.pdf" }),
  ).toBeTruthy();
  expect(
    await screen.findByRole("heading", { name: "second.pdf" }),
  ).toBeTruthy();
});

it("keeps the document and its settings on the form when the upload fails", async () => {
  vi.mocked(api.createJob).mockRejectedValue(new Error("Envoi interrompu"));
  const user = userEvent.setup();
  render(<Workspace />);
  await screen.findByRole("option", { name: /lecture confort/i });
  await user.selectOptions(
    screen.getByLabelText(/profil d’adaptation/i),
    profile.id,
  );
  await user.upload(
    screen.getByLabelText(/choisir un fichier/i),
    new File(["a"], "manuel.docx"),
  );
  await user.click(
    screen.getByRole("button", { name: /lancer l’adaptation/i }),
  );
  expect(await screen.findByText("Envoi interrompu")).toBeTruthy();
  expect(window.location.hash).toBe("#adapter");
  expect(screen.getByText("manuel.docx")).toBeTruthy();
  expect(
    screen
      .getByRole("button", { name: /lancer l’adaptation/i })
      .hasAttribute("disabled"),
  ).toBe(false);
});

it("renames a PDF without clearing the selected pages or changing its extension", async () => {
  const user = userEvent.setup();
  vi.mocked(api.createJob).mockResolvedValue(queued);
  vi.mocked(api.fetchJob).mockResolvedValue(queued);
  render(<Workspace />);
  await screen.findByRole("option", { name: /lecture confort/i });
  await user.selectOptions(
    screen.getByLabelText(/profil d’adaptation/i),
    profile.id,
  );
  const source = new File(["sample"], "manuel.v2.pdf", {
    type: "application/pdf",
  });
  await user.upload(screen.getByLabelText(/choisir un fichier/i), source);
  await user.type(screen.getByLabelText(/pages à adapter/i), "2-4");
  await user.click(screen.getByRole("button", { name: "Renommer le fichier" }));
  const input = screen.getByRole("textbox", { name: "Nom du fichier" });
  await user.clear(input);
  await user.type(input, "../chapitre");
  await user.keyboard("{Enter}");
  expect(screen.getByRole("alert").textContent).toMatch(/nom/i);
  expect(api.createJob).not.toHaveBeenCalled();
  await user.clear(input);
  await user.type(input, "Leçon 1.pdf");
  await user.keyboard("{Enter}");
  expect(screen.getByText("Leçon 1.pdf")).toBeTruthy();
  await user.click(
    screen.getByRole("button", { name: /lancer l’adaptation/i }),
  );
  expect(api.createJob).toHaveBeenCalledWith(
    expect.objectContaining({
      file: expect.objectContaining({
        name: "Leçon 1.pdf",
        size: source.size,
        type: source.type,
      }),
      pages: "2-4",
    }),
  );
  expect(screen.getByRole("heading", { name: "Leçon 1.pdf" })).toBeTruthy();
});

it("converts an imported document without choosing a profile", async () => {
  const user = userEvent.setup();
  const file = new File(["sample"], "livre.xml");
  vi.mocked(api.createConversion).mockResolvedValue({
    id: "conversion-1",
    target: "pptx",
    document_name: "Mesures.xml",
    source_format: "xml",
    status: "queued",
    result_url: null,
    alerts: [],
  });
  vi.mocked(api.fetchConversion).mockResolvedValue({
    id: "conversion-1",
    target: "pptx",
    document_name: "Mesures.xml",
    source_format: "xml",
    result_name: "Mesures.pptx",
    duration_seconds: 18,
    status: "succeeded",
    result_url: "/conversions/conversion-1/result",
    alerts: ["Vérifiez la diapositive 2."],
  });
  render(<Workspace />);
  await user.click(screen.getByRole("link", { name: /^convertir$/i }));
  expect(screen.queryByLabelText(/profil d’adaptation/i)).toBeNull();
  await user.upload(screen.getByLabelText(/choisir un fichier/i), file);
  await user.click(screen.getByRole("radio", { name: "PowerPoint" }));
  await user.click(screen.getByRole("button", { name: "Renommer le fichier" }));
  const input = screen.getByRole("textbox", { name: "Nom du fichier" });
  await user.clear(input);
  await user.type(input, "Mesures");
  await user.click(screen.getByRole("button", { name: "Valider le nom" }));
  await user.click(screen.getByRole("button", { name: "Convertir" }));
  expect(api.createConversion).toHaveBeenCalledWith(
    expect.objectContaining({ name: "Mesures.xml", size: file.size }),
    "pptx",
  );
  expect(
    (await screen.findByRole("link", { name: /télécharger/i })).getAttribute(
      "href",
    ),
  ).toBe("/api/conversions/conversion-1/result");
  expect(screen.getByText("Vérifiez la diapositive 2.")).toBeTruthy();
  expect(screen.getByText("Mesures.pptx")).toBeTruthy();
  expect(screen.getByText("00 min 18 s")).toBeTruthy();
  await user.click(screen.getByRole("button", { name: "Nouvelle conversion" }));
  expect(screen.getByLabelText(/choisir un fichier/i)).toBeTruthy();
  expect(sessionStorage.getItem("pep45-conversion")).toBeNull();
});

it("restores a running conversion without a local file and shows its progress", async () => {
  window.history.replaceState(null, "", "/#convertir");
  sessionStorage.setItem("pep45-conversion", "conversion-2");
  vi.mocked(api.fetchConversion).mockResolvedValue({
    id: "conversion-2",
    target: "docx",
    status: "running",
    document_name: "Manuel.pdf",
    source_format: "pdf",
    result_url: null,
    alerts: [],
    progress: {
      stage: "ocr",
      page: 4,
      completed_pages: 3,
      total_pages: 12,
      started_at: Date.now() / 1000 - 20,
    },
  });
  render(<Workspace />);
  expect(await screen.findByText("Manuel.pdf")).toBeTruthy();
  expect(screen.getByText("3 pages traitées sur 12")).toBeTruthy();
  expect(screen.getByText("9 restantes")).toBeTruthy();
  expect(screen.getByRole("progressbar").getAttribute("max")).toBe("12");
  expect(screen.queryByLabelText(/choisir un fichier/i)).toBeNull();
  expect(screen.getByText(/écoulées/)).toBeTruthy();
});

it("keeps the download accessible with a long list of conversion alerts", async () => {
  window.history.replaceState(null, "", "/#convertir");
  sessionStorage.setItem("pep45-conversion", "conversion-3");
  vi.mocked(api.fetchConversion).mockResolvedValue({
    id: "conversion-3",
    target: "docx",
    status: "succeeded",
    document_name: "Manuel.pdf",
    source_format: "pdf",
    result_name: "Manuel.docx",
    result_url: "/conversions/conversion-3/result",
    alerts: ["Vérifier la page 1.", "Vérifier la page 3."],
  });
  render(<Workspace />);
  const download = await screen.findByRole("link", {
    name: "Télécharger Word",
  });
  const alerts = screen.getByText("2 alertes à vérifier");
  expect(
    download.compareDocumentPosition(alerts) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  await userEvent.click(alerts);
  expect(screen.getByText("Vérifier la page 1.")).toBeTruthy();
  expect(screen.getByText("Vérifier la page 3.")).toBeTruthy();
});

it("opens the profiles view and uses a profile in the current draft", async () => {
  const user = userEvent.setup();
  render(<Workspace />);
  await user.upload(
    screen.getByLabelText(/choisir un fichier/i),
    new File(["a"], "manuel.pdf"),
  );
  await user.click(screen.getByRole("link", { name: /^profils$/i }));
  expect(
    await screen.findByRole("heading", { name: "Lecture confort" }),
  ).toBeTruthy();
  await user.click(screen.getByRole("link", { name: /utiliser ce profil/i }));
  expect(screen.getByText("manuel.pdf")).toBeTruthy();
  expect(
    (screen.getByLabelText(/profil d’adaptation/i) as HTMLSelectElement).value,
  ).toBe(profile.id);
});

it("reports an empty profile list instead of offering a broken submission", async () => {
  vi.mocked(api.listProfiles).mockResolvedValue([]);
  render(<Workspace />);
  expect(await screen.findByText(/aucun profil disponible/i)).toBeTruthy();
  expect(
    (
      screen.getByRole("button", {
        name: /lancer l’adaptation/i,
      }) as HTMLButtonElement
    ).disabled,
  ).toBe(true);
});

it("creates and selects a profile directly from an empty workspace", async () => {
  const saved = {
    ...profile,
    uppercase: true,
    letter_spacing: 5,
    grayscale: true,
    preserve_script: true,
    box_source_bold: true,
    source_bold_emphasis: "box" as const,
    source_underline_emphasis: "black_highlight" as const,
    heading_font_size: 26,
    page_layout: "landscape" as const,
    max_exercises_per_page: 2,
    fit_tables: true,
    table_border_width: 1.5,
  };
  vi.mocked(api.listProfiles).mockResolvedValue([]);
  vi.mocked(api.createProfile).mockResolvedValue(saved);
  const user = userEvent.setup();
  render(<Workspace />);
  await screen.findByText(/aucun profil disponible/i);
  await user.click(screen.getByRole("button", { name: /créer un profil/i }));
  const identity = screen.getByRole("group", { name: /identité du profil/i });
  const formatting = screen.getByRole("group", { name: /^lisibilité$/i });
  await user.type(
    within(identity).getByLabelText(/nom du profil/i),
    profile.name,
  );
  await user.type(screen.getByLabelText(/auteur du profil/i), profile.author);
  await user.click(screen.getByRole("radio", { name: profile.font }));
  const size = within(formatting).getByLabelText(/taille de police/i);
  await user.clear(size);
  await user.type(size, "22");
  await user.click(screen.getByLabelText(/mettre en gras/i));
  expect(screen.getByText("Affiner la présentation")).toBeTruthy();
  await user.type(screen.getByLabelText(/taille des titres de leçon/i), "26");
  await user.click(screen.getByRole("radio", { name: "5 pt" }));
  await user.click(screen.getByLabelText(/afficher en capitales/i));
  await user.click(screen.getByLabelText(/texte en nuances de gris/i));
  await user.click(screen.getByLabelText(/conserver l’écriture script/i));
  await user.selectOptions(screen.getByLabelText("Gras d’origine"), "box");
  await user.selectOptions(
    screen.getByLabelText("Soulignement d’origine"),
    "black_highlight",
  );
  await user.click(screen.getByRole("radio", { name: /^A4 paysage/ }));
  await user.click(screen.getByRole("radio", { name: "2" }));
  await user.click(screen.getByLabelText("Adapter les tableaux à la largeur"));
  await user.selectOptions(
    screen.getByLabelText("Contour des tableaux"),
    "1.5",
  );
  const sample = screen.getByText("Lis la consigne puis complète la phrase.");
  expect(sample.style.fontFamily).toContain(profile.font);
  expect(sample.style.fontSize).toBe("22pt");
  expect(sample.style.fontWeight).toBe("700");
  expect(sample.style.lineHeight).toBe("1.5");
  await user.click(
    screen.getByRole("button", { name: /enregistrer le profil/i }),
  );

  const { id, ...settings } = saved;
  expect(api.createProfile).toHaveBeenCalledWith(settings);
  expect(screen.getByText(/interlettrage 5 pt/i)).toBeTruthy();
  expect(screen.getByText(/encadrement du gras d’origine/i)).toBeTruthy();
  expect(
    screen.getByText(/surlignage noir du soulignement d’origine/i),
  ).toBeTruthy();
  expect(
    (screen.getByLabelText(/profil d’adaptation/i) as HTMLSelectElement).value,
  ).toBe(id);
});

it("keeps a failed edit in the form and updates the profile only after retry", async () => {
  vi.mocked(api.updateProfile)
    .mockRejectedValueOnce(new Error("Le serveur est indisponible."))
    .mockResolvedValue({
      ...profile,
      name: "Lecture confort 26",
      font_size: 26,
    });
  const user = userEvent.setup();
  render(<Workspace />);
  await screen.findByRole("option", { name: /lecture confort/i });
  await user.selectOptions(
    screen.getByLabelText(/profil d’adaptation/i),
    profile.id,
  );
  await user.click(screen.getByRole("button", { name: /modifier le profil/i }));
  const name = screen.getByLabelText(/nom du profil/i) as HTMLInputElement;
  expect(name.value).toBe(profile.name);
  await user.clear(name);
  await user.type(name, "Lecture confort 26");
  const size = screen.getByLabelText(/taille de police/i);
  await user.clear(size);
  await user.type(size, "26");
  const save = screen.getByRole("button", { name: /enregistrer le profil/i });
  await user.click(save);
  expect(await screen.findByText("Le serveur est indisponible.")).toBeTruthy();
  expect(name.value).toBe("Lecture confort 26");
  await user.click(save);
  expect(
    await screen.findByRole("option", { name: /lecture confort 26/i }),
  ).toBeTruthy();
  expect(api.updateProfile).toHaveBeenLastCalledWith(
    profile.id,
    expect.objectContaining({ name: "Lecture confort 26", font_size: 26 }),
  );
});

it("applies temporary settings to the job without saving the profile", async () => {
  vi.mocked(api.listProfiles).mockResolvedValue([
    { ...profile, uppercase: true, letter_spacing: 3 },
  ]);
  vi.mocked(api.createJob).mockResolvedValue(queued);
  vi.mocked(api.fetchJob).mockResolvedValue(queued);
  const user = userEvent.setup();
  render(<Workspace />);
  await screen.findByRole("option", { name: /lecture confort/i });
  await user.selectOptions(
    screen.getByLabelText(/profil d’adaptation/i),
    profile.id,
  );
  await user.click(
    screen.getByRole("button", { name: /ajuster pour ce document/i }),
  );
  expect(
    screen.queryByRole("group", { name: /identité du profil/i }),
  ).toBeNull();
  expect(
    screen.getByRole("region", { name: /aperçu de lisibilité/i }),
  ).toBeTruthy();
  const size = screen.getByLabelText(/taille de police/i);
  await user.clear(size);
  await user.type(size, "24");
  await user.click(screen.getByLabelText(/mettre en gras/i));
  expect(screen.getByText("Affiner la présentation")).toBeTruthy();
  expect(
    (
      screen.getByRole("radio", {
        name: "3 pt",
      }) as HTMLInputElement
    ).checked,
  ).toBe(true);
  await user.click(screen.getByRole("radio", { name: "0 pt" }));
  await user.click(screen.getByRole("radio", { name: /Double A5/ }));
  await user.click(screen.getByRole("radio", { name: "3" }));
  await user.click(screen.getByLabelText("Adapter les tableaux à la largeur"));
  await user.selectOptions(screen.getByLabelText("Contour des tableaux"), "2");
  await user.click(screen.getByLabelText(/afficher en capitales/i));
  await user.click(screen.getByLabelText(/texte en nuances de gris/i));
  await user.selectOptions(screen.getByLabelText("Gras d’origine"), "box");
  await user.click(
    screen.getByRole("button", { name: /appliquer à ce document/i }),
  );
  expect(screen.getByText(/réglages ponctuels appliqués/i)).toBeTruthy();
  expect(screen.getByText(/luciole · 24 pt/i)).toBeTruthy();
  const file = new File(["sample"], "manuel.docx");
  await user.upload(screen.getByLabelText(/choisir un fichier/i), file);
  await user.click(
    screen.getByRole("button", { name: /lancer l’adaptation/i }),
  );
  expect(api.createJob).toHaveBeenCalledWith(
    expect.objectContaining({
      profileId: profile.id,
      file,
      overrides: {
        font_size: 24,
        bold: false,
        uppercase: false,
        letter_spacing: 0,
        page_layout: "double_a5",
        max_exercises_per_page: 3,
        fit_tables: true,
        table_border_width: 2,
        grayscale: true,
        box_source_bold: true,
        source_bold_emphasis: "box",
      },
    }),
  );
  expect(api.updateProfile).not.toHaveBeenCalled();
});

it("restores the saved settings before sending a job", async () => {
  const user = userEvent.setup();
  render(<Workspace />);
  await screen.findByRole("option", { name: /lecture confort/i });
  await user.selectOptions(
    screen.getByLabelText(/profil d’adaptation/i),
    profile.id,
  );
  await user.click(
    screen.getByRole("button", { name: /ajuster pour ce document/i }),
  );
  const size = screen.getByLabelText(/taille de police/i);
  await user.clear(size);
  await user.type(size, "24");
  await user.click(
    screen.getByRole("button", { name: /appliquer à ce document/i }),
  );
  await user.click(
    screen.getByRole("button", { name: /revenir au profil enregistré/i }),
  );
  expect(screen.getByText(/luciole · 22 pt/i)).toBeTruthy();
  expect(screen.queryByText(/réglages ponctuels appliqués/i)).toBeNull();
});
it("reviews a completed PDF next to the source and validates a correction", async () => {
  sessionStorage.setItem("pep45-active-job", "job-1");
  vi.mocked(api.fetchJob).mockResolvedValue({
    ...queued,
    status: "succeeded",
    review_available: true,
    result_url: "/adaptations/jobs/job-1/result",
  });
  const page = {
    revision: "abc",
    pages: [2],
    validated: [],
    number: 2,
    alerts: ["Vérifier la figure."],
    blocks: [{ index: 0, text: "Calcule." }],
    preview: false,
  };
  const fetcher = vi
    .fn()
    .mockResolvedValueOnce(new Response(JSON.stringify(page)))
    .mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          ...page,
          validated: [2],
          blocks: [{ index: 0, text: "Observe." }],
        }),
      ),
    );
  vi.stubGlobal("fetch", fetcher);
  try {
    const user = userEvent.setup();
    render(<Workspace />);
    await user.click(screen.getByRole("link", { name: /^suivi$/i }));
    await user.click(await screen.findByRole("button", { name: "Relire" }));
    expect(await screen.findByText("Vérifier la figure.")).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Corriger" }));
    const area = screen.getByDisplayValue("Calcule.");
    await user.clear(area);
    await user.type(area, "Observe.");
    await user.click(
      screen.getByRole("button", { name: "Valider cette page" }),
    );
    expect(await screen.findByText("Adaptation validée")).toBeTruthy();
    expect(JSON.parse(fetcher.mock.calls[1][1].body).edits).toEqual({
      "0": "Observe.",
    });
  } finally {
    vi.unstubAllGlobals();
  }
});

it("loads a different document when its editor address changes", async () => {
  window.history.replaceState(null, "", "#editeur/first");
  vi.mocked(api.fetchJob).mockImplementation(async (id) => ({
    ...queued,
    id,
    status: "succeeded",
    review_available: true,
  }));
  vi.stubGlobal(
    "fetch",
    vi.fn().mockImplementation(
      async () =>
        new Response(
          JSON.stringify({
            revision: "1",
            pages: [2],
            validated: [],
            number: 2,
            alerts: [],
            blocks: [],
            preview: 0,
          }),
        ),
    ),
  );
  try {
    render(<Workspace />);
    await waitFor(() =>
      expect(api.fetchJob).toHaveBeenCalledWith("first", expect.anything()),
    );
    window.location.hash = "editeur/second";
    await waitFor(() =>
      expect(api.fetchJob).toHaveBeenCalledWith("second", expect.anything()),
    );
  } finally {
    vi.unstubAllGlobals();
  }
});
