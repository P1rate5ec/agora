"""Which of the abstract's own words a reader used."""
from __future__ import annotations

from agora.core.embeddings import tokenize

# Words any abstract has: a reader who leaves them out missed nothing.
_FILLER = """
about above across active actual added adding affect affects after again against almost alone along already also although always among
amount analyses analysis another appear appears applied approach approaches around available based became because become been before
being below best better between both bring brings called came carried case cases cause caused causes central certain change changed
changes changing clear clearly close collected combined common commonly compare compared comparing comparison complete complex conclude
conclusion conclusions conducted consider considered consistent contrast could current currently data describe described describes
despite detail detailed details determine determined develop developed difference differences different directly discuss discussed
does doing done down during each early effect effects either enough especially establish established even every evidence examine
examined example experiment experiments explain explained explains few final finally find finding findings finds first five following
form found four full further general generally give given gives goal good great greater group groups half have having here high higher
highly however identified identify impact implications importance important improve improved include included includes including increase
increased increases indicate indicated indicates initial instead into investigate investigated involved issue itself just keep kind
known lack large largely larger last later least less level levels like likely limited long longer looked made main mainly major make
makes making many mean means measure measured measurement measurements measures method methods might more moreover most much multiple
must nearly need needed needs never next none note notes novel number numbers observe observed observation observations obtain obtained
often once only open other others over overall paper part particular particularly parts past perform performed place play plays point
points possible potential present presented previous previously primary problem problems process processes produce produced propose
proposed provide provided provides question questions quite range rather reach reached recent recently reduce reduced reduces related
relationship relative relatively remain remains report reported reports require required result resulting results reveal revealed role
roles same sample samples second seem seems seen series set sets several should show showed showing shown shows significant
significantly similar similarly simple since single small smaller some still strong strongly study such suggest suggested suggesting
suggests support supported supports taken takes term terms test tested testing tests than their them then there therefore these they
thing things third those though three through thus time times together total toward towards type types typically under understand
understanding understood unknown until unclear upon useful value values various very want well were what when where whether which while
whole whose will within without would year years your
"""
FILLER = frozenset(_FILLER.split())
MAX_TERMS, MAX_MISSED = 24, 12


def key_terms(abstract: str) -> list[str]:
    """The abstract's own words: no filler, no numbers, no fragments; short ones only from four letters ("gene")."""
    return [t for t in dict.fromkeys(tokenize(abstract)) if len(t) >= 4 and t not in FILLER and any(c.isalpha() for c in t)][:MAX_TERMS]


def echo(terms: list[str], understood: dict[str, str]) -> tuple[list[str], list[str]]:
    """(terms the reader used, terms they did not). A shared start of the word counts ("fold" for "folding")."""
    said = {t[:6] for t in tokenize(" ".join(str(understood.get(k, "")) for k in ("about", "found", "matters")))}
    got = [t for t in terms if t[:6] in said]
    return got, [t for t in terms if t not in got]
