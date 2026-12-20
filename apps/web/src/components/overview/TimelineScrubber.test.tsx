import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { DEFAULT_NDVI_RAMP } from "@/lib/ndvi";
import type { SatelliteObservation } from "@/services/fieldData";
import { TimelineScrubber } from "./NdviHeroMap";

const observations: SatelliteObservation[] = [
  { date: "2026-04-01", ndvi: 0.7, ndre: 0.5, reci: 2.5, ndwi: 0.1 },
  { date: "2026-04-20", ndvi: 0.6, ndre: 0.4, reci: 2.1, ndwi: 0.1 },
];

function renderScrubber(complete: boolean, waiting: boolean) {
  render(
    <TimelineScrubber
      observations={observations}
      selectedDate="2026-04-20"
      onSelectDate={() => {}}
      ramp={DEFAULT_NDVI_RAMP}
      complete={complete}
      waiting={waiting}
      reducedMotion
      playing={false}
      onPlayingChange={() => {}}
      variant="card"
    />,
  );
}

describe("TimelineScrubber download note", () => {
  it("shows a spinner while the page still loads again", () => {
    renderScrubber(false, true);

    expect(screen.getByText("More images downloading")).toBeInTheDocument();
    expect(screen.getByRole("status")).toBeInTheDocument();
  });

  it("stops the spinner once the page has stopped loading again", () => {
    renderScrubber(false, false);

    expect(
      screen.getByText("Some images not downloaded. Reload later"),
    ).toBeInTheDocument();
    expect(screen.queryByText("More images downloading")).toBeNull();
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("shows no note when every image is downloaded", () => {
    renderScrubber(true, false);

    expect(screen.queryByText("More images downloading")).toBeNull();
    expect(screen.queryByText(/Some images not downloaded/)).toBeNull();
  });
});
