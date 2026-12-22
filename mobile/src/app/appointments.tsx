import { Redirect, useLocalSearchParams } from 'expo-router';

import { todayISO } from '@/api/dates';
import { AppointmentFlow } from '@/components/AppointmentFlow';

export default function AppointmentDetails() {
  const { date, booking } = useLocalSearchParams<{ date?: string; booking?: string }>();
  if (!booking) return <Redirect href="/(tabs)/calendar" />;
  const day = date && /^\d{4}-\d{2}-\d{2}$/.test(date) ? date : todayISO();
  return <AppointmentFlow sourceDay={day} booking={booking} />;
}
