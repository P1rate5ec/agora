"""Test server only (money.sh runs it inside the API image on the internal money network). Idempotent.

1. Makes Agora's platform-fee wallet on the REGTEST node and prints AGORA_ESCROW_BTC_FEE_ADDRESS (worthless coins).
2. Makes BTCPay's one admin (random password kept in infra/.env), an API key, a watch-only store whose xpub comes
   from a random seed that is thrown away (nothing can spend from it; it only receives regtest test payments), and a
   webhook to Agora's API, with a fixed test exchange rate. Prints the AGORA_PAYMENTS_BTCPAY_* settings.
Output is KEY=VALUE lines that money.sh writes into env files; nothing else is printed. Needs: BTCPAY_ADMIN_PASSWORD,
AGORA_ESCROW_BTC_RPC_PASSWORD (from env), optional AGORA_PAYMENTS_BTCPAY_API_KEY/_STORE_ID to reuse.
"""
from __future__ import annotations

import os
import secrets
import sys
import time
from base64 import b64encode

import httpx

BTC = "http://bitcoind:18443"
BTCPAY = "http://btcpay:49392"
ADMIN = "admin@agora-test.invalid"


def rpc(method: str, *params, wallet: str | None = None):
    auth = b64encode(f"agora:{os.environ['AGORA_ESCROW_BTC_RPC_PASSWORD']}".encode()).decode()
    r = httpx.post(BTC + (f"/wallet/{wallet}" if wallet else ""), headers={"Authorization": f"Basic {auth}"},
                   json={"jsonrpc": "1.0", "id": "boot", "method": method, "params": list(params)}, timeout=60)
    out = r.json()
    if out.get("error"):
        raise RuntimeError(f"rpc {method}: {out['error'].get('message')}")
    return out["result"]


def fee_address() -> str:
    assert rpc("getblockchaininfo")["chain"] == "regtest"  # this script never touches another network
    if "agora-fee" not in rpc("listwallets"):
        try:
            rpc("loadwallet", "agora-fee")
        except RuntimeError:
            rpc("createwallet", "agora-fee")
    return rpc("getnewaddress", "fee", "bech32", wallet="agora-fee")


def fixed_rate(c: httpx.Client, h: dict[str, str], sid: str) -> None:
    """A FIXED test price (1 BTC = 100,000 of any fiat): BTCPay has no internet here to fetch real rates, and regtest
    coins have no price anyway. USD wallet top-ups by crypto become regtest BTC invoices at this rate."""
    r = c.put(f"/api/v1/stores/{sid}/rates/configuration", headers=h,
              json={"isCustomScript": True, "effectiveScript": "BTC_USD = 100000;\nBTC_X = 100000;", "spread": 0})
    if r.status_code != 200:
        raise SystemExit(f"BTCPay rates: {r.status_code}")


def btcpay() -> dict[str, str]:
    c = httpx.Client(base_url=BTCPAY, timeout=30)
    for _ in range(120):  # first boot migrates its database and syncs NBXplorer
        try:
            if c.get("/api/v1/health").json().get("synchronized"):
                break
        except (httpx.HTTPError, ValueError):
            pass
        time.sleep(5)
    else:
        raise SystemExit("BTCPay did not report synchronized")
    key, sid = os.environ.get("AGORA_PAYMENTS_BTCPAY_API_KEY", ""), os.environ.get("AGORA_PAYMENTS_BTCPAY_STORE_ID", "")
    if key and sid and c.get(f"/api/v1/stores/{sid}", headers={"Authorization": f"token {key}"}).status_code == 200:
        fixed_rate(c, {"Authorization": f"token {key}"}, sid)
        return {}  # already bootstrapped and the key still works
    admin = (ADMIN, os.environ["BTCPAY_ADMIN_PASSWORD"])
    c.post("/api/v1/users", json={"email": admin[0], "password": admin[1], "isAdministrator": True})  # first run
    r = c.post("/api/v1/api-keys", auth=admin, json={"label": "agora-api", "permissions": ["unrestricted"]})
    if r.status_code != 200:
        raise SystemExit(f"BTCPay api key: {r.status_code}")
    key = r.json()["apiKey"]
    h = {"Authorization": f"token {key}"}
    sid = c.post("/api/v1/stores", headers=h, json={"name": "agora-test", "defaultCurrency": "BTC"}).json()["id"]
    from embit import bip32, networks

    tpub = bip32.HDKey.from_seed(secrets.token_bytes(32)).derive("m/84h/1h/0h").to_public() \
        .to_base58(version=networks.NETWORKS["regtest"]["xpub"])
    r = c.put(f"/api/v1/stores/{sid}/payment-methods/BTC-CHAIN", headers=h,
              json={"enabled": True, "config": {"derivationScheme": tpub}})
    if r.status_code != 200:
        raise SystemExit(f"BTCPay payment method: {r.status_code}")
    fixed_rate(c, h, sid)
    whsec = secrets.token_hex(24)
    r = c.post(f"/api/v1/stores/{sid}/webhooks", headers=h,
               json={"url": "http://api:8000/v1/payments/webhooks/btcpay", "secret": whsec,
                     "authorizedEvents": {"everything": True}})
    if r.status_code != 200:
        raise SystemExit(f"BTCPay webhook: {r.status_code}")
    return {"AGORA_PAYMENTS_CRYPTO_PROVIDER": "btcpay", "AGORA_PAYMENTS_BTCPAY_URL": BTCPAY,
            "AGORA_PAYMENTS_BTCPAY_API_KEY": key, "AGORA_PAYMENTS_BTCPAY_STORE_ID": sid,
            "AGORA_PAYMENTS_BTCPAY_WEBHOOK_SECRET": whsec}


if __name__ == "__main__":
    out = {} if os.environ.get("AGORA_ESCROW_BTC_FEE_ADDRESS") else {"AGORA_ESCROW_BTC_FEE_ADDRESS": fee_address()}
    out.update(btcpay())
    sys.stdout.write("".join(f"{k}={v}\n" for k, v in out.items()))
    sys.stderr.write(f"money bootstrap: {len(out)} settings written ({', '.join(out) or 'none, already done'})\n")
