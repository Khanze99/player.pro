export type ScheduleMonth = {
  timezone: string;
  month: string;
  today: string;
  days: Record<string, { available: number; booked: number }>;
};
export type OwnerSlot = {
  id: string;
  version: number;
  starts_at: string;
  ends_at: string;
  team_ids: string[];
  booking_id: string | null;
  athlete_name: string | null;
  location: string;
  editable: boolean;
};
export type ScheduleDay = {
  timezone: string;
  teams: { id: string; name: string }[];
  items: OwnerSlot[];
};
