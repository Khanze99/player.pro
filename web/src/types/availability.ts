import type { InjuryDates } from "@/lib/availabilityDates";

export type AvailabilityStatus = "full" | "modified" | "unavailable";
export type AvailabilityDirection = "medical" | "coaching";
export interface AvailabilityChange extends InjuryDates {
  id: string;
  athlete_id: string;
  direction: AvailabilityDirection;
  date: string;
  status: AvailabilityStatus;
  actor_id: string;
  actor_name: string;
  actor_role: string;
  comment: string | null;
  source: "manual" | "legacy";
  version: number;
  created_at: string;
}
export interface DirectionState {
  status: AvailabilityStatus;
  effective_from: string;
  source: "default" | "manual" | "legacy";
  change: AvailabilityChange | null;
}
export interface AvailabilityState {
  athlete_id: string;
  today: string;
  start_date: string | null;
  status: AvailabilityStatus | null;
  medical: DirectionState | null;
  coaching: DirectionState | null;
  version: number;
  editable_directions: AvailabilityDirection[];
  can_view_details: boolean;
  can_write_diagnosis: boolean;
  summary: {
    availability_percent: number | null;
    tracked_days: number;
    full_days: number;
    modified_days: number;
    unavailable_days: number;
  };
}
export interface AvailabilityPayload extends InjuryDates {
  athlete_id: string;
  direction: AvailabilityDirection;
  date: string;
  status: AvailabilityStatus;
  comment: string;
  medical_note?: string;
  icd10_code?: string;
  expected_version: number;
  request_id: string;
}
export interface AvailabilityPage {
  items: AvailabilityChange[];
  total: number;
  page: number;
  size: number;
}
export interface InjuryCode {
  code: string;
  title: string;
}
export interface MedicalNote {
  change_id: string;
  date: string;
  medical_note: string;
  icd10: InjuryCode | null;
}
export interface AvailabilityNotes {
  current: MedicalNote | null;
  items: MedicalNote[];
  total: number;
  page: number;
  size: number;
}
export interface AvailabilitySaved {
  change: AvailabilityChange;
  state: AvailabilityState;
}
