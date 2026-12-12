import type { TFunction } from "i18next";

import type { MasteryBand, SuggestedReason } from "./api";

export const MASTERY_BANDS: MasteryBand[] = ["weak", "developing", "strong"];

export const MASTERY_BAND_CLASS: Record<MasteryBand, string> = {
  weak: "fail",
  developing: "pending",
  strong: "pass",
};

export const SUGGESTED_REASONS: SuggestedReason[] = [
  "weak",
  "unpracticed",
  "developing",
  "refresh",
];

export function masteryBandLabel(t: TFunction, band: MasteryBand): string {
  return t(`progress.band.${band}`);
}

export function suggestedReasonLabel(
  t: TFunction,
  reason: SuggestedReason,
): string {
  return t(`progress.reason.${reason}`);
}
