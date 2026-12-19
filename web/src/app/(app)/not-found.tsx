import { NotFoundBody } from "@/components/NotFoundBody";

/** Unknown pages inside the signed-in shell: the shell already provides the page's one <main>. */
export default function AppNotFound() {
  return <NotFoundBody as="div" />;
}
