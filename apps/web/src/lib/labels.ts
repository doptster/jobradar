/** Names for practice categories (prep bank, mock questions). */
export const CATEGORY: Record<string, string> = { dsa: "Coding", system_design: "System design", behavioural: "Behavioural", leadership: "Leadership" };

/** Background for a 1-5 practice score: 4-5 good, 3 acceptable, 1-2 needs work. */
export const scoreTone = (n: number) => (n >= 4 ? "bg-good" : n === 3 ? "bg-ok" : "bg-red-500");
