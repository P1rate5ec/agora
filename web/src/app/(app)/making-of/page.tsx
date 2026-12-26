import { PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { NewStory } from "@/components/makingof/NewStory";
import { StoryList } from "@/components/makingof/StoryList";

export default function MakingOfPage() {
  return (
    <>
      <PageHeader title="The Making Of" actions={<PreviewTag />} showSubtitleOnPhone
        subtitle="The story of how your group's work came about, drafted from your own record and posted only if everyone named agrees." />
      <div className="stack">
        <NewStory />
        <StoryList />
      </div>
    </>
  );
}
