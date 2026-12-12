// Review C-low: member picture object URLs were never revoked; unused ones beyond PHOTO_KEEP are now dropped.
import { afterEach, expect, it, vi } from "vitest";
import { render, act } from "@testing-library/react";
import { avatars } from "@/lib/api/avatars";
import { PHOTO_KEEP, clearPhotoUrls, usePhotoUrlState } from "@/lib/members";

function Pic({ url }: { url: string }) {
  const src = usePhotoUrlState(url);
  return <span data-src={src ?? ""} />;
}

const real = { createObjectURL: URL.createObjectURL, revokeObjectURL: URL.revokeObjectURL };
afterEach(() => { clearPhotoUrls(); vi.restoreAllMocks(); Object.assign(URL, real); });

it("revokes the object URLs of pictures no screen shows once more than PHOTO_KEEP are cached", async () => {
  let n = 0;
  vi.spyOn(avatars, "photoBlob").mockImplementation(async () => new Blob(["x"]));
  const create = vi.fn(() => `blob:p${n++}`);
  const revoke = vi.fn();
  Object.assign(URL, { createObjectURL: create, revokeObjectURL: revoke });
  const shown = render(<Pic url="/u/keep" />);
  await act(async () => {});
  for (let i = 0; i < PHOTO_KEEP + 5; i++) {
    const r = render(<Pic url={`/u/${i}`} />);
    await act(async () => {});
    r.unmount();
  }
  await act(async () => {});
  expect(revoke).toHaveBeenCalledTimes(6);  // PHOTO_KEEP + 6 cached (one on screen): the 6 oldest unused go
  expect(revoke).not.toHaveBeenCalledWith("blob:p0");  // the picture still on screen
  shown.unmount();
});
