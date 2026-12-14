import type { AccountAssessmentsAnswer, AssessmentOverview } from "@/schemas/assessmentOverview";
import { DashboardEndedStatusSchema, OpenStatusSchema, type TrackAvailability } from "@/schemas/dashboard";
import { BAD_RESPONSE } from "@/server/utils/fastapi/errors";

/**
 * FastAPI's list as the dashboard reads it, field by field. The contract says the current assessment is never
 * one being generated and the history holds only finished ones with their end; a waiting track carries the
 * date it opens. Anything else is a bad response (502), never dropped: the dashboard shows the section failed.
 */
export function toOverview(answer: AccountAssessmentsAnswer): AssessmentOverview {
  const current = answer.current;
  let currentOut: AssessmentOverview["current"] = null;
  if (current !== null) {
    const status = OpenStatusSchema.safeParse(current.status);
    if (!status.success) throw BAD_RESPONSE();
    currentOut = {
      assessmentId: current.id,
      track: current.track,
      status: status.data,
      startedAt: current.started_at,
      deadline: current.deadline,
    };
  }
  const history = answer.history.map((item) => {
    const status = DashboardEndedStatusSchema.safeParse(item.status);
    if (!status.success || item.ended_at === null) throw BAD_RESPONSE();
    return {
      assessmentId: item.id,
      track: item.track,
      status: status.data,
      startedAt: item.started_at,
      endedAt: item.ended_at,
      hasReport: item.has_report,
    };
  });
  const tracks = answer.tracks.map((item): TrackAvailability => {
    if (item.availability !== "waiting") return { track: item.track, availability: item.availability };
    if (item.opens_at === null) throw BAD_RESPONSE();
    return { track: item.track, availability: "waiting", opensAt: item.opens_at };
  });
  const waitDays = { sameTrack: answer.wait_days.same_track, otherTracks: answer.wait_days.other_tracks };
  return { current: currentOut, history, tracks, waitDays };
}
