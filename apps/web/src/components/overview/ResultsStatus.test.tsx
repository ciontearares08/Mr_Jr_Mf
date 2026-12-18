import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { FieldRead, JobRead } from "@/services/fields";
import {
  PendingJobNote,
  ReloadErrorNote,
  ResultsPlaceholder,
} from "./ResultsStatus";

const mockGetField = vi.fn<(fieldId: string) => Promise<FieldRead>>();
const mockQueueFieldJob = vi.fn<(fieldId: number) => Promise<JobRead>>();

vi.mock("@/services/fields", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/services/fields")>();
  return {
    ...actual,
    getField: (fieldId: string) => mockGetField(fieldId),
    queueFieldJob: (fieldId: number) => mockQueueFieldJob(fieldId),
  };
});

function makeField(role: FieldRead["role"]): FieldRead {
  return {
    id: 42,
    name: "North Field",
    geometry: {
      type: "Polygon",
      coordinates: [
        [
          [10.0, 56.0],
          [10.1, 56.0],
          [10.1, 56.1],
          [10.0, 56.0],
        ],
      ],
    },
    area_ha: 12.5,
    sowing_date: "2025-09-20",
    sowing_window: null,
    role,
  };
}

describe("ResultsStatus", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  describe("ResultsPlaceholder", () => {
    it("renders nothing when results are ready", () => {
      const { container } = render(
        <ResultsPlaceholder result={{ status: "ready", data: {} }} what="overview" />,
      );
      expect(container).toBeEmptyDOMElement();
    });

    it("shows waiting note without start button while initial job is running", () => {
      render(
        <ResultsPlaceholder
          result={{
            status: "no_results",
            message: "A simulation is queued.",
            waiting: true,
          }}
          what="overview"
          fieldId="42"
        />,
      );

      expect(
        screen.getByText("No predictions for this field yet"),
      ).toBeInTheDocument();
      expect(
        screen.getByText(
          /A simulation is queued\. This page fills in by itself when the run is done\./,
        ),
      ).toBeInTheDocument();
      expect(
        screen.queryByRole("button", { name: "Start simulation" }),
      ).not.toBeInTheDocument();
    });

    it("lets field owners start a simulation when no job is waiting", async () => {
      mockGetField.mockResolvedValue(makeField("owner"));
      mockQueueFieldJob.mockResolvedValue({
        id: "job-1",
        field_id: 42,
        status: "queued",
        error: null,
        created_at: "2026-05-15T10:00:00Z",
        finished_at: null,
        runs: [],
      });

      render(
        <ResultsPlaceholder
          result={{
            status: "no_results",
            message: "The last run failed.",
            waiting: false,
          }}
          what="overview"
          fieldId="42"
        />,
      );

      const startButton = await screen.findByRole("button", {
        name: "Start simulation",
      });
      fireEvent.click(startButton);

      await waitFor(() => {
        expect(mockQueueFieldJob).toHaveBeenCalledWith(42);
      });
    });

    it("hides the start button for viewers", async () => {
      const fieldPromise = Promise.resolve(makeField("viewer"));
      mockGetField.mockReturnValue(fieldPromise);

      render(
        <ResultsPlaceholder
          result={{
            status: "no_results",
            message: "No simulation finished yet.",
            waiting: false,
          }}
          what="overview"
          fieldId="42"
        />,
      );

      await waitFor(() => {
        expect(mockGetField).toHaveBeenCalledWith("42");
      });
      await act(async () => {
        await fieldPromise;
      });
      expect(
        screen.queryByRole("button", { name: "Start simulation" }),
      ).not.toBeInTheDocument();
    });

    it("renders destructive error alert with navigation back to My Fields", () => {
      render(
        <MemoryRouter>
          <ResultsPlaceholder
            result={{ status: "error", message: "Server timed out." }}
            what="overview"
          />
        </MemoryRouter>,
      );

      expect(
        screen.getByText("Could not load the overview"),
      ).toBeInTheDocument();
      expect(screen.getByText("Server timed out.")).toBeInTheDocument();
      expect(
        screen.getByRole("link", { name: "Back to My Fields" }),
      ).toHaveAttribute("href", "/fields");
    });
  });

  describe("ReloadErrorNote", () => {
    it("explains that stale cached data stays visible while retrying (NFR-02)", () => {
      render(<ReloadErrorNote message="Network error." />);

      expect(
        screen.getByText("Could not update this page"),
      ).toBeInTheDocument();
      expect(
        screen.getByText(
          /Network error\. This page shows the last data that loaded and tries again in a few seconds\./,
        ),
      ).toBeInTheDocument();
    });
  });

  describe("PendingJobNote", () => {
    it("shows updating status banner while a newer job is running (NFR-07)", () => {
      render(
        <PendingJobNote
          job={{
            id: "job-2",
            status: "running",
            error: null,
            demo_date: "2026-05-15",
            created_at: "2026-05-15T10:00:00Z",
          }}
          fieldId="42"
        />,
      );

      expect(
        screen.getByText("Updating the predictions for 15 May 2026"),
      ).toBeInTheDocument();
      expect(
        screen.getByText(
          /This page shows the last run that finished and updates by itself when the new one is done\./,
        ),
      ).toBeInTheDocument();
    });

    it("shows failure banner and owner retry button without replacing finished results (FR-15, NFR-07)", async () => {
      mockGetField.mockResolvedValue(makeField("owner"));

      render(
        <PendingJobNote
          job={{
            id: "job-3",
            status: "failed",
            error: "APSIM worker crashed.",
            demo_date: "2026-05-15",
            created_at: "2026-05-15T10:00:00Z",
          }}
          fieldId="42"
        />,
      );

      expect(
        screen.getByText("The newest run for 15 May 2026 failed"),
      ).toBeInTheDocument();
      expect(
        screen.getByText(
          /APSIM worker crashed\. This page shows the last run that finished\./,
        ),
      ).toBeInTheDocument();
      expect(
        await screen.findByRole("button", { name: "Retry simulation" }),
      ).toBeInTheDocument();
    });
  });
});
