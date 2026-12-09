import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import * as api from "../src/api";
import { Workspace } from "../src/Workspace";

vi.mock("../src/api", async (importOriginal) => ({
  ...(await importOriginal<typeof api>()),
  listProfiles: vi.fn(),
  createJob: vi.fn(),
  fetchJob: vi.fn(),
  previewPdf: vi.fn(),
}));

const profile = {
  id: "profile-1",
  name: "Lecture confort",
  author: "Camille Dupont",
  font: "Luciole",
  font_size: 22,
  line_spacing: 1.5,
  bold: true,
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
  vi.resetAllMocks();
  sessionStorage.clear();
  vi.mocked(api.listProfiles).mockResolvedValue([profile]);
});
afterEach(cleanup);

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
  await user.selectOptions(select, "ancien");
  expect(screen.getByText("Auteur non renseigné")).toBeTruthy();
});

it("prepares a PDF and offers the Word download after successful processing", async () => {
  vi.mocked(api.previewPdf).mockResolvedValue({
    page_count: 7,
    page: 1,
    text: null,
    limitation: "La page 1 nécessite un OCR local.",
  });
  vi.mocked(api.createJob).mockResolvedValue(queued);
  vi.mocked(api.fetchJob).mockResolvedValue({
    ...queued,
    status: "succeeded",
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
  await user.upload(screen.getByLabelText(/choisir un fichier/i), file);
  await user.click(screen.getByRole("button", { name: /aperçu du pdf/i }));
  expect(await screen.findByText(/nécessite un OCR local/i)).toBeTruthy();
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
  expect(
    (
      await screen.findByRole("link", { name: /télécharger le word/i })
    ).getAttribute("href"),
  ).toBe("/api/adaptations/jobs/job-1/result");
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
  expect(await screen.findByText("Le serveur est indisponible.")).toBeTruthy();
  await user.click(screen.getByRole("button", { name: /réessayer le suivi/i }));
  expect(await screen.findByText("L’OCR local est indisponible.")).toBeTruthy();
  await user.click(
    screen.getByRole("button", { name: /nouvelle adaptation/i }),
  );
  await waitFor(() =>
    expect(sessionStorage.getItem("pep45-active-job")).toBeNull(),
  );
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
