import { ChoiceTiles } from "../src/components/ChoiceTiles";
import { useState } from "react";
import {
  act,
  cleanup,
  render,
  screen,
  fireEvent,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FontPicker } from "../src/profiles/FontPicker";
import { DownloadMenu } from "../src/components/DownloadMenu";
import { ProcessingAnimation } from "../src/jobs/ProcessingAnimation";
afterEach(cleanup);
it("uses the supplied download name for a DTBook archive", async () => {
  const click = vi
    .spyOn(HTMLAnchorElement.prototype, "click")
    .mockImplementation(() => {});
  const create = vi.fn(() => "blob:test");
  vi.stubGlobal("URL", { createObjectURL: create, revokeObjectURL: vi.fn() });
  vi.stubGlobal(
    "fetch",
    vi.fn(
      async () =>
        new Response("archive", {
          headers: {
            "Content-Disposition":
              "attachment; filename*=utf-8''Le%C3%A7on%201.zip",
            "Content-Type": "application/zip",
          },
        }),
    ),
  );
  try {
    render(
      <DownloadMenu
        job={{
          id: "job",
          status: "succeeded",
          source_format: "pdf",
          selected_pages: null,
          result_url: "/result",
          error: null,
          attempts: 1,
          isbn_ean: null,
        }}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Télécharger" }));
    fireEvent.click(screen.getByRole("link", { name: "XML" }));
    await screen.findByRole("button", { name: "Télécharger" });
    const anchor = click.mock.instances[0];
    expect(anchor).toBeInstanceOf(HTMLAnchorElement);
    expect((anchor as HTMLAnchorElement).download).toBe("Leçon 1.zip");
  } finally {
    click.mockRestore();
    vi.unstubAllGlobals();
  }
});
it("keeps the approved PDF and the draft available within the same format", () => {
  render(
    <DownloadMenu
      job={{
        id: "job",
        status: "succeeded",
        source_format: "pdf",
        selected_pages: null,
        result_url: "/result",
        error: null,
        attempts: 1,
        isbn_ean: null,
        validated: false,
        pdf_available: true,
        final_pdf_available: true,
      }}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "Télécharger" }));
  expect(
    screen.getByRole("link", { name: /PDF.*Validé/ }).getAttribute("href"),
  ).toContain("final=true");
  expect(
    screen
      .getByRole("link", { name: /version en cours/i })
      .getAttribute("href"),
  ).toMatch(/format=pdf$/);
});
it("filters fonts and selects a family with the keyboard", () => {
  const change = vi.fn();
  function Picker() {
    const [value, setValue] = useState("Arial");
    return (
      <FontPicker
        value={value}
        onChange={(v) => {
          setValue(v);
          change(v);
        }}
        fonts={[
          { family: "Arial", installed: true },
          { family: "DejaVu Sans", installed: true },
        ]}
      />
    );
  }
  render(<Picker />);
  expect(
    screen.getAllByRole("radio").map((radio) => radio.getAttribute("value")),
  ).toEqual(["Verdana", "Luciole", "Arial"]);
  expect(screen.queryByText("DejaVu Sans")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /autre police/i }));
  const input = screen.getByRole("combobox", { name: /autres polices/i });
  fireEvent.change(input, { target: { value: "Dej" } });
  expect(screen.getByRole("option", { name: "DejaVu Sans" })).toBeTruthy();
  expect(screen.queryByRole("option", { name: "Arial" })).toBeNull();
  fireEvent.keyDown(input, { key: "ArrowDown" });
  fireEvent.keyDown(input, { key: "Enter" });
  expect(change).toHaveBeenLastCalledWith("DejaVu Sans");
  expect(
    screen.getByRole("button", { name: /autre police.*DejaVu Sans/i }),
  ).toBeTruthy();
});
it("announces the actual processing stage and frames the four corners of the source page", () => {
  const { container } = render(
    <ProcessingAnimation jobId="job" progress={{ stage: "vision", page: 4 }} />,
  );
  expect(container.querySelectorAll(".vision-corner")).toHaveLength(4);
  expect(
    container.querySelector(".processing-thumbnail")?.getAttribute("src"),
  ).toContain("page=4");
  expect(screen.getByRole("status").textContent).toContain(
    "Analyse des images",
  );
  expect(screen.getByText("Page source 4")).toBeTruthy();
});

it("keeps the elapsed time and counts selected pages independently of their source numbers", () => {
  vi.useFakeTimers();
  try {
    vi.setSystemTime(3700000);
    const progress = {
      stage: "vision",
      page: 10,
      completed_pages: 1,
      total_pages: 2,
      started_at: 100,
      server_time: 234,
    };
    const { rerender } = render(<ProcessingAnimation progress={progress} />);
    expect(screen.getByText("Page source 10")).toBeTruthy();
    expect(screen.getByText("1 page traitée sur 2")).toBeTruthy();
    expect(screen.getByText("1 restante")).toBeTruthy();
    expect(screen.getByText("02 min 14 s écoulées")).toBeTruthy();
    expect(screen.getByRole("progressbar").getAttribute("value")).toBe("1");
    act(() => vi.advanceTimersByTime(1000));
    rerender(
      <ProcessingAnimation
        progress={{
          ...progress,
          page: null,
          stage: "preview",
          completed_pages: 2,
        }}
      />,
    );
    expect(screen.getByText("02 min 15 s écoulées")).toBeTruthy();
    expect(screen.getByText("2 pages traitées sur 2")).toBeTruthy();
    expect(screen.queryByText("Page source 10")).toBeNull();
    expect(screen.getByRole("status").textContent).toContain(
      "Vérification du rendu PDF",
    );
  } finally {
    vi.useRealTimers();
  }
});

it("selects a visible spacing choice and submits its value", () => {
  function Choices() {
    const [value, setValue] = useState("1.5");
    return (
      <form data-testid="choices">
        <ChoiceTiles
          label="Interligne"
          name="line_spacing"
          value={value}
          onChange={setValue}
          options={[
            { value: "1", label: "Simple" },
            { value: "1.5", label: "Aéré" },
            { value: "2", label: "Double" },
          ]}
        />
      </form>
    );
  }
  render(<Choices />);
  fireEvent.click(screen.getByRole("radio", { name: "Double" }));
  expect(
    new FormData(screen.getByTestId("choices") as HTMLFormElement).get(
      "line_spacing",
    ),
  ).toBe("2");
});
