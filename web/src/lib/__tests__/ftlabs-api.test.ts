// Every call of the fine-tuning labs client exists in the API and sends a body the API takes.
import { afterEach, expect, it, vi } from "vitest";
import { http } from "@/lib/api/http";
import { ftlabs, type TrainingSpec } from "@/lib/api/ftlabs";
import api from "./fixtures/openapi.json";
import { validate, type OpenApi, type Operation } from "./openapiCheck";

const spec = api as unknown as OpenApi;
function operation(method: string, path: string): Operation | undefined {
  const fits = Object.keys(spec.paths).filter((k) => new RegExp(`^${k.replace(/\{[^}]+\}/g, "[^/]+")}$`).test(`/v1${path}`) && spec.paths[k]![method]);
  return fits.length ? spec.paths[fits.sort((a, b) => a.split("{").length - b.split("{").length)[0]!]![method] : undefined;
}

const SHA = "ab".repeat(32);
const SPEC: TrainingSpec = { method: "lora", params_b: 7, train_tokens_m: 1, epochs: 1, learning_rate: 0.0002, batch_size: 8, max_seq_len: 512, gpu: "l40s", gpus: 1, max_steps: 10, max_hours: 2, lora_rank: 8, lora_alpha: 16 };
type JsonCalls = { [K in Exclude<keyof typeof ftlabs, "file" | "sendFile">]: () => Promise<unknown> };
const CALLS: JsonCalls = {
  options: () => ftlabs.options(), estimate: () => ftlabs.estimate(SPEC), labs: () => ftlabs.labs(), mine: () => ftlabs.mine(), get: () => ftlabs.get("e"), progress: () => ftlabs.progress("e"),
  request: () => ftlabs.request("l", { group_id: "g", goal: "x", base_model: "", training_location: "agora_managed" }),
  propose: () => ftlabs.propose("e", { milestones: [{ title: "First", due: null }, { title: "Second", due: "2027-01-31" }], acceptance_mode: "manual", acceptance_exam_id: "", acceptance_threshold: 0, price_minor: 0, currency: "USD", base_model: "m",
    training_location: "agora_managed", plan_note: "", plan_spec: SPEC }),
  agree: () => ftlabs.agree("e", SHA), end: () => ftlabs.end("e", ""), milestone: () => ftlabs.milestone("e", 0, true), addCard: () => ftlabs.addCard("e", "model", { "What it is for": "x" }),
  addSource: () => ftlabs.addSource("e", { descriptor: { name: "n" }, licence: "own-work", licence_note: "", consent_basis: "ours", sha256: null }), confirmSource: () => ftlabs.confirmSource("e", "s", "ours"),
  mySources: () => ftlabs.mySources(), withdraw: () => ftlabs.withdraw("s"), train: () => ftlabs.train("e", null), stop: () => ftlabs.stop("e", "j"), retry: () => ftlabs.retry("e", "j"),
  exams: () => ftlabs.exams("e"), examRuns: () => ftlabs.examRuns("e", "j"), addResult: () => ftlabs.addResult("e", "r", "j"), answerResult: () => ftlabs.answerResult("e", "v", false, "why"), accept: () => ftlabs.accept("e", { job_id: "j", weights_sha256: SHA, note: "" }),
  requestChanges: () => ftlabs.requestChanges("e", "x"), handOver: () => ftlabs.handOver("e", { weights_sha256: "", note: "" }), register: () => ftlabs.register("e"), removeFiles: () => ftlabs.removeFiles("e"),
};
afterEach(() => { vi.restoreAllMocks(); });

it.each(Object.entries(CALLS))("%s matches the API", async (_name, call) => {
  const get = vi.spyOn(http, "get").mockResolvedValue({}), post = vi.spyOn(http, "post").mockResolvedValue({});
  await call();
  const verb = get.mock.calls.length ? "get" : "post";
  const [path, body] = (verb === "get" ? get : post).mock.calls[0]! as [string, unknown];
  const op = operation(verb, path);
  expect(op, path).toBeTruthy();
  const schema = op!.requestBody?.content["application/json"]?.schema;
  if (schema) expect(validate(spec, schema, body)).toEqual([]);
  else expect(body, `${path} takes no body`).toBeUndefined();
});

it("the two file routes exist", () => {
  expect(operation("get", "/ftlabs/engagements/e/jobs/j/files/adapter_model.safetensors")).toBeTruthy();
  expect(operation("post", "/ftlabs/engagements/e/sources/s/file")).toBeTruthy();
});
