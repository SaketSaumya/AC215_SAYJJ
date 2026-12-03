// MOCK data for screens the backend does not serve yet. Everything here is shown with a "mock" tag in the UI.
// Replace each block with a real API call when its endpoint exists.

/** Calibration ramp preview (the coordinator has no calibration run; the planner bisects instead). */
export const MOCK_CALIBRATION = [
  { rps: 10, p95: 42 },
  { rps: 40, p95: 46 },
  { rps: 70, p95: 55 },
  { rps: 100, p95: 112 },
  { rps: 120, p95: 289 },
  { rps: 130, p95: 412 },
];
