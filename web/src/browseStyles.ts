/** Styles the browse views share, in one place so the run, experiment and comparison views read as one surface. */
export const sectionLabel = {
  fontSize: 11,
  fontWeight: 600,
  letterSpacing: ".07em",
  textTransform: "uppercase",
  color: "#9097A1",
} as const;

export const mono = { fontFamily: "'JetBrains Mono', ui-monospace, Menlo, monospace", fontSize: 12 } as const;

/** Text a record stored, kept exactly as written: line breaks and spacing stay, long unbroken values wrap. */
export const recordedText = { m: 0, fontSize: 12.5, whiteSpace: "pre-wrap", overflowWrap: "anywhere", fontFamily: mono.fontFamily } as const;
