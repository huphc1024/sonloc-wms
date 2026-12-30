import React, { useCallback, useState } from 'react';
import { ScrollView, Text, TouchableOpacity, View } from 'react-native';
import { useFocusEffect } from '@react-navigation/native';
import client from '../api/client';
import { useLocale } from '../i18n/locale.js';
import { buttonStyles, colors, screenStyles } from '../theme/styles';

const ROOT = '/api/admin/attendance/mine';

export default function StaffTimeScreen({ navigation }) {
  const { t, locale } = useLocale();
  const [entries, setEntries] = useState([]);
  const [loadError, setLoadError] = useState(false);
  const [busy, setBusy] = useState(false);
  const active = entries.find((entry) => !entry.checked_out);
  const date = new Intl.DateTimeFormat(locale === 'vi' ? 'vi-VN' : 'en-GB', {
    dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Ho_Chi_Minh',
  });

  useFocusEffect(useCallback(() => {
    let focused = true;
    setLoadError(false);
    client.get(ROOT).then(({ data }) => {
      if (focused) setEntries(data.entries);
    }).catch(() => { if (focused) setLoadError(true); });
    return () => { focused = false; };
  }, []));

  async function toggleBreak() {
    if (!active || busy) return;
    setBusy(true);
    setLoadError(false);
    try {
      const action = active.on_break ? 'end' : 'start';
      await client.post(`${ROOT}/${active.entry_id}/break`, { action });
      setEntries((await client.get(ROOT)).data.entries);
    } catch {
      setLoadError(true);
    } finally {
      setBusy(false);
    }
  }

  return (
    <View style={screenStyles.screen}>
      <View style={screenStyles.header}>
        <TouchableOpacity accessibilityRole="button" accessibilityLabel={t('driverGps.back')}
          style={screenStyles.backBtn} onPress={() => navigation.goBack()}>
          <Text style={screenStyles.backText}>‹</Text>
        </TouchableOpacity>
        <Text style={screenStyles.headerTitle}>{t('staffTime.title')}</Text>
        <View style={screenStyles.backBtn} />
      </View>
      <ScrollView contentContainerStyle={[screenStyles.contentInner, { gap: 12 }]}>
        <Text style={{ color: colors.textSecondary }}>{t('staffTime.scanHint')}</Text>
        {loadError && <Text accessibilityLiveRegion="polite" style={{ color: colors.textPrimary }}>{t('staffTime.failed')}</Text>}
        {active && <TouchableOpacity accessibilityRole="button" disabled={busy}
          style={[buttonStyles.buttonPrimary, busy && buttonStyles.buttonDisabled]} onPress={toggleBreak}>
          <Text style={buttonStyles.buttonPrimaryText}>{t(active.on_break ? 'staffTime.end' : 'staffTime.start')}</Text>
        </TouchableOpacity>}
        {entries.map((entry) => (
          <View key={entry.entry_id} style={{ gap: 4 }}>
            <Text style={{ color: colors.textPrimary }}>{entry.warehouse_code} · {entry.name}</Text>
            <Text style={{ color: colors.textSecondary }}>{date.format(new Date(entry.checked_in))}
              {entry.checked_out ? ` – ${date.format(new Date(entry.checked_out))}` : ''}</Text>
            <Text style={{ color: colors.textSecondary }}>{t('staffTime.breakMinutes', { minutes: entry.break_minutes })}</Text>
          </View>
        ))}
      </ScrollView>
    </View>
  );
}
