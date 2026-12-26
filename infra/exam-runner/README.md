# exam-runner: run a House Exam on your group's own server

Asks a **local** model (vLLM, llama.cpp server, Ollama's OpenAI-compatible API, or an Anthropic-compatible gateway) every
approved question of a House Exam, on a server the group owns, with outbound traffic limited to that model's address. Use
it for models inside your own network: Agora itself only calls public addresses.

## Use
1. In Agora, open the exam. A group admin approves "A model on our own server"; then choose **Download questions** (`POST
   /v1/houseexam/exams/{id}/runner-bundle`) and save the file as `bundle.json` on that server only. It holds the
   questions, a one-time download id and a fingerprint of the exact questions. It is good for 14 days and one upload.
2. Start your model server on the same host or network, e.g. `http://127.0.0.1:8000`.
3. Run (as root for the network rules, in a throwaway container or VM if you can):

       sudo ./run_exam.sh --bundle bundle.json --endpoint http://127.0.0.1:8000 --model my-model --out results.json

   On Linux this installs nftables rules in a table of their own that drop all output except loopback and the model's
   address, runs the exam, then deletes the table. On other systems (macOS) limit the network yourself and add
   `--no-lock-egress`. `--dry-run` prints the rules without applying them.
4. In Agora choose **Upload results** and pick `results.json`. It holds the marks and the model's answers, so the group can
   grade written answers and Agora can mark exact and numeric questions again. `--scores-only` leaves the answers out.

A question the model's server fails to answer is tried three times. If it still fails, the runner says why, writes nothing,
and you can run it again with the same `bundle.json`. Proxy settings of the server are ignored on purpose.

Written answers wait for a person, or for a local grading model with `--judge-model`.

## Honest limits
- Agora cannot check that results from your server are true. They are shown as "reported by a member", and other features
  count them only after a second member confirmed them.
- This limits network egress only. It is not a sandbox for hostile models: use a VM for stronger isolation.
