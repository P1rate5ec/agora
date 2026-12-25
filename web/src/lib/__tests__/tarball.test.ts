import { gunzipSync } from "node:zlib";
import { describe, expect, it } from "vitest";
import { bytesOf, gzipStored, pack, packProblem, pathsOf, tar, toCsv } from "@/lib/tarball";

const text = (s: string) => new TextEncoder().encode(s);
const file = (name: string, rel = "") => { const f = new File(["x"], name); Object.defineProperty(f, "webkitRelativePath", { value: rel }); return f; };

describe("packing code in the browser", () => {
  it("makes a gzip file that any gunzip reads, with the files in name order", async () => {
    const packed = await bytesOf(await pack([{ path: "b/util.py", data: text("y") }, { path: "a.py", data: text("print(1)") }]));
    const raw = gunzipSync(packed);
    expect(raw.subarray(0, 4).toString()).toBe("a.py");
    expect(raw.subarray(257, 262).toString()).toBe("ustar");
    expect(raw.subarray(512, 520).toString()).toBe("print(1)");
    expect(raw.length % 512).toBe(0);
  });

  it("gives the same bytes for the same files whatever the order", () => {
    const [a, b] = [{ path: "a.py", data: text("1") }, { path: "b.py", data: text("2") }];
    expect(gzipStored(tar([a, b]))).toEqual(gzipStored(tar([b, a])));
  });

  it("splits large data into gzip blocks", () => {
    const data = new Uint8Array(200_000).map((_, i) => i % 251);
    expect(new Uint8Array(gunzipSync(gzipStored(data)))).toEqual(data);
  });

  it("refuses names the server would refuse, in plain words", () => {
    expect(packProblem([])).toMatch(/Choose at least one/);
    expect(packProblem([{ path: "my file.py" }])).toMatch(/Rename "my file.py"/);
    expect(packProblem([{ path: "../x.py" }])).toMatch(/Rename/);
    expect(packProblem([{ path: "A.py" }, { path: "a.py" }])).toMatch(/both called/);
    expect(packProblem([{ path: "src/a.py" }])).toBeNull();
  });

  it("drops the folder's own name and hidden files", () => {
    expect(pathsOf([file("a.py", "proj/a.py"), file("b.py", "proj/lib/b.py"), file("config", "proj/.git/config")]).map((f) => f.path)).toEqual(["a.py", "lib/b.py"]);
    expect(pathsOf([file("a.py")]).map((f) => f.path)).toEqual(["a.py"]);
  });

  it("writes tables that a spreadsheet does not run as formulas", () => {
    expect(toCsv(["g", "n"], [["=1+1", 3], ['a,"b"', null]])).toBe('g,n\r\n\'=1+1,3\r\n"a,""b""",\r\n');
  });
});
