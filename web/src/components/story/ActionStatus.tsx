/** The screen's live region: the last confirmation, or why an action did not work. */
export function ActionStatus({ error, done }: { error: string | null; done: string }) {
  return (
    <>
      <p role="status" className="small muted" style={{ margin: 0, minHeight: done ? undefined : 0 }}>{done}</p>
      {error && <p role="alert" className="alert alert-error">{error}</p>}
    </>
  );
}
