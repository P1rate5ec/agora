/** Rooms the app opens for one conversation or one paper. They are groups to the server, but nobody lists data, watches
 * drafts or asks teammates "for" them, so the pickers that ask "for which group?" leave them out. */
const SIDE_ROOMS = new Set(["discuss", "datafinder_conversation", "interview", "paper_room", "ai_room"]);

export const ownGroups = <T extends { kind: string }>(all: readonly T[]): T[] => all.filter((g) => !SIDE_ROOMS.has(g.kind));
