"""One-off names. A member's Agora pen name is the same everywhere, so using it here would tie a private answer to
their posts (and let two askers compare notes); badges narrow down who it is. Each conversation gets a fresh name."""
from __future__ import annotations

import secrets

FIRST = ("Amber", "Autumn", "Brave", "Bright", "Calm", "Cedar", "Clear", "Copper", "Coral", "Crimson", "Dusty", "Early",
         "Gentle", "Golden", "Green", "Hidden", "Indigo", "Ivory", "Jade", "Kind", "Lunar", "Maple", "Misty", "Mossy",
         "Northern", "Olive", "Opal", "Patient", "Pine", "Quiet", "Rainy", "River", "Rosy", "Silver", "Snowy", "Steady",
         "Stone", "Sunny", "Swift", "Tidal", "Violet", "Wandering", "Warm", "Wild", "Windy", "Winter")
SECOND = ("Badger", "Beetle", "Bison", "Crane", "Cricket", "Deer", "Dove", "Falcon", "Finch", "Fox", "Gecko", "Hare",
          "Hawk", "Hedgehog", "Heron", "Ibis", "Jay", "Kestrel", "Lark", "Lemur", "Lynx", "Magpie", "Marten", "Mole",
          "Moth", "Newt", "Orca", "Otter", "Owl", "Panda", "Penguin", "Puffin", "Quail", "Raven", "Robin", "Seal",
          "Sparrow", "Stork", "Swan", "Tern", "Toad", "Turtle", "Vole", "Walrus", "Weasel", "Wren")


def one_off() -> str:
    return f"{secrets.choice(FIRST)} {secrets.choice(SECOND)}"
