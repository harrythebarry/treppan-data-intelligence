/** "Good morning" / "Good afternoon" / "Good evening", by the hour. */
export function greeting(hour: number): string {
  return hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening';
}
