// The empty Discover list in mock mode: the shape and (for the reasons a mock can reach) the words of
// services/agora/modules/matching/emptystate.py.
import type { EmptyStateStep, MatchEmptyState } from "../matching";

export function mockEmptyState(lang: "en" | "fr", more: boolean, skipped: number): MatchEmptyState {
  const fr = lang === "fr";
  const step = (kind: string, label: string, hint = "", path: string | null = null): EmptyStateStep => ({ kind, label, hint, path });
  const base = { new_fit: { enabled: false }, facts: [] };
  if (more) {
    return { ...base, reason: "more_people", title: fr ? "C’était la dernière carte ici" : "That was the last card here",
      text: fr ? "Il reste des personnes à découvrir." : "There are more people to look at.",
      steps: [step("show_more", fr ? "Voir plus de personnes" : "Show more people")] };
  }
  const back: EmptyStateStep = { ...step("undo_skips", fr ? "Faire revenir les personnes passées" : "Bring back the people you skipped",
    fr ? "Celles qui peuvent encore être suggérées reviennent dans votre liste. Elles n’en sont jamais informées."
      : "Those who can still be suggested return to your list. They are never told."), count: skipped };
  return {
    ...base, reason: "few_members", title: fr ? "Agora est encore petit" : "Agora is still small",
    text: fr ? "Il n’y a pas encore beaucoup de membres ici, et personne d’autre à vous suggérer pour le moment. La liste se remplit à mesure que des personnes s’inscrivent."
      : "There are not many members here yet, and nobody else to suggest to you right now. The list fills up as people join.",
    facts: skipped ? [{ kind: "skipped", count: skipped, text: fr ? `Vous avez passé ${skipped} ${skipped === 1 ? "personne" : "personnes"} au cours des 90 derniers jours.`
      : `You skipped ${skipped} ${skipped === 1 ? "person" : "people"} in the last 90 days.` }] : [],
    steps: [
      { ...step("complete_profile", fr ? "Compléter votre profil" : "Complete your profile", fr ? "Il manque encore : vos articles." : "Still missing: your papers.", "/settings/papers"),
        parts: [{ key: "works", label: fr ? "vos articles" : "your papers", path: "/settings/papers" }] },
      ...(skipped ? [back] : []),
      step("communities", fr ? "Voir les communautés" : "Look at the communities", fr ? "Rejoignez celles qui sont proches de votre domaine." : "Join the ones close to your field.", "/questions/communities"),
      step("questions", fr ? "Lire les questions ouvertes" : "Read the open questions", fr ? "Répondez à une question ou posez la vôtre." : "Answer one, or ask your own.", "/questions"),
      step("check_again", fr ? "Vérifier de nouveau" : "Check again"),
    ],
  };
}
