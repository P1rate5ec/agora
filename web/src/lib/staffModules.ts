/** Modules with something on /feature-queues (navigation imports this, so it stays free of the API client). */
export const QUEUE_MODULES = ["agents", "anomaly", "bots", "business", "coldread", "favorloops", "fieldverdict", "folklore", "frontdesk", "ftlabs", "outsideear",
  "paperrooms", "payments", "proam", "publishing", "raceradar", "settleit", "signedskills", "surveys", "tickles", "workspaces"] as const;
export type QueueModule = (typeof QUEUE_MODULES)[number];
