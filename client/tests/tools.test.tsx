import { ChoiceTiles } from "../src/components/ChoiceTiles";
import { useState } from "react";
import { cleanup, render, screen, fireEvent } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FontPicker } from "../src/profiles/FontPicker";
import { ProcessingAnimation } from "../src/jobs/ProcessingAnimation";
afterEach(cleanup);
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
it("announces the actual processing stage and source page", () => {
  render(<ProcessingAnimation progress={{ stage: "vision", page: 4 }} />);
  expect(screen.getByRole("status").textContent).toContain(
    "Analyse des images",
  );
  expect(screen.getByText("Page source 4")).toBeTruthy();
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
