import type { TFunction } from "i18next";

import type { MasteryBand, SuggestedReason } from "./api";

export const MASTERY_BAND_CLASS: Record<MasteryBand, string> = {
  weak: "fail",
  developing: "pending",
  strong: "pass",
};

export function masteryBandLabel(t: TFunction, band: MasteryBand): string {
  return t(`progress.band.${band}`);
}

export function suggestedReasonLabel(
  t: TFunction,
  reason: SuggestedReason,
): string {
  return t(`progress.reason.${reason}`);
}
