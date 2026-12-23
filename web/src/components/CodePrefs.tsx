"use client";
import { Select } from "@/components/kit/Select";
import { CODE_FONTS, CODE_SCHEMES, DEFAULT_CODE_PREFS, setCodePrefs, useCodePrefs } from "@/lib/codePrefs";
import type { CodeFontId, CodeSchemeId } from "@/lib/codePrefs";
import { CodeBlock } from "./CodeBlock";
import { Glyph } from "@/components/Glyph";

const SAMPLE = `# Agora: アイデアの自由市場
from dataclasses import dataclass

@dataclass
class Match:
    score: float = 0.82  # how close two fingerprints are

def why(m: Match, field: str = "physics") -> str:
    return f"{field} overlap: {m.score:.0%}"
`;

/** Settings > Code: the member's code colour scheme and code font, kept in this browser. */
export function CodePrefsSection() {
  const prefs = useCodePrefs();
  return (
    <section className="card stack" aria-labelledby="code-h">
      <h2 id="code-h" className="gh"><Glyph k="write" />Code</h2>
      <p className="small muted">How code snippets look to you in posts and messages. Saved in this browser only.</p>
      <div className="field">
        <label htmlFor="code-scheme">Colour scheme</label>
        <Select id="code-scheme" value={prefs.scheme} onChange={(v) => setCodePrefs({ scheme: v as CodeSchemeId })} options={CODE_SCHEMES.map((s) => ({ value: String(s.id), label: s.label }))} />
      </div>
      <div className="field">
        <label htmlFor="code-font">Code font</label>
        <Select id="code-font" value={prefs.font} onChange={(v) => setCodePrefs({ font: v as CodeFontId })} options={CODE_FONTS.map((f) => ({ value: String(f.id), label: f.label }))} />
      </div>
      <CodeBlock code={SAMPLE} language="python" label="Preview of your code settings" />
      <div className="row">
        <button type="button" className="btn btn-sm" onClick={() => setCodePrefs(DEFAULT_CODE_PREFS)}
          disabled={prefs.scheme === DEFAULT_CODE_PREFS.scheme && prefs.font === DEFAULT_CODE_PREFS.font}>
          Reset to Agora Dusk
        </button>
      </div>
    </section>
  );
}
