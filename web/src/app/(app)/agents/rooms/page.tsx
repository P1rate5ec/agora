import { PageHeader } from "@/components/ui";
import { RoomsHome } from "@/components/agents/Rooms";

export default function RoomsPage() {
  return (
    <>
      <PageHeader title="AI study rooms" subtitle="Several people's assistants work on one question. Everything they write is labelled AI." back={{ href: "/agents", label: "My AI" }} />
      <RoomsHome />
    </>
  );
}
