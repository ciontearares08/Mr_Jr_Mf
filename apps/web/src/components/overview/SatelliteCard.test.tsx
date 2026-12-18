import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { useSatellite } from "@/hooks/useSatellite";
import type {
  OverviewSatellite,
  SatelliteObservation,
  SatelliteSeries,
} from "@/services/fieldData";
import { ApiError } from "@/services/fields";
import SatelliteCard from "./SatelliteCard";

const mockGetSatellite = vi.fn<(fieldId: string) => Promise<SatelliteSeries>>();

vi.mock("@/services/fieldData", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/services/fieldData")>();
  return {
    ...actual,
    getSatellite: (fieldId: string) => mockGetSatellite(fieldId),
  };
});

/* The overview page loads the series with useSatellite and passes it to the
  card, so the tests do the same and cover the real loading and retry code. */
function SatelliteCardOnPage({
  overviewSatellite = null,
  selectedDate = null,
}: {
  overviewSatellite?: OverviewSatellite | null;
  selectedDate?: string | null;
}) {
  const loaded = useSatellite("9");
  return (
    <SatelliteCard
      loaded={loaded}
      selectedDate={selectedDate}
      overviewSatellite={overviewSatellite}
    />
  );
}

function series(
  observations: SatelliteObservation[],
  complete = true,
): SatelliteSeries {
  return {
    observations,
    complete,
    updated_at: observations.length > 0 ? "2026-05-12T12:00:00Z" : null,
    ndvi_map_available: false,
    ndvi_ramp: [],
  };
}

function overviewSatellite(
  patch: Partial<OverviewSatellite> = {},
): OverviewSatellite {
  return {
    updated_at: "2026-05-12T00:00:00Z",
    stale: false,
    observed_on: "2026-05-12",
    mean_ndvi: 0.74,
    consistency: "behind_model",
    weakest_area: null,
    legend: [],
    ndvi_image_url: null,
    true_color_image_url: null,
    image_bounds: [
      [55.6, 12.5],
      [55.7, 12.6],
    ],
    ...patch,
  };
}

describe("SatelliteCard", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders Sentinel-2 attribution, all four indices, and non-colour check badge (NFR-05, NFR-06)", async () => {
    mockGetSatellite.mockResolvedValue(
      series([
        { date: "2026-05-12", ndvi: 0.74, ndre: 0.51, reci: 2.85, ndwi: null },
      ]),
    );

    render(<SatelliteCardOnPage overviewSatellite={overviewSatellite()} />);

    expect(await screen.findByText("12 May 2026")).toBeInTheDocument();

    // Non-colour text status badge and explanatory check text (NFR-05)
    expect(screen.getByText("Behind model")).toBeInTheDocument();
    expect(
      screen.getByText(
        /Recent satellite greenness is lower than expected for the simulated canopy\. Means over the field from Sentinel-2\./,
      ),
    ).toBeInTheDocument();

    // Index labels, values, and explicit missing value text
    expect(screen.getByText("NDVI")).toBeInTheDocument();
    expect(screen.getByText("0.74")).toBeInTheDocument();
    expect(screen.getByText("NDRE")).toBeInTheDocument();
    expect(screen.getByText("0.51")).toBeInTheDocument();
    expect(screen.getByText("RECI")).toBeInTheDocument();
    expect(screen.getByText("2.85")).toBeInTheDocument();
    expect(screen.getByText("NDWI")).toBeInTheDocument();
    expect(screen.getByText("No value")).toBeInTheDocument();
  });

  it("marks a stale check with a text note (FR-15, NFR-05)", async () => {
    mockGetSatellite.mockResolvedValue(
      series([
        { date: "2026-04-01", ndvi: 0.7, ndre: 0.5, reci: 2.5, ndwi: 0.1 },
      ]),
    );

    render(
      <SatelliteCardOnPage
        overviewSatellite={overviewSatellite({
          observed_on: "2026-04-01",
          stale: true,
          consistency: "not_enough_data",
        })}
      />,
    );

    expect(await screen.findByText("Not enough data")).toBeInTheDocument();
    expect(
      screen.getByText(/The latest clear image is more than 21 days old\./),
    ).toBeInTheDocument();
  });

  it("shows no simulation check for an older date picked on the map timeline", async () => {
    mockGetSatellite.mockResolvedValue(
      series([
        { date: "2026-04-20", ndvi: 0.6, ndre: 0.4, reci: 2.1, ndwi: 0.1 },
        { date: "2026-05-12", ndvi: 0.74, ndre: 0.51, reci: 2.85, ndwi: 0.2 },
      ]),
    );

    render(
      <SatelliteCardOnPage
        overviewSatellite={overviewSatellite()}
        selectedDate="2026-04-20"
      />,
    );

    expect(await screen.findByText("20 April 2026")).toBeInTheDocument();
    expect(screen.getByText("0.60")).toBeInTheDocument();
    expect(screen.queryByText("Behind model")).not.toBeInTheDocument();
    expect(
      screen.queryByText(/Recent satellite greenness/),
    ).not.toBeInTheDocument();
  });

  it("shows empty-state and in-progress download note when incomplete (NFR-02, NFR-07)", async () => {
    mockGetSatellite.mockResolvedValue(series([], false));

    render(<SatelliteCardOnPage />);

    expect(
      await screen.findByText("No satellite image yet."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("More images are being downloaded."),
    ).toBeInTheDocument();
  });

  it("shows error with retry notice on 5xx failure (NFR-02)", async () => {
    mockGetSatellite.mockRejectedValue(new ApiError("Upstream gateway error", 502));

    render(<SatelliteCardOnPage />);

    expect(
      await screen.findByText(
        /Could not load the satellite images\. Upstream gateway error\. Trying again in a few seconds\./,
      ),
    ).toBeInTheDocument();
  });

  it("shows error without retry notice on 4xx client failure (NFR-02)", async () => {
    mockGetSatellite.mockRejectedValue(new ApiError("Field not found", 404));

    render(<SatelliteCardOnPage />);

    const message = await screen.findByText(
      /Could not load the satellite images\. Field not found\./,
    );
    expect(message).toBeInTheDocument();
    expect(message.textContent).not.toMatch(/Trying again/i);
  });
});
