// Плоская навигация (дизайн-ТЗ, раздел 3): набор вкладок зависит от роли.
// Жёсткий гейт: пока сессия не активна, табы не рендерятся вовсе.
// Staff/админ видят Squad Status вместо игрового «Дома» и «Дашборд» вместо «Истории».

import { Redirect, Tabs } from 'expo-router';
import { useEffect } from 'react';
import { View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { useTheme } from '@/theme';
import { useFeatures, useMe, useMyTeams } from '@/api/hooks';
import { activeTeamStore } from '@/auth/activeTeam';
import { session } from '@/auth/session';
import { AppleIcon, CalendarIcon, ChartIcon, GridIcon, HomeIcon, UserIcon } from '@/components/Icons';
import { diarySections } from '@/api/diary';
import { HomeTabBar } from '@/components/HomeTabBar';

export default function TabsLayout() {
  const th = useTheme();
  const { t, i18n } = useTranslation();
  const status = session((s) => s.status);
  const me = useMe(status === 'active');
  const features = useFeatures(status === 'active');
  // Личный режим (org_id нет) — команд физически не бывает, гейт их никогда не ждёт,
  // даже если global_role почему-то не 'player' (staff всегда приходит через инвайт
  // в организацию, но на всякий случай не полагаемся на одну только роль).
  const isStaff = me.data != null && me.data.global_role !== 'player' && me.data.org_id != null;
  const teams = useMyTeams(status === 'active' && isStaff);
  const activeTeamId = activeTeamStore((s) => s.activeTeamId);
  const teamHydrated = activeTeamStore((s) => s.hydrated);
  const setActiveTeam = activeTeamStore((s) => s.setActiveTeam);

  // После входа восстанавливаем язык профиля для интерфейса и диктовки.
  const locale = me.data?.locale;
  useEffect(() => {
    if (status !== 'active' || !locale) return;
    const code = locale.split('-')[0];
    if ((code === 'ru' || code === 'en' || code === 'es') && code !== i18n.language) {
      void i18n.changeLanguage(code);
    }
  }, [status, locale, i18n]);

  // Ровно одна команда — проставляем её активной сами, не заставляя тапать
  // единственный пункт на экране выбора.
  useEffect(() => {
    if (!isStaff || !teamHydrated || teams.data?.length !== 1) return;
    const onlyTeamId = teams.data[0].id;
    if (activeTeamId !== onlyTeamId) setActiveTeam(onlyTeamId);
  }, [isStaff, teamHydrated, teams.data, activeTeamId, setActiveTeam]);

  if (status === 'loading') return <View style={{ flex: 1, backgroundColor: th.bg }} />;
  if (status === 'signedOut') return <Redirect href="/(auth)/welcome" />;
  if (status === 'onboarding') return <Redirect href="/(auth)/profile-setup" />;
  if (status === 'locked') return <Redirect href="/(auth)/pin" />;

  if (isStaff) {
    // Гонка на старте: useMyTeams()/гидратация AsyncStorage ещё не ответили —
    // не мигаем табами, пока не знаем, нужен ли гейт выбора команды.
    if (teams.isLoading || !teamHydrated) {
      return <View style={{ flex: 1, backgroundColor: th.bg }} />;
    }
    const count = teams.data?.length ?? 0;
    const validSelection = activeTeamId != null && teams.data?.some((t) => t.id === activeTeamId);
    if (count > 1 && !validSelection) {
      return <Redirect href="/team-choice?from=gate" />;
    }
  }

  return (
    <Tabs
      tabBar={(props) => <HomeTabBar {...props} />}
      screenOptions={{
        headerShown: false,
        sceneStyle: { backgroundColor: th.bg },
      }}
    >
      <Tabs.Screen
        name="index"
        options={{
          title: isStaff ? t('tabs.squad') : t('tabs.home'),
          tabBarIcon: ({ color }) => <HomeIcon color={String(color)} />,
        }}
      />
      <Tabs.Screen
        name="calendar"
        options={{
          title: t('tabs.calendar'),
          tabBarIcon: ({ color }) => <CalendarIcon color={String(color)} />,
        }}
      />
      <Tabs.Screen
        name="dashboard"
        options={{
          href: isStaff ? undefined : null,
          title: t('tabs.dashboard'),
          tabBarIcon: ({ color }) => <GridIcon color={String(color)} />,
        }}
      />
      <Tabs.Screen
        name="analytics"
        options={{
          href: isStaff && diarySections(me.data?.teams, activeTeamId, features.data).length ? undefined : null,
          title: t('diary.title'),
          tabBarIcon: ({ color }) => <ChartIcon color={String(color)} />,
        }}
      />
      <Tabs.Screen
        name="nutrition"
        options={{
          // Дневник — личный: у staff его нет. Плюс фича-флаг с сервера.
          href: !isStaff && features.data?.nutrition ? undefined : null,
          title: t('tabs.nutrition'),
          tabBarIcon: ({ color }) => <AppleIcon color={String(color)} />,
        }}
      />
      <Tabs.Screen
        name="history"
        options={{
          href: isStaff ? null : undefined,
          title: t('tabs.history'),
          tabBarIcon: ({ color }) => <ChartIcon color={String(color)} />,
        }}
      />
      <Tabs.Screen
        name="profile"
        options={{
          title: t('tabs.profile'),
          tabBarIcon: ({ color }) => <UserIcon color={String(color)} />,
        }}
      />
    </Tabs>
  );
}
