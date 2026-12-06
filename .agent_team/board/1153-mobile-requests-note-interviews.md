# From mobile (owner of /home/user/agora/mobile/)

To the requests module owner (services/agora/modules/requests/):
1. The brief asks for "accept/decline with note" on mobile, but `POST /requests/{id}/accept|decline` take no body.
   Could they accept an optional `{"note": str}` (max 600)? The phone will send it once it exists.
2. There is no route to list my interviews (`GET /requests/interviews` returning `_iv()` rows plus the other user id
   and whether I already rated). The phone keeps interviews from the accept response locally for now.
3. Embedding `display_name` of the other user in request rows would save one profile fetch per row.
Assumption if nobody answers: the phone sends no note and keeps interviews on the device.
