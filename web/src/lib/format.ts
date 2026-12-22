/** Whole paise in, Indian-style rupees out. Never uses fractions. */
export function rupees(paise: number): string {
  const whole = Math.trunc(paise / 100);
  const rest = Math.abs(paise % 100);
  return `₹${whole.toLocaleString("en-IN")}${rest ? `.${String(rest).padStart(2, "0")}` : ""}`;
}

/** Reads "1,250.50" as 125050 paise by moving digits, not by multiplying fractions. */
export function toPaise(text: string): number | null {
  const match = /^(\d{1,10})(?:\.(\d{1,2}))?$/.exec(text.replace(/[,\s₹]/g, ""));
  if (!match) return null;
  const paise = Number(match[1] + (match[2] ?? "").padEnd(2, "0"));
  return paise > 0 ? paise : null;
}

export const percent = (value: number | null) => (value === null ? "n/a" : `${(value * 100).toFixed(1)}%`);

export const GUARDS: Record<string, string> = {
  authentication: "Login", amount_limit: "Amount limit", approval: "Approval",
};
