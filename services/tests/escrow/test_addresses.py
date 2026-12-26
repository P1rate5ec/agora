"""Address checks against the published BIP-173/BIP-350 vectors and well-known base58 addresses."""
from __future__ import annotations

import pytest

from agora.modules.escrow.addresses import InvalidAddress, output_script

GOOD = [
    ("BC1QW508D6QEJXTDG4Y5R3ZARVARY0C5XW7KV8F3T4", "mainnet", "0014751e76e8199196d454941c45d1b3a323f1433bd6"),
    ("tb1qrp33g0q5c5txsp9arysrx4k6zdkfs4nce4xj0gdcccefvpysxf3q0sl5k7", "testnet",
     "00201863143c14c5166804bd19203356da136c985678cd4d27a1b8c6329604903262"),
    ("bc1p0xlxvlhemja6c4dqv22uapctqupfhlxm9h8z3k2e72q4k9hcz7vqzk5jj0", "mainnet",
     "512079be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798"),
    ("BC1SW50QGDZ25J", "mainnet", "6002751e"),
    ("1BvBMSEYstWetqTFn5Au4m4GFg7xJaNVN2", "mainnet", "76a91477bff20c60e522dfaa3350c39b030a5d004e839a88ac"),
    ("3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy", "mainnet", "a914b472a266d0bd89c13706a4132ccfb16f7c3b9fcb87"),
    (" 1BvBMSEYstWetqTFn5Au4m4GFg7xJaNVN2\n", "mainnet", "76a91477bff20c60e522dfaa3350c39b030a5d004e839a88ac"),
]
BAD = [
    ("", "mainnet"), ("hello", "mainnet"), ("1BvBMSEYstWetqTFn5Au4m4GFg7xJaNVN3", "mainnet"),
    ("1BvBMSEYstWetqTFn5Au4m4GFg7xJaNVN2", "regtest"),  # another network
    ("bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4", "regtest"),
    ("bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t5", "mainnet"),  # one letter off
    ("bc1Qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4", "mainnet"),  # mixed case
    ("bc1p0xlxvlhemja6c4dqv22uapctqupfhlxm9h8z3k2e72q4k9hcz7vqh2y7hd", "mainnet"),  # version 1 with the old checksum
    ("BC1QR508D6QEJXTDG4Y5R3ZARVARYV98GJ9P", "mainnet"),  # impossible program length for version 0
    ("bc1", "mainnet"), ("bc1gmk9yu", "mainnet"), ("1111111111111111111114oLvT2é", "mainnet"),
    ("bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4", "moon"),
]


@pytest.mark.parametrize("address,network,script", GOOD)
def test_good(address, network, script):
    assert output_script(address, network).hex() == script


@pytest.mark.parametrize("address,network", BAD)
def test_bad(address, network):
    with pytest.raises(InvalidAddress):
        output_script(address, network)
