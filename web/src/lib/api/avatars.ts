// Matches services/agora/modules/avatars/router.py: Reddit-style avatar builder and an optional uploaded picture.
import { authedFetch, http, isMock, upload } from "./http";
import { mockPhoto } from "./mock/avatars";

export type AvatarSpec = Record<string, string>;
export interface AvatarOption {
  id: string;
  label: string;
  color?: string;
  min_step?: number;
  locked: boolean;
}
export interface AvatarSlot {
  id: string;
  label: string;
  options: AvatarOption[];
}
export interface AvatarCatalogue {
  slots: AvatarSlot[];
  default: AvatarSpec;
}
/** What another member sees. `photo_url` needs the Agora token: load it with `avatars.photoBlob`. */
export interface PublicAvatar {
  user_id: string;
  mode: "photo" | "builder";
  spec: AvatarSpec;
  photo_url: string | null;
}
export interface MyAvatar {
  user_id: string;
  mode: "photo" | "builder";
  spec: AvatarSpec;
  has_photo: boolean;
  photo_url: string | null;
  photo_removed_reason: string | null;
  step: number;
}

export const avatars = {
  catalogue: () => http.get<AvatarCatalogue>("/avatars/catalogue"),
  me: () => http.get<MyAvatar>("/avatars/me"),
  saveBuilder: (spec: AvatarSpec, use = true) => http.put<MyAvatar>("/avatars/me/builder", { spec, use }),
  setMode: (mode: "photo" | "builder") => http.put<MyAvatar>("/avatars/me/mode", { mode }),
  uploadPhoto: (file: File | Blob, onProgress?: (f: number) => void) => {
    const form = new FormData();
    form.append("file", file);
    return upload<MyAvatar>("/avatars/me/photo", form, onProgress);
  },
  deletePhoto: () => http.del<MyAvatar>("/avatars/me/photo"),
  batch: (ids: string[]) => http.get<{ items: Record<string, PublicAvatar | null> }>("/avatars/batch", { ids: ids.join(",") }),
  /** The picture as a blob (the route needs the Agora token, so a plain <img src> cannot load it). */
  photoBlob: async (url: string): Promise<Blob> => {
    if (isMock()) {
      const b = mockPhoto();
      if (!b) throw new Error("picture unavailable");
      return b;
    }
    const res = await authedFetch("GET", url.replace(/^\/v1/, ""));
    if (!res.ok) throw new Error("picture unavailable");
    return res.blob();
  },
};
