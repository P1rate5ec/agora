// Trust features between groups and around deals: Blind Validation, If We Vanish, Look Then Pay, Clean Title, Human
// Hand, Rulebooks, Neutral Ground, Forgetful Referee, Traveling Analysis, IP registry, Seals, Settle It, references.
import type { Extension } from "./index";
import { act, area, button, check, choice, idInPath, json, list, num, person, req, tags, text, view } from "./dsl";
import type { Field } from "../features";

const B = "/blindvalidation/studies/{pid}";
const sealed = (label: string): Field => ({ name: "payload_b64", label, type: "file-b64", required: true,
  hint: "Encrypt the file for the other party before choosing it. It is stored sealed and only opened as the study's rules allow." });

export const TRUST: Record<string, Extension> = {
  "blind-validation": {
    patch: { "Commission a validation": { showCreate: true, hint: "Keep the study id from the answer: both sides open the study with it." } },
    sections: [{
      title: "Open a study", lookup: { label: "Study id", hint: "The commissioning team shares the study id with the lab." },
      detail: [
        view("Study", B),
        act("Invite a lab", "Invite lab", `${B}/lab`, [req(person("lab_id", "Lab contact"))]),
        act("Lab: accept the invitation", "Accept", `${B}/lab/accept`),
        act("Team: seal the prediction", "Seal prediction", `${B}/prediction`, [sealed("Prediction file")], { hint: "Sealed before the lab starts, so nobody can adjust it afterwards." }),
        { ...view("Protocol", `${B}/protocol`), create: { label: "Lab: propose protocol", path: `${B}/protocol`, fields: [sealed("Protocol file")] } },
        act("Team: agree to the protocol", "Agree", `${B}/protocol/agree`),
        act("Fund the study", "Fund through escrow", `${B}/fund`, [], { show: true, hint: "No money moves until payments are switched on for this server." }),
        act("Lab: submit the result", "Submit result", `${B}/result`, [sealed("Result file"), req(text("protocol_sha256", "SHA-256 of the agreed protocol", { example: "a".repeat(64) }))]),
        view("Opened prediction and result", `${B}/opened`, "Available once both are in."),
        act("Publish the outcome", "Publish", `${B}/publish`, [], { show: true, hint: "Published whatever the result is: that is the point of a blind validation." }),
      ],
    }, {
      title: "Read a published validation", lookup: { label: "Study id" },
      detail: [view("Published record", "/blindvalidation/public/{pid}")],
    }],
  },
};
