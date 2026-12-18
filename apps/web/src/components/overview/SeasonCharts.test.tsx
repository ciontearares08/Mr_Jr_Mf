import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { TimelineDay, TimelineDetails } from "@/services/fieldData";
import SeasonCharts from "./SeasonCharts";

function makeDay(date: string, yieldVal: number, laiVal: number, pawVal: number): TimelineDay {
  return {
    date,
    stage_code: "Heading",
    zadoks: 55,
    grain_yield: { min: yieldVal - 200, median: yieldVal, max: yieldVal + 200 },
    lai: { min: laiVal - 0.3, median: laiVal, max: laiVal + 0.3 },
    biomass: { min: 500, median: 600, max: 700 },
    paw: { min: pawVal - 10, median: pawVal, max: pawVal + 10 },
  };
}

function makeDetails(overrides: Partial<TimelineDetails> = {}): TimelineDetails {
  return {
    field_id: 1,
    as_of: "2026-05-15",
    updated_at: "2026-05-15T10:00:00Z",
    stale: false,
    units: {
      grain_yield: "kg/ha",
      lai: "m²/m²",
      paw: "mm",
    },
    days: [
      makeDay("2026-05-01", 4000, 3.2, 110),
      makeDay("2026-05-15", 5200, 4.1, 95),
      makeDay("2026-06-01", 6800, 4.8, 80),
    ],
    ...overrides,
  };
}

describe("SeasonCharts", () => {
  it("renders chart titles, units, median/range legend, and demo-date reference line (NFR-05)", () => {
    render(<SeasonCharts details={makeDetails()} />);

    expect(
      screen.getByRole("heading", { name: "Through the Season" }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        /Line: median of the weather runs\. Band: lowest to highest run\./,
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/The amber line is the demo date\./),
    ).toBeInTheDocument();

    // Titles and explicit units for all three charts
    expect(screen.getByText("Predicted Yield")).toBeInTheDocument();
    expect(screen.getByText("kg/ha")).toBeInTheDocument();

    expect(screen.getByText("Leaf Area Index (LAI)")).toBeInTheDocument();
    expect(screen.getByText("m²/m²")).toBeInTheDocument();

    expect(
      screen.getByText("Plant Available Water (PAW)"),
    ).toBeInTheDocument();
    expect(screen.getByText("mm")).toBeInTheDocument();

    // ReferenceLine renders the "Demo date" label on each of the 3 charts
    expect(screen.getAllByText("Demo date")).toHaveLength(3);
  });

  it("omits the demo-date line notice when as_of is outside the season", () => {
    render(<SeasonCharts details={makeDetails({ as_of: "2026-08-01" })} />);

    expect(
      screen.getByText(
        /Line: median of the weather runs\. Band: lowest to highest run\./,
      ),
    ).toBeInTheDocument();
    expect(
      screen.queryByText(/The amber line is the demo date\./),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("Demo date")).not.toBeInTheDocument();
  });

  it("renders an empty-state message when there are no daily values", () => {
    render(<SeasonCharts details={makeDetails({ days: [] })} />);

    expect(
      screen.getByText("The newest run has no daily values to draw."),
    ).toBeInTheDocument();
  });
});
