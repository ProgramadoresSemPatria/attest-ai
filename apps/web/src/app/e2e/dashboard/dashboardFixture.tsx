"use client";

import { useSearchParams } from "next/navigation";

import { DashboardView } from "@/components/dashboard/dashboardView";
import { AppHeader } from "@/components/header/appHeader";
import type {
  DashboardCertificate,
  DashboardCertificateList,
  DashboardCurrentAssessment,
  DashboardOverview,
  DashboardSection,
  TrackAvailability,
} from "@/schemas/dashboard";

// Synthetic, test-only data (the e2e build alone serves this page).
const ID = "3f2b8c1e-6a4d-4e2b-9c7f-1d2e3f4a5b6c";
const PASSED_ID = "9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d";
const HASH = "9f2c4e7a1b3d5f60718293a4b5c6d7e8f9012345678abcdef0123456789abcd0";
// A deadline 42 minutes after the page loads, so the countdown has something to count.
const DEADLINE = new Date(Date.now() + 42 * 60 * 1000).toISOString();

function current(status: DashboardCurrentAssessment["status"]): DashboardCurrentAssessment {
  return {
    assessmentId: ID,
    track: "data_engineer",
    status,
    startedAt: "2026-12-10T13:00:00Z",
    deadline: DEADLINE,
  };
}

const HISTORY: DashboardOverview["history"] = [
  {
    assessmentId: PASSED_ID,
    track: "data_engineer",
    status: "passed",
    startedAt: "2026-12-08T10:00:00Z",
    endedAt: "2026-12-08T11:00:00Z",
    hasReport: true,
  },
  {
    assessmentId: "22222222-3333-4444-8555-666666666666",
    track: "ai_engineer",
    status: "passed",
    startedAt: "2026-12-05T10:00:00Z",
    endedAt: "2026-12-05T11:10:00Z",
    hasReport: true,
  },
  {
    assessmentId: "11111111-2222-4333-8444-555555555555",
    track: "data_engineer",
    status: "abandoned",
    startedAt: "2026-12-01T10:00:00Z",
    endedAt: "2026-12-01T10:20:00Z",
    hasReport: false,
  },
];

const WAIT_DAYS: DashboardOverview["waitDays"] = { sameTrack: 7, otherTracks: 7 };

const CERTIFICATES: DashboardCertificate[] = [
  { integrity: "valid", certificateHash: HASH, assessmentId: PASSED_ID, track: "data_engineer", issuedAt: "2026-12-08T11:05:00Z" },
  {
    integrity: "invalid",
    certificateHash: "0f2c4e7a1b3d5f60718293a4b5c6d7e8f9012345678abcdef0123456789abcd0",
    assessmentId: "11111111-2222-4333-8444-555555555555",
  },
];

const WAITING: TrackAvailability[] = [
  { track: "data_engineer", availability: "waiting", opensAt: "2027-01-07T11:00:00Z" },
  { track: "ai_engineer", availability: "open" },
  { track: "full_stack_engineer", availability: "unavailable" },
];

type Sections = {
  assessments: DashboardSection<DashboardOverview>;
  certificates: DashboardSection<DashboardCertificateList>;
  tracks: DashboardSection<TrackAvailability[]>;
};

const NO_CERTIFICATES: DashboardSection<DashboardCertificateList> = { status: "ready", data: { items: [], more: null } };
const UNAVAILABLE_TRACKS: DashboardSection<TrackAvailability[]> = { status: "unavailable" };

function sections(state: string | null): Sections {
  const retry = () => {};
  switch (state ?? "empty") {
    case "in_progress":
    case "submitted":
    case "pending":
      return {
        assessments: { status: "ready", data: { current: current(state as DashboardCurrentAssessment["status"]), history: [], waitDays: WAIT_DAYS } },
        certificates: NO_CERTIFICATES,
        tracks: UNAVAILABLE_TRACKS,
      };
    case "generating":
      // A challenge being written: the list shows nothing current, the tracks show it in progress.
      return {
        assessments: { status: "ready", data: { current: null, history: [], waitDays: WAIT_DAYS } },
        certificates: NO_CERTIFICATES,
        tracks: {
          status: "ready",
          data: [
            { track: "data_engineer", availability: "in_progress" },
            { track: "ai_engineer", availability: "unavailable" },
            { track: "full_stack_engineer", availability: "unavailable" },
          ],
        },
      };
    case "history":
      return {
        assessments: { status: "ready", data: { current: null, history: HISTORY, waitDays: WAIT_DAYS } },
        certificates: { status: "ready", data: { items: CERTIFICATES, more: null } },
        tracks: { status: "ready", data: WAITING },
      };
    case "failed":
      return { assessments: { status: "failed", retry }, certificates: { status: "failed", retry }, tracks: UNAVAILABLE_TRACKS };
    case "loading":
      return { assessments: { status: "loading" }, certificates: { status: "loading" }, tracks: { status: "loading" } };
    default:
      return {
        assessments: { status: "ready", data: { current: null, history: [], waitDays: WAIT_DAYS } },
        certificates: NO_CERTIFICATES,
        tracks: UNAVAILABLE_TRACKS,
      };
  }
}

/** `?state=empty|generating|in_progress|submitted|pending|history|failed|loading`. */
export function DashboardFixture() {
  const state = useSearchParams()?.get("state") ?? null;
  return (
    <>
      <AppHeader />
      <DashboardView
        heading="Olá, Ana"
        {...sections(state)}
        origin="http://localhost:13100"
        abandon={{ pending: false, failed: false, ended: false, onConfirm: () => {} }}
        onCopyLink={() => {}}
      />
    </>
  );
}
