import { afterEach, describe, expect, it, vi } from "vitest";

import { createJob, fetchJob, listProfiles, previewPdf } from "../src/api";

afterEach(() => vi.unstubAllGlobals());

describe("client API", () => {
  it("uses the local proxy for profiles and job tracking", async () => {
    const fetch = vi.fn(async (_url: string, _init?: RequestInit) =>
      Response.json([]),
    );
    vi.stubGlobal("fetch", fetch);
    await listProfiles();
    await fetchJob("job-1");
    expect(fetch.mock.calls.map((call) => call[0])).toEqual([
      "/api/profiles",
      "/api/adaptations/jobs/job-1",
    ]);
  });

  it("submits a multipart form with only provided fields", async () => {
    const fetch = vi.fn(async (_url: string, _init?: RequestInit) =>
      Response.json({ id: "job-1" }, { status: 202 }),
    );
    vi.stubGlobal("fetch", fetch);
    const file = new File(["sample"], "manuel.pdf");
    await createJob({
      profileId: "profile-1",
      file,
      pages: "2,5-7",
      isbnEan: "",
    });
    const data = fetch.mock.calls[0][1]?.body as FormData;
    expect(data.get("profile_id")).toBe("profile-1");
    expect(data.get("document")).toBe(file);
    expect(data.get("pages")).toBe("2,5-7");
    expect(data.has("isbn_ean")).toBe(false);
  });

  it("shows a clear message when the server rejects an upload", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        Response.json(
          { detail: "Le fichier dépasse la taille maximale." },
          { status: 413 },
        ),
      ),
    );
    await expect(previewPdf(new File([], "extrait.pdf"))).rejects.toThrow(
      "Le fichier dépasse la taille maximale.",
    );
  });
});
