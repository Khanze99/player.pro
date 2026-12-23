import { ClientTelemetry } from "@/components/ClientTelemetry";
import { Navbar } from "@/components/Navbar";
import { Sidebar } from "@/components/Sidebar";
import { api } from "@/lib/api";
import { requireSession } from "@/lib/session";

export default async function StaffLayout({ children }: { children: React.ReactNode }) {
  const { token, user } = await requireSession();
  // Лого в шапке (docs/design-player-passport-theme.md) — общее на всю
  // админку, читается тут, а не на отдельных страницах.
  const [branding, me] = await Promise.all([
    api.branding(token),
    api.me(token).catch(() => null),
  ]);

  return (
    <div className="min-h-screen flex flex-col">
      <ClientTelemetry />
      <Navbar name={user.name} role={user.role} orgName={branding.org_name} hasLogo={!!branding.logo_url} />
      <div className="flex flex-1 min-h-0">
        <Sidebar appointments={!!me?.org_id && me.teams.some((team) => team.team_role !== "athlete")} />
        <main className="flex-1 min-w-0 max-w-6xl mx-auto px-6 py-8">{children}</main>
      </div>
    </div>
  );
}
