import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Overview } from "@/services/fieldData";
import WeatherCard from "./WeatherCard";

type WeatherData = NonNullable<Overview["weather"]>;

function makeWeather(overrides: Partial<WeatherData> = {}): WeatherData {
  return {
    date: "2026-05-15",
    condition: "partly_cloudy",
    temp_c: 14.6,
    temp_min_c: 9.2,
    temp_max_c: 19.8,
    rain_mm: 3.4,
    wind_ms: 5.1,
    humidity_pct: 68.4,
    stale: false,
    updated_at: "2026-05-15T08:00:00Z",
    ...overrides,
  };
}

describe("WeatherCard", () => {
  it("renders DMI source label, metric labels, and units (NFR-05, NFR-06)", () => {
    render(<WeatherCard weather={makeWeather()} asOf="2026-05-15" />);

    expect(screen.getByText("Weather")).toBeInTheDocument();
    expect(screen.getByText("DMI meteorological data")).toBeInTheDocument();

    expect(screen.getByText("Temperature")).toBeInTheDocument();
    expect(screen.getByText("14.6 °C")).toBeInTheDocument();
    expect(screen.getByText("9.2° / 19.8°")).toBeInTheDocument();

    expect(screen.getByText("Rainfall")).toBeInTheDocument();
    expect(screen.getByText("3.4 mm")).toBeInTheDocument();

    expect(screen.getByText("Wind")).toBeInTheDocument();
    expect(screen.getByText("5.1 m/s")).toBeInTheDocument();

    expect(screen.getByText("Humidity")).toBeInTheDocument();
    expect(screen.getByText("68 %")).toBeInTheDocument();

    expect(screen.queryByText(/Outdated/i)).not.toBeInTheDocument();
  });

  it("shows non-colour text Outdated badge when weather is stale (FR-15, NFR-05)", () => {
    render(
      <WeatherCard
        weather={makeWeather({ date: "2026-05-10", stale: true })}
        asOf="2026-05-15"
      />,
    );

    expect(screen.getByText("Outdated (10 May 2026)")).toBeInTheDocument();
  });

  it("renders Unavailable for null wind and humidity fields (NFR-02)", () => {
    render(
      <WeatherCard
        weather={makeWeather({ wind_ms: null, humidity_pct: null })}
        asOf="2026-05-15"
      />,
    );

    expect(screen.getAllByText("Unavailable")).toHaveLength(2);
  });

  it("renders missing-data message when weather is null (NFR-02, NFR-06)", () => {
    render(<WeatherCard weather={null} asOf="2026-05-15" />);

    expect(screen.getByText("DMI meteorological data")).toBeInTheDocument();
    expect(
      screen.getByText(
        "No DMI weather data is available for 15 May 2026 yet.",
      ),
    ).toBeInTheDocument();
  });
});
