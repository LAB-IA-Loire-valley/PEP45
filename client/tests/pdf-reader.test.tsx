import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { PdfReader, type RenderPage } from "../src/components/PdfReader";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("shows page numbers, loads the visible pages and cancels rendering off screen", async () => {
  let visible: IntersectionObserverCallback;
  const disconnect = vi.fn();
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      constructor(callback: IntersectionObserverCallback) {
        visible = callback;
      }
      observe() {}
      disconnect = disconnect;
    },
  );
  const renderPage = vi.fn<RenderPage>(async () => {});
  const { unmount } = render(
    <PdfReader pageCount={3} renderPage={renderPage} />,
  );
  const reader = screen.getByRole("region", { name: "Aperçu du PDF" });
  expect(reader.tabIndex).toBe(0);
  expect(screen.getByText("3 pages")).toBeTruthy();
  const page = screen.getByRole("img", { name: "Page 2" });
  expect(renderPage).not.toHaveBeenCalled();
  function show(isIntersecting: boolean) {
    const box = page.getBoundingClientRect();
    visible(
      [
        {
          target: page,
          isIntersecting,
          time: 0,
          rootBounds: box,
          boundingClientRect: box,
          intersectionRatio: isIntersecting ? 1 : 0,
          intersectionRect: box,
        },
      ],
      {} as IntersectionObserver,
    );
  }
  show(true);
  await waitFor(() =>
    expect(renderPage).toHaveBeenCalledWith(2, page, expect.any(AbortSignal)),
  );
  show(false);
  expect(renderPage.mock.calls[0][2].aborted).toBe(true);
  unmount();
  expect(disconnect).toHaveBeenCalled();
});
