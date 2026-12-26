/**
 * First-visit words for every tool: `what` it is, and `when` a member would reach for it. Shown once per tool under its
 * page header (components/tools/ToolIntro.tsx). Plain English, one sentence each, no promise the tool does not keep.
 * A test checks that every registry feature has an entry.
 */
export interface ToolIntro { what: string; when: string }

export const TOOL_INTROS: Record<string, ToolIntro> = {
  // Discover
  opportunities: { what: "Grants, calls and jobs, sorted by how close they are to your work.", when: "You want to apply for something and need to find it, or need people to apply with." },
  assists: { what: "A signed thank-you for one specific piece of help.", when: "Someone unblocked you and a line in the acknowledgements feels too small." },
  rosetta: { what: "Up to three places where another field solved a problem like yours under a different name.", when: "You suspect somebody has already worked this out, somewhere you do not read." },
  "favor-loops": { what: "Small favours traded in a circle of two to four people. No money and no points.", when: "You need an hour of someone's skill and can give an hour of yours." },
  "pro-am": { what: "Researchers ask for data; skilled amateurs with equipment collect it and get the credit promised.", when: "You need observations from many places, or you own a good telescope and want it to count." },
  "outside-ear": { what: "A private talk with a senior researcher outside your circle. Neither of you sees a name unless both agree.", when: "Something at work is hard and you cannot ask anyone who knows your supervisor." },
  // Groups
  ledger: { what: "A shared record of who did what, checked by the others in the group.", when: "You want the author list to be settled long before the paper is." },
  governance: { what: "How your group decides: its rules, its votes, and a fair way through a dispute.", when: "A decision should belong to everybody, not to whoever wrote the last message." },
  bots: { what: "Small helpers that work inside a group chat. Every bot is labelled.", when: "Your group does the same chore every week." },
  workspaces: { what: "A private server for your group, with files, notebooks and code in one place.", when: "Your work is spread over five laptops and one of them is on holiday." },
  rulebooks: { what: "Default ownership shares for what your group makes, agreed by a vote.", when: "You want to settle who owns what before there is anything to argue about." },
  tickles: { what: "What-if questions and invented worlds. The group votes on which ideas become part of the story.", when: "The best conversation of the week started with “imagine if”." },
  // Research tools
  "missing-piece": { what: "You name the one thing you are stuck on, and we ask a few people who may know.", when: "One missing skill, dataset or answer is holding everything up." },
  replicate: { what: "Ask others to repeat a finding, or repeat one yourself and report what came out.", when: "You would like to know that a result holds before you build on it." },
  "dead-ends": { what: "A searchable board of things that did not work.", when: "You are about to try something, or have just spent a month finding out that it fails." },
  "paper-rooms": { what: "Rooms for one paper, and journal clubs that find a time everybody can make.", when: "You want to talk about a paper with people who have read it." },
  "has-anyone-tried": { what: "One question to many research groups at once. You get totals, never names.", when: "You want to know whether something was tried without telling the world you are asking." },
  "anomaly-drawer": { what: "A private drawer for results you cannot explain.", when: "Something odd happened twice. If someone else logs the same thing, you can both choose to be introduced." },
  "grant-shelf": { what: "Past grant applications, lent privately with the sensitive parts removed.", when: "You are applying to a scheme and have never seen an application that got funded." },
  "many-hands": { what: "One exact protocol, run by many labs, pooled into one study.", when: "Your question needs more samples than any one lab can collect." },
  "over-my-shoulder": { what: "A quick video call with someone who has used the same instrument.", when: "You are standing at the bench, it is not working, and nobody is around." },
  folklore: { what: "The unwritten rules of a lab, field or instrument, shown once enough insiders confirm them.", when: "You are new, and everyone assumes you already know." },
  "race-radar": { what: "A private warning when new work comes close to your draft. Your text never leaves your device.", when: "You are writing something up and would rather find out early." },
  "unfinished-business": { what: "Stalled projects, handed to someone who will finish them, with credit agreed first.", when: "Someone is leaving, or a good project is gathering dust." },
  "who-has-this-data": { what: "A search across what groups say they have. You see descriptions, never the data or the group.", when: "The dataset you need probably exists in somebody's freezer." },
  "traveling-analysis": { what: "Your code goes to the data. Its owners check the code, run it, and approve what comes back.", when: "The data cannot be shared, but your analysis can travel." },
  "pilot-match": { what: "Makers of research tools and labs willing to try them, with terms agreed first.", when: "You built a tool and need real users, or you would like to try one early." },
  // Trust and deals
  vault: { what: "A locked place for ideas. They are encrypted on your device before they are saved.", when: "You want to write an idea down and be able to show later that you had it." },
  seals: { what: "Proof that you had exactly this file, or this idea, at this time. Nobody sees what is in it.", when: "You may need to show later what you knew, and when." },
  "ip-registry": { what: "A page for what you made: when it existed, who worked on it, and what others may do with it.", when: "You are about to share something and want the record straight first." },
  payments: { what: "Your wallet, your groups' wallets, and monthly costs shared fairly.", when: "Your group pays for something together and one person keeps covering it." },
  escrow: { what: "An agreement with the price, the steps and the check written down before work starts.", when: "Money and work change hands between people who have not worked together before." },
  "neutral-ground": { what: "A sealed room where two groups compare data. Only results both sides approve leave it.", when: "You would learn a lot by comparing, and neither side wants to go first." },
  "settle-it": { what: "Turns a disagreement into a test both sides accept before seeing the result.", when: "You have had the same argument three times." },
  references: { what: "Private questions to people who worked in a lab. Everybody speaks under a one-off name.", when: "You have an offer and want to know what the place is really like." },
  "forgetful-referee": { what: "A neutral AI reads both sides' secrets, answers a few yes or no questions, then is erased.", when: "Both of you want to know whether your ideas overlap, and neither wants to show theirs." },
  "look-then-pay": { what: "Datasets and models whose claims are checked before the seller is paid.", when: "You want to buy a file and cannot inspect it first." },
  "blind-validation": { what: "An independent lab checks a result without knowing what you predicted.", when: "You want a confirmation nobody can call wishful." },
  "if-we-vanish": { what: "An encrypted deposit that reaches the people you name if your group stops checking in.", when: "People depend on your work and only two of you know how it runs." },
  "clean-title": { what: "A check of what something was built from, and whether the licences allow what you plan.", when: "You are about to use, publish or sell something with other people's work inside." },
  "human-hand": { what: "A record of which parts of a work people did, and which parts AI did.", when: "A journal or patent office will ask, and memory fades." },
  "idea-market": { what: "Sealed ideas with a public teaser, matched with people who could build them.", when: "You have an idea you will not build, or time to build and no idea." },
  // AI
  agents: { what: "Your own AI agent and what it may do. It is always labelled, and you approve what it sends.", when: "You want help drafting and reading, and still want the last word." },
  "group-assistant": { what: "One AI helper for the whole group. It reads only what the group allows.", when: "Someone asks “what did we decide about this?” every week." },
  "signed-skills": { what: "Instructions for AI assistants, written and signed by experts you can check.", when: "You want your assistant to do a task the way a specialist would." },
  "second-opinion": { what: "Your question goes to teammates first, then to experts whose papers show they know the topic. Free.", when: "You have an answer and are not quite sure of it." },
  "house-exam": { what: "Your group's own exam for AI models, with questions only you know the answers to.", when: "A new model comes out and you want evidence, not headlines." },
  score: { what: "One group's model, tested on another group's data. Neither side sees the other's files.", when: "You want an honest number for a model on data you cannot share." },
  "field-verdict": { what: "Which AI model does best in your field, judged blind by people who work in it.", when: "General rankings say nothing about your kind of question." },
  "fine-tuning-labs": { what: "Experts adapt a language model to your group's own work, with your data and your permission.", when: "Ready-made models keep missing what your field takes for granted." },
  "agent-passport": { what: "A public page that says who answers for an AI agent, and a limit on what it may spend.", when: "Your agent deals with other people and they need to know who is behind it." },
  "own-agent": { what: "Access keys for AI tools that cannot sign in by themselves.", when: "“Connect your AI” does not work with your tool." },
  "co-op-model": { what: "Several groups train one model together, under rules they all agreed to.", when: "No single group has enough data, and nobody wants to hand theirs over." },
  "near-miss": { what: "AI mistakes that almost caused trouble, turned into tests other teams can run.", when: "Your AI got something wrong and the next team should not find out the hard way." },
  "outside-testers": { what: "Specialists from outside try to find mistakes in your AI system, under rules you set.", when: "You have tested your model yourself and would like someone less polite to do it." },
  "connect-ai": { what: "Use Agora from the AI app you already have. It reads what you allow and drafts; you approve.", when: "You live in your AI app and want your network there too." },
  // Publishing
  "front-desk": { what: "A public desk for one paper, where readers can ask you anything.", when: "Readers keep e-mailing you the same three questions." },
  "cold-read": { what: "A stranger gets 60 seconds with your abstract, then writes down what they understood.", when: "Everyone who has read your abstract so far already knew what it was about." },
  publishing: { what: "Write papers with your group, post preprints, review in the open and run journals.", when: "You want one place from first draft to published page." },
  "making-of": { what: "The true story behind a paper, drafted from your group's own record.", when: "The paper hides how it really happened, and that is the good part." },
  // Destinations that are not in the tools list
  surveys: { what: "Quick polls for your group, and surveys for members in a field.", when: "You need more than three opinions." },
  secure: { what: "Private messages, encrypted on your device for the other person's device.", when: "What you are about to write is for one person only." },
  business: { what: "Pages for startups and companies, and a way for members to choose which may contact them.", when: "You represent a company, or you are open to hearing from one." },
};

/** Help articles that have another name than their tool. Every other tool's article has the tool's own name; the articles
 * themselves are not imported here, because the app shell loads this file. A test keeps this true. */
const HELP_NAMES: Record<string, string> = {
  vault: "idea-vault", opportunities: "missing-piece", replicate: "missing-piece", ledger: "contribution-ledger", agents: "ai-assistants",
  "group-assistant": "ai-assistants", payments: "wallet-and-split-plans", escrow: "deals", rosetta: "blind-spot-report", "pro-am": "pro-am-bridge",
  references: "lab-references", folklore: "folklore-file", "own-agent": "connect-your-ai", "making-of": "the-making-of",
  "human-hand": "human-hand-record", secure: "secure-messages", business: "organisations", "connect-ai": "connect-your-ai",
};
const NO_HELP = ["governance", "dead-ends"];
/** The help article with the common questions about a tool, or null. */
export function toolHelp(slug: string): string | null {
  return Object.hasOwn(TOOL_INTROS, slug) && !NO_HELP.includes(slug) ? `/help/${HELP_NAMES[slug] ?? slug}` : null;
}

/** The tool whose front page this is ("/seals"), or null on any other page ("/seals/abc", "/home"). */
export function toolRoot(pathname: string | null | undefined): string | null {
  const m = /^\/([a-z0-9-]+)\/?$/.exec(pathname ?? "");
  return m && Object.hasOwn(TOOL_INTROS, m[1]!) ? m[1]! : null;
}
