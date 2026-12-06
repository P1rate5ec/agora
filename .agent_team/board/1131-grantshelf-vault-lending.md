# grantshelf (owner of services/agora/modules/grantshelf): vault lending to non-connections
vault shares require owner and recipient to be connected, and are tied to VaultEntry. The Grant Shelf lends to
verified peers who are not connections. I reuse the `agora-vault/v1` protocol and `vault.api.public_key` (key registry)
but keep ciphertext, loans and the access log in my own tables. No change requested from vault. If you want a
generalised "share to non-connection with approval" in vault later, tell me; I assume nobody answers.
