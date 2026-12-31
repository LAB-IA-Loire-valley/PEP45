import {
  cleanup,
  render,
  screen,
  fireEvent,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ProfilesView } from "../src/profiles/ProfilesView";
import * as api from "../src/api";
vi.mock("../src/api", async (original) => ({
  ...(await original<typeof api>()),
  searchProfiles: vi.fn(),
  deleteProfile: vi.fn(),
}));
Object.assign(HTMLDialogElement.prototype, {
  showModal(this: HTMLDialogElement) {
    this.open = true;
  },
  close(this: HTMLDialogElement) {
    this.open = false;
  },
});
const profile = {
  id: "p1",
  name: "Lecture",
  author: "Camille",
  font: "Arial",
  font_size: 18,
  line_spacing: 1.5,
  bold: false,
} as api.Profile;
beforeEach(() => vi.resetAllMocks());
afterEach(cleanup);
it("loads another server page without dropping the first page", async () => {
  vi.mocked(api.searchProfiles)
    .mockResolvedValueOnce({ items: [profile], next_cursor: "next" })
    .mockResolvedValueOnce({
      items: [{ ...profile, id: "p2", name: "Autre" }],
      next_cursor: null,
    });
  render(
    <ProfilesView onEdit={() => {}} onUse={() => {}} onDeleted={() => {}} />,
  );
  await screen.findByText("Lecture");
  fireEvent.click(screen.getByRole("button", { name: "Afficher la suite" }));
  expect(await screen.findByText("Autre")).toBeTruthy();
  expect(screen.getByText("Lecture")).toBeTruthy();
  expect(api.searchProfiles).toHaveBeenLastCalledWith(
    "",
    "next",
    expect.anything(),
  );
});
it("confirms deletion before calling the API and removes the card after success", async () => {
  vi.mocked(api.searchProfiles).mockResolvedValue({
    items: [profile],
    next_cursor: null,
  });
  vi.mocked(api.deleteProfile).mockResolvedValue(undefined);
  const deleted = vi.fn();
  render(
    <ProfilesView onEdit={() => {}} onUse={() => {}} onDeleted={deleted} />,
  );
  await screen.findByText("Lecture");
  fireEvent.click(
    screen.getByRole("button", { name: "Supprimer le profil Lecture" }),
  );
  expect(api.deleteProfile).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Supprimer ce profil" }));
  await waitFor(() => expect(deleted).toHaveBeenCalledWith("p1"));
  expect(screen.queryByRole("heading", { name: "Lecture" })).toBeNull();
});
it("discards an old search response and sends every new query", async () => {
  let resolve: (result: api.PageResult<api.Profile>) => void = () => {};
  vi.mocked(api.searchProfiles).mockImplementation((q) =>
    q === "a"
      ? new Promise((r) => (resolve = r))
      : Promise.resolve({
          items: q === "ab" ? [{ ...profile, name: "Résultat ab" }] : [],
          next_cursor: null,
        }),
  );
  render(
    <ProfilesView onEdit={() => {}} onUse={() => {}} onDeleted={() => {}} />,
  );
  const search = screen.getByRole("searchbox");
  fireEvent.change(search, { target: { value: "a" } });
  fireEvent.change(search, { target: { value: "ab" } });
  await screen.findByText("Résultat ab");
  resolve({
    items: [{ ...profile, name: "Ancien résultat" }],
    next_cursor: null,
  });
  await waitFor(() => expect(screen.queryByText("Ancien résultat")).toBeNull());
  expect(api.searchProfiles).toHaveBeenCalledWith("a", null, expect.anything());
  expect(api.searchProfiles).toHaveBeenCalledWith(
    "ab",
    null,
    expect.anything(),
  );
});
