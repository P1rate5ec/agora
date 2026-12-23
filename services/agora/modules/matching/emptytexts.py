"""The words of the empty Discover list (emptystate.py), English and Canadian French. One place for web and phone.

Every sentence must be true whenever its code is sent, and none may say how few people there are, or that somebody in
particular is or is not here ("fewer than five" covers nobody too)."""
from __future__ import annotations

LANGS = ("en", "fr")

# reason -> (title, text)
REASONS: dict[str, dict[str, tuple[str, str]]] = {
    "en": {
        "profile_hidden": ("Your profile is hidden from matching",
                           ("Every research part of your profile is set to private, so Agora has nothing to match on and "
                           "does not suggest you to others.")),
        "profile_thin": ("Tell us a little about your work",
                         "Suggestions are based on what your profile says, and yours does not say enough yet."),
        "more_people": ("That was the last card here", "There are more people to look at."),
        "few_members": ("Agora is still small",
                        ("There are not many members here yet, and nobody else to suggest to you right now. The list fills up as "
                        "people join.")),
        "all_seen": ("You have been through everyone who fits for now",
                     ("People you saved, skipped or are already in contact with are not suggested again. New suggestions "
                     "come as people join and profiles change.")),
        "no_fit": ("Nobody to suggest right now",
                   "New suggestions come as people join and profiles change."),
    },
    "fr": {
        "profile_hidden": ("Votre profil n’est pas utilisé pour les suggestions",
                           ("Toutes les parties de recherche de votre profil sont privées : Agora n’a rien à comparer et ne vous "
                           "suggère pas aux autres.")),
        "profile_thin": ("Parlez-nous un peu de vos travaux",
                         "Les suggestions reposent sur votre profil, et le vôtre n’en dit pas encore assez."),
        "more_people": ("C’était la dernière carte ici", "Il reste des personnes à découvrir."),
        "few_members": ("Agora est encore petit",
                        ("Il n’y a pas encore beaucoup de membres ici, et personne d’autre à vous suggérer pour le moment. La liste se "
                        "remplit à mesure que des personnes s’inscrivent.")),
        "all_seen": ("Vous avez vu toutes les personnes qui correspondent pour le moment",
                     ("Les personnes enregistrées, passées ou déjà en contact avec vous ne sont pas suggérées de nouveau. De "
                     "nouvelles suggestions arrivent quand des personnes s’inscrivent et que des profils changent.")),
        "no_fit": ("Personne à suggérer pour le moment",
                   "De nouvelles suggestions arrivent quand des personnes s’inscrivent et que des profils changent."),
    },
}

# Extra true statements. "{n}" is always the member's own count.
FACTS: dict[str, dict[str, str]] = {
    "en": {
        "field_few": "So far, fewer than five members who can be suggested list one of your fields.",
        "skipped.one": "You skipped 1 person in the last {days} days.",
        "skipped": "You skipped {n} people in the last {days} days.",
        "saved.one": "1 person is in Saved for later.",
        "saved": "{n} people are in Saved for later.",
        "filters": "Discover leaves out people who share no language with you or are looking for something that does not fit "
                   "your goals.",
        "notice_on": "We will tell you when several new people fit your work, once a week at most.",
    },
    "fr": {
        "field_few": "Pour le moment, moins de cinq membres pouvant être suggérés indiquent un de vos domaines.",
        "skipped.one": "Vous avez passé 1 personne au cours des {days} derniers jours.",
        "skipped": "Vous avez passé {n} personnes au cours des {days} derniers jours.",
        "saved.one": "1 personne est enregistrée pour plus tard.",
        "saved": "{n} personnes sont enregistrées pour plus tard.",
        "filters": "Découvrir laisse de côté les personnes qui n’ont aucune langue en commun avec vous ou dont la recherche ne "
                   "correspond pas à vos objectifs.",
        "notice_on": "Nous vous préviendrons quand plusieurs nouvelles personnes correspondront à vos travaux, au plus une "
                     "fois par semaine.",
    },
}

# kind -> (label, hint)
STEPS: dict[str, dict[str, tuple[str, str]]] = {
    "en": {
        "show_more": ("Show more people", ""),
        "open_profile": ("Choose what matching may use", "Set at least your fields or topics to something other than private."),
        "complete_profile": ("Complete your profile", "Still missing: {parts}."),
        "undo_skips": ("Bring back the people you skipped",
                       "Those who can still be suggested return to your list. They are never told."),
        "new_fit_notice": ("Tell me when new people fit my work",
                           "Once a week at most, and only when there are several. No names outside the app."),
        "communities": ("Look at the communities", "Join the ones close to your field."),
        "questions": ("Read the open questions", "Answer one, or ask your own."),
        "questions.field": ("Read the open questions in {field}", "Answer one, or ask your own."),
        "check_again": ("Check again", ""),
    },
    "fr": {
        "show_more": ("Voir plus de personnes", ""),
        "open_profile": ("Choisir ce que les suggestions peuvent utiliser",
                         "Réglez au moins vos domaines ou vos sujets sur autre chose que privé."),
        "complete_profile": ("Compléter votre profil", "Il manque encore : {parts}."),
        "undo_skips": ("Faire revenir les personnes passées",
                       "Celles qui peuvent encore être suggérées reviennent dans votre liste. Elles n’en sont jamais informées."),
        "new_fit_notice": ("Me prévenir quand de nouvelles personnes correspondent à mes travaux",
                           "Au plus une fois par semaine, et seulement s’il y en a plusieurs. Aucun nom hors de l’application."),
        "communities": ("Voir les communautés", "Rejoignez celles qui sont proches de votre domaine."),
        "questions": ("Lire les questions ouvertes", "Répondez à une question ou posez la vôtre."),
        "questions.field": ("Lire les questions ouvertes en {field}", "Répondez à une question ou posez la vôtre."),
        "check_again": ("Vérifier de nouveau", ""),
    },
}

PARTS: dict[str, dict[str, str]] = {
    "en": {"fields": "your fields", "topics": "your topics", "methods": "your methods", "bio": "a short bio",
           "open_questions": "an open question", "works": "your papers"},
    "fr": {"fields": "vos domaines", "topics": "vos sujets", "methods": "vos méthodes", "bio": "une courte présentation",
           "open_questions": "une question ouverte", "works": "vos articles"},
}


def counted(lang: str, key: str, n: int, **more: object) -> str:
    texts = FACTS[lang]
    return texts[f"{key}.one" if n == 1 else key].format(n=n, **more)
