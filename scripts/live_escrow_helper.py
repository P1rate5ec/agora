"""Harness helper for web/e2e/escrow.live.mjs (scripts/live_escrow.sh). Plays the parts outside Agora: each person's
own Bitcoin wallet (regtest, worthless coins) and the card processor's webhook (stripe-mock has no state, so the
harness signs the payment_intent.succeeded event with the test webhook secret, as Stripe would).
Never touches a real network, account or key. State (regtest private keys) lives in $LIVE_ESCROW_STATE.

  keygen <role>                         -> prints JSON {pubkey, payout_address}
  fund <address> <sats>                 -> pays the address from the miner wallet and mines 1 block
  sign <role> <psbt_in> <psbt_out>      -> signs with that role's key in a throwaway Bitcoin Core wallet
  mine [n]                              -> mines n blocks
  card-paid <api> <hold_ref> <account> <deal_id>  -> posts a signed payment_intent.succeeded webhook
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import sys
import time
import urllib.request
from base64 import b64encode
from pathlib import Path

from embit import ec
from embit.networks import NETWORKS

RPC = os.environ.get("LIVE_ESCROW_BTC_RPC", "http://127.0.0.1:58201")
AUTH = b64encode(b"agora:regtest-only-not-a-secret").decode()  # the throwaway regtest node's fixed test password
STATE = Path(os.environ.get("LIVE_ESCROW_STATE", "/tmp/agora-review2/btc"))
WHSEC = "whsec_test_only_not_a_secret"
NET = NETWORKS["regtest"]


def rpc(method: str, *params, wallet: str | None = None):
    url = RPC + (f"/wallet/{wallet}" if wallet else "")
    req = urllib.request.Request(url, json.dumps({"jsonrpc": "1.0", "id": "e2e", "method": method,
                                                  "params": list(params)}).encode(),
                                 {"Authorization": f"Basic {AUTH}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            out = json.load(r)
    except urllib.error.HTTPError as e:
        out = json.load(e)
    if out.get("error"):
        raise SystemExit(f"rpc {method}: {out['error']}")
    return out["result"]


def miner() -> str:
    assert rpc("getblockchaininfo")["chain"] == "regtest"  # never anything else
    if "miner" not in rpc("listwallets"):
        try:
            rpc("loadwallet", "miner")
        except SystemExit:
            rpc("createwallet", "miner")
    if rpc("getbalance", wallet="miner") < 1:
        rpc("generatetoaddress", 101, rpc("getnewaddress", wallet="miner"))
    return "miner"


def keygen(role: str) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    key = ec.PrivateKey(secrets.token_bytes(32))
    (STATE / f"{role}.wif").write_text(key.wif(NET))
    miner()
    print(json.dumps({"pubkey": key.get_public_key().sec().hex(),
                      "payout_address": rpc("getnewaddress", "", "bech32", wallet="miner")}))


def fund(address: str, sats: str) -> None:
    miner()
    txid = rpc("sendtoaddress", address, f"{int(sats) / 1e8:.8f}", wallet="miner")
    rpc("generatetoaddress", 1, rpc("getnewaddress", wallet="miner"))
    print(json.dumps({"txid": txid}))


def sign(role: str, psbt_in: str, psbt_out: str) -> None:
    """Import wsh(sortedmulti(2, <my WIF>, <other pubkeys>)) into a blank wallet and let Core sign (as a person would
    in their own wallet). The other two keys come from the PSBT's witness script."""
    from embit.psbt import PSBT

    psbt_b64 = Path(psbt_in).read_text().strip()
    wif = (STATE / f"{role}.wif").read_text().strip()
    mine = ec.PrivateKey.from_wif(wif).get_public_key().sec().hex()
    ws = PSBT.from_string(psbt_b64).inputs[0].witness_script.data
    keys = [ws[2 + 34 * k:35 + 34 * k].hex() for k in range(3)]  # OP_2 (0x21 <33-byte key>) x3 OP_3 OP_CHECKMULTISIG
    others = [k for k in keys if k != mine]
    assert len(others) == 2, f"my key is not in the spend's witness script ({keys})"
    name = f"{role}-{secrets.token_hex(4)}"
    rpc("createwallet", name, False, True)
    desc = f"wsh(sortedmulti(2,{wif},{','.join(others)}))"
    desc += "#" + rpc("getdescriptorinfo", desc)["checksum"]
    assert rpc("importdescriptors", [{"desc": desc, "timestamp": "now"}], wallet=name)[0]["success"]
    res = rpc("walletprocesspsbt", psbt_b64, True, "ALL", True, False, wallet=name)
    rpc("unloadwallet", name)
    Path(psbt_out).write_text(res["psbt"])
    print(json.dumps({"signed": True}))


def card_paid(api: str, hold_ref: str, account: str, deal_id: str) -> None:
    body = json.dumps({"id": f"evt_{secrets.token_hex(6)}", "type": "payment_intent.succeeded", "account": account,
                       "data": {"object": {"id": hold_ref, "object": "payment_intent",
                                           "metadata": {"deal_id": deal_id}}}}).encode()
    ts = int(time.time())
    sig = f"t={ts},v1={hmac.new(WHSEC.encode(), f'{ts}.'.encode() + body, hashlib.sha256).hexdigest()}"
    req = urllib.request.Request(f"{api}/v1/escrow/webhooks/card", body,
                                 {"Stripe-Signature": sig, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        print(r.read().decode())


if __name__ == "__main__":
    cmd, *args = sys.argv[1:]
    if cmd == "mine":
        miner()
        rpc("generatetoaddress", int(args[0]) if args else 1, rpc("getnewaddress", wallet="miner"))
    else:
        {"keygen": keygen, "fund": fund, "sign": sign, "card-paid": card_paid}[cmd](*args)
