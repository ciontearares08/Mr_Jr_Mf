import { act, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type {
  SatelliteSeries,
  TimelineDetails,
  TrendsPage,
} from "@/services/fieldData";
import FieldTrends from "./FieldTrends";

const mockGetTrendsPage = vi.fn<(fieldId: string) => Promise<TrendsPage>>();
const mockGetSatellite = vi.fn<(fieldId: string) => Promise<SatelliteSeries>>();

vi.mock("@/services/fieldData", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/services/fieldData")>();
  return {
    ...actual,
    getTrendsPage: (fieldId: string) => mockGetTrendsPage(fieldId),
    getSatellite: (fieldId: string) => mockGetSatellite(fieldId),
  };
});

function makeDetails(overrides: Partial<TimelineDetails> = {}): TimelineDetails {
  return {
    field_id: 7,
    as_of: "2026-05-15",
    updated_at: "2026-05-15T10:00:00Z",
    stale: false,
    units: {
      grain_yield: "kg/ha",
      lai: "m²/m²",
      paw: "mm",
    },
    days: [
      {
        date: "2026-05-01",
        stage_code: "StemElongation",
        zadoks: 32,
        lai: { min: 2.5, median: 2.8, max: 3.1 },
        biomass: { min: 400, median: 450, max: 500 },
        grain_yield: { min: 0, median: 0, max: 0 },
        paw: { min: 90, median: 100, max: 110 },
        biomass_n: { min: 10, median: 12, max: 14 },
        grain_n: { min: 0, median: 0, max: 0 },
        paw_layers: [
          { min: 15, median: 18, max: 20 },
          { min: 20, median: 22, max: 25 },
        ],
        temp_c: 13.4,
        rain_mm: 2.5,
      },
      {
        date: "2026-05-15",
        stage_code: "Heading",
        zadoks: 55,
        lai: { min: 3.8, median: 4.1, max: 4.4 },
        biomass: { min: 650, median: 700, max: 760 },
        grain_yield: { min: 1200, median: 1400, max: 1600 },
        paw: { min: 80, median: 90, max: 100 },
        biomass_n: { min: 14, median: 16, max: 18 },
        grain_n: { min: 2, median: 3, max: 4 },
        paw_layers: [
          { min: 12, median: 15, max: 17 },
          { min: 18, median: 20, max: 23 },
        ],
        temp_c: 16.1,
        rain_mm: 0,
      },
    ],
    ...overrides,
  };
}

function renderTrends(fieldId = "7") {
  return render(
    <MemoryRouter initialEntries={[`/fields/${fieldId}/trends`]}>
      <Routes>
        <Route path="/fields/:id/trends" element={<FieldTrends />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("FieldTrends", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders APSIM, Sentinel-2, and DMI source labels and units with satellite data (NFR-05, NFR-06)", async () => {
    mockGetTrendsPage.mockResolvedValue({
      details: makeDetails(),
      pending_job: null,
    });
    mockGetSatellite.mockResolvedValue({
      observations: [
        { date: "2026-05-01", ndvi: 0.62, ndre: 0.41, reci: 2.1, ndwi: 0.25 },
        { date: "2026-05-15", ndvi: 0.78, ndre: 0.55, reci: 3.0, ndwi: 0.31 },
      ],
      complete: true,
      updated_at: "2026-05-15T11:00:00Z",
      ndvi_map_available: false,
      ndvi_ramp: [],
    });

    const { container } = renderTrends();

    expect(
      await screen.findByText("Modelled LAI vs Sentinel-2 NDVI"),
    ).toBeInTheDocument();

    // Explicit source attribution (NFR-06) & units (NFR-05)
    expect(
      screen.getByText(
        /APSIM crop and soil estimates, Sentinel-2 NDVI and DMI weather\./,
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "APSIM Leaf Area Index (m²/m²) next to clear-sky Sentinel-2 NDVI",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText("APSIM estimates, the median over the weather runs"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("APSIM nitrogen in the biomass and in the grain (g/m²)"),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "APSIM estimate of the plant available water in each layer (mm), not a sensor reading",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "DMI daily mean temperature (°C) and rain (mm) up to the demo date",
      ),
    ).toBeInTheDocument();

    // Wait for satellite observations to load and verify no fallback warning is shown
    await waitFor(() => {
      expect(
        screen.queryByText(/only the APSIM LAI shows/i),
      ).not.toBeInTheDocument();
    });

    // Rendered chart legends distinguish APSIM, Sentinel-2, and DMI series (NFR-05, NFR-06)
    expect(screen.getByText("APSIM LAI (m²/m²)")).toBeInTheDocument();
    expect(screen.getByText("Sentinel-2 NDVI")).toBeInTheDocument();
    expect(screen.getByText("Mean temp (°C)")).toBeInTheDocument();
    expect(screen.getByText("Rainfall (mm)")).toBeInTheDocument();

    // Verify both clear-sky Sentinel-2 NDVI points are actually plotted on the chart
    expect(container.querySelectorAll(".recharts-line-dot")).toHaveLength(2);
  });

  it("shows fallback notice when Sentinel-2 loading fails (NFR-02, FR-15)", async () => {
    mockGetTrendsPage.mockResolvedValue({
      details: makeDetails(),
      pending_job: null,
    });
    mockGetSatellite.mockRejectedValue(new Error("Sentinel service unavailable"));

    renderTrends();

    expect(
      await screen.findByText(
        "The Sentinel-2 data did not load, so only the APSIM LAI shows.",
      ),
    ).toBeInTheDocument();
  });

  it("shows empty-state notice when no clear Sentinel-2 observations exist", async () => {
    mockGetTrendsPage.mockResolvedValue({
      details: makeDetails(),
      pending_job: null,
    });
    const satellitePromise = Promise.resolve<SatelliteSeries>({
      observations: [],
      complete: true,
      updated_at: null,
      ndvi_map_available: false,
      ndvi_ramp: [],
    });
    mockGetSatellite.mockReturnValue(satellitePromise);

    renderTrends();

    await waitFor(() => {
      expect(mockGetSatellite).toHaveBeenCalledWith("7");
    });
    await act(async () => {
      await satellitePromise;
    });

    expect(
      await screen.findByText(
        "No clear Sentinel-2 day is stored for this field yet, so only the APSIM LAI shows.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.queryByText(
        "The Sentinel-2 data did not load, so only the APSIM LAI shows.",
      ),
    ).not.toBeInTheDocument();
  });

  it("shows missing-data fallbacks when nitrogen, soil water layers, and DMI weather are absent", async () => {
    const details = makeDetails({
      days: [
        {
          date: "2026-05-01",
          stage_code: "Heading",
          zadoks: 55,
          lai: { min: 3, median: 3.5, max: 4 },
          biomass: { min: 500, median: 550, max: 600 },
          grain_yield: { min: 1000, median: 1200, max: 1400 },
          paw: { min: 80, median: 90, max: 100 },
          biomass_n: null,
          grain_n: null,
          paw_layers: null,
          temp_c: null,
          rain_mm: null,
        },
      ],
    });

    mockGetTrendsPage.mockResolvedValue({ details, pending_job: null });
    mockGetSatellite.mockResolvedValue({
      observations: [],
      complete: true,
      updated_at: null,
      ndvi_map_available: false,
      ndvi_ramp: [],
    });

    renderTrends();

    expect(
      await screen.findByText("This simulation has no nitrogen data."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("This simulation has no soil water per layer."),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "No DMI weather is stored for this field's season yet.",
      ),
    ).toBeInTheDocument();
  });
});
