import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type {
  FieldEventCreate,
  FieldEventCreated,
  FieldEventDeleted,
  FieldEventRead,
} from "@/services/events";
import type { FieldRead, JobRead } from "@/services/fields";
import FieldActions from "./FieldActions";

const mockGetField = vi.fn<(fieldId: string) => Promise<FieldRead>>();
const mockGetDemoDate = vi.fn<() => Promise<string>>();
const mockGetJob = vi.fn<(jobId: string) => Promise<JobRead>>();
const mockListFieldEvents = vi.fn<(fieldId: string) => Promise<FieldEventRead[]>>();
const mockCreateFieldEvent = vi.fn<
  (fieldId: string, body: FieldEventCreate) => Promise<FieldEventCreated>
>();
const mockDeleteFieldEvent = vi.fn<
  (fieldId: string, eventId: number) => Promise<FieldEventDeleted>
>();

vi.mock("@/services/fields", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/services/fields")>();
  return {
    ...actual,
    getField: (fieldId: string) => mockGetField(fieldId),
    getDemoDate: () => mockGetDemoDate(),
    getJob: (jobId: string) => mockGetJob(jobId),
  };
});

vi.mock("@/services/events", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/services/events")>();
  return {
    ...actual,
    listFieldEvents: (fieldId: string) => mockListFieldEvents(fieldId),
    createFieldEvent: (fieldId: string, body: FieldEventCreate) =>
      mockCreateFieldEvent(fieldId, body),
    deleteFieldEvent: (fieldId: string, eventId: number) =>
      mockDeleteFieldEvent(fieldId, eventId),
  };
});

function makeField(role: FieldRead["role"]): FieldRead {
  return {
    id: 5,
    name: "South Plot",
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
    area_ha: 8.2,
    sowing_date: "2025-09-25",
    sowing_window: null,
    role,
  };
}

const SAMPLE_EVENTS: FieldEventRead[] = [
  {
    id: 101,
    field_id: 5,
    type: "irrigation",
    date: "2026-05-10",
    amount: 25,
    unit: "mm",
    created_by_email: "farmer@example.com",
    created_at: "2026-05-10T09:00:00Z",
  },
  {
    id: 102,
    field_id: 5,
    type: "fertiliser",
    date: "2026-05-20",
    amount: 80,
    unit: "kg N/ha",
    created_by_email: "farmer@example.com",
    created_at: "2026-05-10T09:05:00Z",
  },
];

function renderActions(fieldId = "5") {
  return render(
    <MemoryRouter initialEntries={[`/fields/${fieldId}/actions`]}>
      <Routes>
        <Route path="/fields/:id/actions" element={<FieldActions />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("FieldActions", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockGetDemoDate.mockResolvedValue("2026-05-15");
    mockListFieldEvents.mockResolvedValue(SAMPLE_EVENTS);
  });

  it("shows owner form with unit labels, recorded actions, and live job status banner on submit (NFR-05, NFR-07)", async () => {
    mockGetField.mockResolvedValue(makeField("owner"));
    mockCreateFieldEvent.mockResolvedValue({
      id: 103,
      field_id: 5,
      type: "fertiliser",
      date: "2026-05-15",
      amount: 60,
      unit: "kg N/ha",
      created_by_email: "farmer@example.com",
      created_at: "2026-05-15T10:00:00Z",
      job_id: "job-abc",
    });
    mockGetJob.mockResolvedValue({
      id: "job-abc",
      field_id: 5,
      status: "running",
      error: null,
      created_at: "2026-05-15T10:00:00Z",
      finished_at: null,
      runs: [],
    });

    renderActions();

    expect(await screen.findByText("Log an action")).toBeInTheDocument();

    // Units in recorded table and non-colour badge for dates after demo date
    expect(screen.getByText("25 mm")).toBeInTheDocument();
    expect(screen.getByText("80 kg N/ha")).toBeInTheDocument();
    expect(screen.getByText("After demo date")).toBeInTheDocument();

    // Switching action type updates the unit label (NFR-05)
    expect(screen.getByLabelText("Amount (mm)")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Action type"), {
      target: { value: "fertiliser" },
    });
    const amountInput = screen.getByLabelText("Amount (kg N/ha)");
    expect(amountInput).toBeInTheDocument();

    fireEvent.change(amountInput, { target: { value: "60" } });
    fireEvent.click(screen.getByRole("button", { name: "Save action" }));

    await waitFor(() => {
      expect(mockCreateFieldEvent).toHaveBeenCalledWith("5", {
        type: "fertiliser",
        date: "2026-05-15",
        amount: 60,
      });
    });

    // Live simulation status banner (NFR-07)
    expect(await screen.findByText("Updating predictions")).toBeInTheDocument();
    expect(
      screen.getByText(
        /Previous predictions are not marked as updated until it finishes\./,
      ),
    ).toBeInTheDocument();
  });

  it("renders Predictions updated banner when the queued job finishes (NFR-07)", async () => {
    mockGetField.mockResolvedValue(makeField("owner"));
    mockCreateFieldEvent.mockResolvedValue({
      ...SAMPLE_EVENTS[0],
      job_id: "job-done",
    });
    mockGetJob.mockResolvedValue({
      id: "job-done",
      field_id: 5,
      status: "done",
      error: null,
      created_at: "2026-05-15T10:00:00Z",
      finished_at: "2026-05-15T10:01:00Z",
      runs: [],
    });

    renderActions();

    const amountInput = await screen.findByLabelText("Amount (mm)");
    fireEvent.change(amountInput, { target: { value: "20" } });
    fireEvent.click(screen.getByRole("button", { name: "Save action" }));

    expect(await screen.findByText("Predictions updated")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "View updated overview" }),
    ).toHaveAttribute("href", "/fields/5");
  });

  it("renders failure banner without replacing previous results when the job fails (NFR-07)", async () => {
    mockGetField.mockResolvedValue(makeField("owner"));
    mockCreateFieldEvent.mockResolvedValue({
      ...SAMPLE_EVENTS[0],
      job_id: "job-fail",
    });
    mockGetJob.mockResolvedValue({
      id: "job-fail",
      field_id: 5,
      status: "failed",
      error: "APSIM exited with code 1.",
      created_at: "2026-05-15T10:00:00Z",
      finished_at: "2026-05-15T10:01:00Z",
      runs: [],
    });

    renderActions();

    const amountInput = await screen.findByLabelText("Amount (mm)");
    fireEvent.change(amountInput, { target: { value: "20" } });
    fireEvent.click(screen.getByRole("button", { name: "Save action" }));

    expect(
      await screen.findByText("Simulation update failed"),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        /APSIM exited with code 1\. Previous results have not been replaced\./,
      ),
    ).toBeInTheDocument();
  });

  it("hides the log form and delete controls for viewers (read-only)", async () => {
    mockGetField.mockResolvedValue(makeField("viewer"));

    renderActions();

    expect(await screen.findByText("Recorded actions")).toBeInTheDocument();
    expect(screen.getByText("25 mm")).toBeInTheDocument();
    expect(screen.getByText("80 kg N/ha")).toBeInTheDocument();

    expect(screen.queryByText("Log an action")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Save action" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Delete / }),
    ).not.toBeInTheDocument();
  });
});
