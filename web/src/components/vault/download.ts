function save(name: string, blob: Blob): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
export function downloadJson(name: string, data: unknown): void {
  save(name, new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
}
/** Always as a plain download, whatever type the file claims: a browser must not run it on Agora's own address. */
export function downloadBytes(name: string, bytes: Uint8Array): void {
  save(name, new Blob([bytes as Uint8Array<ArrayBuffer>], { type: "application/octet-stream" }));
}
/** The file chosen in a form's file input, if any. */
export function chosenFile(form: HTMLFormElement, name: string): File | null {
  const f = (form.elements.namedItem(name) as HTMLInputElement | null)?.files?.[0];
  return f && f.size > 0 ? f : null;
}
