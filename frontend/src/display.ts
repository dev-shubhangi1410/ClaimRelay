const statusLabels: Record<string, string> = {
  ADDITIONAL_INFORMATION_REQUIRED: "Needs more information",
  POTENTIALLY_ELIGIBLE: "Potentially eligible",
  APPLICATION_PREPARED: "Draft prepared",
  DISCOVERED: "Discovered",
  BLOCKED: "Blocked",
  READY: "Ready",
  REJECTED: "Rejected",
  VERIFIED: "Reviewed",
  AWAITING_REVIEW: "Needs review",
  name_mismatch: "Name mismatch",
};

export function displayLabel(value: string): string {
  return statusLabels[value] ?? value.replaceAll("_", " ").toLowerCase().replace(/^./, (letter) => letter.toUpperCase());
}
