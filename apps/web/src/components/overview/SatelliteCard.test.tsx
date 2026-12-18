import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { SatelliteSeries } from "@/services/fieldData";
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

describe("SatelliteCard", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders Sentinel-2 attribution, all four indices, and non-colour check badge (NFR-05, NFR-06)", async () => {
    mockGetSatellite.mockResolvedValue({
      observations: [
        { date: "2026-05-12", ndvi: 0.74, ndre: 0.51, reci: 2.85, ndwi: null },
      ],
      complete: true,
      updated_at: "2026-05-12T12:00:00Z",
      check: { status: "lower" },
    });

    render(<SatelliteCard fieldId="9" />);

    expect(await screen.findByText("12 May 2026")).toBeInTheDocument();

    // Non-colour text status badge and explanatory check text (NFR-05)
    expect(screen.getByText("Lower")).toBeInTheDocument();
    expect(
      screen.getByText(
        /The image is lower than the simulation\. Means over the field from Sentinel-2\./,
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

  it("shows empty-state and in-progress download note when incomplete (NFR-02, NFR-07)", async () => {
    mockGetSatellite.mockResolvedValue({
      observations: [],
      complete: false,
      updated_at: null,
      check: null,
    });

    render(<SatelliteCard fieldId="9" />);

    expect(
      await screen.findByText("No satellite image yet."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("More images are being downloaded."),
    ).toBeInTheDocument();
  });

  it("shows error with retry notice on 5xx failure (NFR-02)", async () => {
    mockGetSatellite.mockRejectedValue(new ApiError("Upstream gateway error", 502));

    render(<SatelliteCard fieldId="9" />);

    expect(
      await screen.findByText(
        /Could not load the satellite images\. Upstream gateway error\. Trying again in a few seconds\./,
      ),
    ).toBeInTheDocument();
  });

  it("shows error without retry notice on 4xx client failure (NFR-02)", async () => {
    mockGetSatellite.mockRejectedValue(new ApiError("Field not found", 404));

    render(<SatelliteCard fieldId="9" />);

    const message = await screen.findByText(
      /Could not load the satellite images\. Field not found\./,
    );
    expect(message).toBeInTheDocument();
    expect(message.textContent).not.toMatch(/Trying again/i);
  });
});
