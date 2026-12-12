import type { TFunction } from "i18next";

import type { MasteryBand } from "../api";
import { MASTERY_BAND_CLASS, masteryBandLabel } from "../progress";

export function MasteryBadge({
  band,
  t,
  testId,
}: {
  band: MasteryBand;
  t: TFunction;
  testId?: string;
}) {
  return (
    <span
      className={`badge ${MASTERY_BAND_CLASS[band]}`}
      data-testid={testId}
    >
      {masteryBandLabel(t, band)}
    </span>
  );
}
