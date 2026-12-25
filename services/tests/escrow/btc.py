"""A small stand-in for a Bitcoin node, so whole deals run on real PSBTs and real signatures without a network."""
from __future__ import annotations

import contextlib

from embit import ec
from embit.psbt import PSBT
from embit.transaction import Transaction

from agora.modules.escrow import bitcoin, dealcard, providers, service
from agora.modules.escrow.psbt import MultisigPsbtCoordinator, address_script
from tests.escrow.flow import cfg, seed, signed

NET = "regtest"
KEY = {r: ec.PrivateKey(seed(r)) for r in ("buyer", "seller", "arbiter")}
PUB = {r: k.get_public_key().sec().hex() for r, k in KEY.items()}


def addr(name: str) -> str:
    return bitcoin.segwit_v0_address(seed(name)[:20], NET)


class Node:
    """Knows coins by script; `broadcast` spends them and adds the outputs, and refuses a double spend."""

    def __init__(self) -> None:
        self.coins: dict[tuple[str, int], dict] = {}
        self.sent: list[str] = []
        self.depth: dict[str, int] = {}
        self.refuse = False
        self.n = 0

    def pay(self, address: str, amount: int, conf: int = 3) -> None:
        self.n += 1
        txid = f"{self.n:064x}"
        self.depth[txid] = conf
        self.coins[(txid, 0)] = {"spk": address_script(address, NET), "amount_sat": amount}

    def _at(self, address, min_conf):
        spk = address_script(address, NET)
        return [{"txid": t, "vout": v, "amount_sat": c["amount_sat"], "confirmations": self.depth[t]}
                for (t, v), c in self.coins.items() if c["spk"] == spk and self.depth[t] >= min_conf]

    def utxos(self, address, min_conf=1):
        return self._at(address, min_conf)

    def funded_amount(self, address, min_conf=1):
        return sum(u["amount_sat"] for u in self._at(address, min_conf))

    def raw_transaction(self, txid):
        raise LookupError("not needed offline")

    def broadcast(self, raw_hex):
        tx = Transaction.from_string(raw_hex)
        txid = tx.txid().hex()
        if self.refuse:
            raise RuntimeError("min relay fee not met")
        if raw_hex in self.sent:
            self.depth.setdefault(txid, 0)
            return txid
        spent = [(i.txid.hex(), i.vout) for i in tx.vin]
        if any(s not in self.coins for s in spent):
            raise RuntimeError("missing inputs")
        for s in spent:
            del self.coins[s]
        self.sent.append(raw_hex)
        self.depth[txid] = 0
        for v, o in enumerate(tx.vout):
            self.coins[(txid, v)] = {"spk": o.script_pubkey.data, "amount_sat": o.value}
        return txid

    def confirmations(self, txid):
        if txid not in self.depth:
            raise RuntimeError("unknown transaction")
        return self.depth[txid]

    def mine(self, n=1):
        self.depth = {t: d + n for t, d in self.depth.items()}

    def paid_to(self, name: str) -> int:
        spk = address_script(addr(name), NET)
        return sum(c["amount_sat"] for c in self.coins.values() if c["spk"] == spk)


@contextlib.contextmanager
def node(min_conf: int = 1):
    cfg(btc_fee_address=addr("fee"), kyc_threshold_minor=10**9)
    n = Node()
    providers.set_providers(watcher=n, psbt=MultisigPsbtCoordinator(n, NET, 2, min_conf))
    try:
        yield n
    finally:
        providers.set_providers()


def restart(n: Node, min_conf: int = 1) -> None:
    """A new server process: same node, same database, empty memory."""
    providers.set_providers(watcher=n, psbt=MultisigPsbtCoordinator(n, NET, 2, min_conf))


def ready(db, make_user, amounts=(100_000,)):
    """Signed by all three, keys and addresses set, deposit address handed out; not paid yet."""
    a, b, arb = make_user(), make_user(), make_user()
    did = signed(db, a, b, amounts, rail="crypto", currency="BTC")
    service.set_pubkey(db, did, a.id, PUB["buyer"], addr("buyer"))
    service.set_pubkey(db, did, b.id, PUB["seller"], addr("seller"))
    dealcard.nominate_arbiter(db, did, a.id, arb.id)
    dealcard.respond_arbiter(db, did, arb.id, True, PUB["arbiter"])
    service.sign(db, did, a.id)
    service.sign(db, did, b.id)
    address = service.fund(db, did, a.id)["address"]
    return did, address, {"buyer": a, "seller": b, "arbiter": arb}


def paid(db, make_user, n: Node, amounts=(100_000,)):
    did, address, who = ready(db, make_user, amounts)
    n.pay(address, sum(amounts))
    assert service.check_chain_funding(db, did, who["seller"].id).state == "funded"
    return did, address, who


def with_key(psbt: str, role: str) -> str:
    p = PSBT.from_string(psbt)
    p.sign_with(KEY[role])
    return p.to_string()
