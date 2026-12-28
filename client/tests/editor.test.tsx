import {
  cleanup,
  render,
  screen,
  fireEvent,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ReviewEditor } from "../src/review/ReviewEditor";
import * as api from "../src/api";
vi.mock("../src/api", async (original) => ({
  ...(await original<typeof api>()),
  getReview: vi.fn(),
  saveReview: vi.fn(),
  applyReviewSettings: vi.fn(),
  listFonts: vi.fn().mockResolvedValue([{ family: "Arial", installed: true }]),
}));
afterEach(cleanup);
it("opens both documents immediately and restores a collapsed pane", async () => {
  vi.mocked(api.getReview).mockResolvedValue({
    revision: "1",
    number: 1,
    label: "124",
    pages: [1],
    validated: [],
    blocks: [{ index: 0, role: "instruction", text: "Calcule." }],
    alerts: [],
    preview: 2,
    warning: "",
    output_pages: [1, 2],
  });
  const job = {
    id: "j",
    status: "succeeded",
    source_format: "pdf",
    selected_pages: [1],
    attempts: 1,
  } as api.AdaptationJob;
  render(<ReviewEditor job={job} onUpdate={() => {}} onClose={() => {}} />);
  expect(
    await screen.findByRole("img", { name: "Adaptation, page 1" }),
  ).toBeTruthy();
  expect(screen.getByRole("img", { name: "Original, page 1" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Masquer l’original" }));
  expect(screen.queryByRole("img", { name: "Original, page 1" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Afficher l’original" }));
  expect(screen.getByRole("img", { name: "Original, page 1" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Corriger" }));
  fireEvent.change(screen.getByDisplayValue("Calcule."), {
    target: { value: "Observe." },
  });
  vi.mocked(api.saveReview).mockResolvedValue({
    ...(await vi.mocked(api.getReview).mock.results[0].value),
    revision: "2",
  });
  fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
  await waitFor(() =>
    expect(api.saveReview).toHaveBeenCalledWith(
      job.id,
      expect.anything(),
      { 0: "Observe." },
      false,
    ),
  );
});

it("validates and moves forward without saving an old revision twice", async () => {
  const first = {
    revision: "first",
    number: 1,
    label: null,
    pages: [1, 2],
    validated: [],
    blocks: [{ index: 0, role: "instruction", text: "Lis." }],
    alerts: [],
    preview: 2,
    warning: "",
    output_pages: [1],
  };
  vi.mocked(api.getReview)
    .mockResolvedValueOnce(first)
    .mockResolvedValueOnce({ ...first, number: 2, revision: "next" });
  vi.mocked(api.saveReview)
    .mockClear()
    .mockResolvedValue({ ...first, revision: "saved", validated: [1] });
  const job = {
    id: "j",
    status: "succeeded",
    source_format: "pdf",
    selected_pages: [1, 2],
    attempts: 1,
  } as api.AdaptationJob;
  render(<ReviewEditor job={job} onUpdate={() => {}} onClose={() => {}} />);
  await screen.findByRole("img", { name: "Adaptation, page 1" });
  fireEvent.click(screen.getByRole("button", { name: "Corriger" }));
  fireEvent.change(screen.getByDisplayValue("Lis."), {
    target: { value: "Observe." },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Valider et continuer →" }),
  );
  await screen.findByRole("img", { name: "Original, page 2" });
  expect(api.saveReview).toHaveBeenCalledTimes(1);
  expect(api.saveReview).toHaveBeenCalledWith(
    "j",
    first,
    { 0: "Observe." },
    true,
  );
});

it("saves text with Control S while remaining in the editor", async () => {
  const page = {
    revision: "1",
    number: 1,
    label: null,
    pages: [1],
    validated: [],
    blocks: [{ index: 0, role: "instruction", text: "Lis." }],
    alerts: [],
    preview: 1,
    warning: "",
    output_pages: [1],
  };
  vi.mocked(api.getReview).mockResolvedValue(page);
  vi.mocked(api.saveReview)
    .mockClear()
    .mockResolvedValue({ ...page, revision: "2" });
  render(
    <ReviewEditor
      job={{ id: "j", selected_pages: [1] } as api.AdaptationJob}
      onUpdate={() => {}}
      onClose={() => {}}
    />,
  );
  await screen.findByRole("img", { name: "Adaptation, page 1" });
  fireEvent.click(screen.getByRole("button", { name: "Corriger" }));
  fireEvent.change(screen.getByDisplayValue("Lis."), {
    target: { value: "Observe." },
  });
  fireEvent.keyDown(window, { key: "s", ctrlKey: true });
  await waitFor(() =>
    expect(api.saveReview).toHaveBeenCalledWith(
      "j",
      page,
      { 0: "Observe." },
      false,
    ),
  );
});

it("selects a source page and one of its adapted sheets from the sidebar", async () => {
  const first: api.ReviewPage = {
    revision: "first",
    number: 1,
    label: "124",
    pages: [1, 2],
    validated: [1],
    blocks: [],
    alerts: [],
    preview: 3,
    warning: "",
    output_pages: [1],
  };
  vi.mocked(api.getReview).mockResolvedValue(first);
  render(
    <ReviewEditor
      job={{ id: "j", selected_pages: [1, 2] } as api.AdaptationJob}
      onUpdate={() => {}}
      onClose={() => {}}
    />,
  );
  await screen.findByRole("img", { name: "Adaptation, page 1" });
  const sidebar = screen.getByRole("navigation", {
    name: "Pages de l’adaptation",
  });
  expect(sidebar.parentElement?.querySelector(".editor-surface")).toBeTruthy();
  expect(
    document.querySelector('.editor-toolbar [aria-controls="editor-pages"]'),
  ).toBeNull();
  vi.mocked(api.getReview).mockResolvedValue({
    ...first,
    number: 2,
    output_pages: [2, 3],
  });
  fireEvent.click(
    screen.getByRole("button", { name: /ouvrir la page source 2/i }),
  );
  await screen.findByRole("img", { name: "Original, page 2" });
  fireEvent.click(screen.getByRole("button", { name: "Feuille adaptée 3" }));
  expect(screen.getByRole("img", { name: "Adaptation, page 3" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Replier les pages" }));
  expect(
    screen.queryByRole("navigation", { name: "Pages de l’adaptation" }),
  ).toBeNull();
  const expand = screen.getByRole("button", { name: "Afficher les pages" });
  expect(expand.closest(".editor-workspace")).toBeTruthy();
  fireEvent.click(expand);
  expect(
    screen.getByRole("navigation", { name: "Pages de l’adaptation" }),
  ).toBeTruthy();
});

it("applies document settings and reopens the same source page", async () => {
  const page: api.ReviewPage = {
    revision: "first",
    number: 2,
    label: null,
    pages: [2],
    validated: [],
    blocks: [],
    alerts: [],
    preview: 1,
    warning: "",
    output_pages: [1],
    profile_name: "Profil de recette",
    settings: {
      font: "Arial",
      font_size: 20,
      line_spacing: 1.5,
      bold: false,
      uppercase: false,
      letter_spacing: null,
      grayscale: false,
      preserve_script: false,
      box_source_bold: false,
      heading_font_size: null,
      black_title_banner: false,
      simplify_instructions: false,
    },
  };
  vi.mocked(api.getReview).mockResolvedValue(page);
  vi.mocked(api.applyReviewSettings).mockResolvedValue({
    ...page,
    revision: "second",
    settings: { ...page.settings!, font_size: 24 },
  });
  render(
    <ReviewEditor
      job={{ id: "j", selected_pages: [2] } as api.AdaptationJob}
      onUpdate={() => {}}
      onClose={() => {}}
    />,
  );
  await screen.findByRole("img", { name: "Original, page 2" });
  fireEvent.click(screen.getByRole("button", { name: "Paramètres" }));
  expect(await screen.findByText("Profil de recette")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Taille de police (pt)"), {
    target: { value: "24" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Appliquer et régénérer" }),
  );
  await screen.findByRole("img", { name: "Original, page 2" });
  expect(api.applyReviewSettings).toHaveBeenCalledWith(
    "j",
    page,
    expect.objectContaining({ font_size: 24 }),
  );
});
