import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Platform, ScrollView, Text, TouchableOpacity, View } from 'react-native';
import { useFocusEffect } from '@react-navigation/native';
import client from '../api/client';
import { useLocale } from '../i18n/locale.js';
import { buttonStyles, colors, screenStyles } from '../theme/styles';

const ROOT = '/api/admin/delivery-trips/my-gps';

export default function DriverLocationScreen({ navigation }) {
  const { t } = useLocale();
  const [trips, setTrips] = useState(null);
  const [sharing, setSharing] = useState(null);
  const [notice, setNotice] = useState('');
  const active = useRef(null);
  const geolocation = Platform.OS === 'web' && globalThis.isSecureContext ? globalThis.navigator?.geolocation : null;

  const stop = useCallback(() => {
    const session = active.current;
    active.current = null;
    if (!session) return;
    clearTimeout(session.timer);
    if (session.started) {
      client.post(`${ROOT}/${session.trip}`, { action: 'stop', sharing_id: session.id }).catch(() => {}); // i18n-ignore
    }
  }, []);

  useFocusEffect(useCallback(() => {
    let focused = true;
    setSharing(null);
    setNotice('');
    client.get(ROOT).then(({ data }) => {
      if (focused) setTrips(data.trips);
    }).catch(() => { if (focused) setNotice('driverGps.loadFailed'); });
    return () => { focused = false; stop(); };
  }, [stop]));

  useEffect(() => {
    if (Platform.OS !== 'web') return;
    function onHidden() {
      if (!document.hidden || !active.current) return;
      stop();
      setSharing(null);
      setNotice('driverGps.stopped');
    }
    document.addEventListener('visibilitychange', onHidden);
    return () => document.removeEventListener('visibilitychange', onHidden);
  }, [stop]);

  function start(trip) {
    if (!geolocation || active.current) return;
    const session = { trip, id: globalThis.crypto.randomUUID() };
    active.current = session;
    setSharing(trip);
    setNotice('driverGps.requesting');
    const url = `${ROOT}/${trip}`;
    const send = (action, data = {}) => client.post(url, { action, sharing_id: session.id, ...data });
    function fail() {
      if (active.current !== session) return;
      stop();
      setSharing(null);
      setNotice('driverGps.failed');
    }
    function locate() {
      if (active.current !== session) return;
      geolocation.getCurrentPosition(async ({ coords }) => {
        if (active.current !== session) return;
        try {
          if (!session.started) {
            await send('start');
            if (active.current !== session) {
              await send('stop');
              return;
            }
            session.started = true;
          }
          await send('update', { latitude: coords.latitude, longitude: coords.longitude, accuracy_m: coords.accuracy });
          if (active.current === session) {
            setNotice('driverGps.sharing');
            session.timer = setTimeout(locate, 10000);
          }
        } catch {
          fail();
        }
      }, fail, { enableHighAccuracy: true, maximumAge: 5000, timeout: 15000 });
    }
    locate();
  }

  return (
    <View style={screenStyles.screen}>
      <View style={screenStyles.header}>
        <TouchableOpacity accessibilityRole="button" accessibilityLabel={t('driverGps.back')}
          style={screenStyles.backBtn} onPress={() => navigation.goBack()}>
          <Text style={screenStyles.backText}>‹</Text>
        </TouchableOpacity>
        <Text style={screenStyles.headerTitle}>{t('driverGps.title')}</Text>
        <View style={screenStyles.backBtn} />
      </View>
      <ScrollView contentContainerStyle={[screenStyles.contentInner, { gap: 12 }]}>
        <Text style={{ color: colors.textSecondary }}>{t(geolocation ? 'driverGps.instructions' : 'driverGps.secureBrowser')}</Text>
        {notice && <Text accessibilityLiveRegion="polite" style={{ color: colors.textPrimary }}>{t(notice)}</Text>}
        {trips?.length === 0 && <Text style={{ color: colors.textSecondary }}>{t('driverGps.empty')}</Text>}
        {trips?.map((trip) => (
          <View key={trip.trip_id} style={{ gap: 8 }}>
            <Text style={{ color: colors.textPrimary }}>{trip.trip_number}</Text>
            {sharing === trip.trip_id
              ? <TouchableOpacity accessibilityRole="button" style={buttonStyles.buttonSecondary} onPress={() => {
                stop();
                setSharing(null);
                setNotice('driverGps.stopped');
              }}><Text style={buttonStyles.buttonSecondaryText}>{t('driverGps.stop')}</Text></TouchableOpacity>
              : <TouchableOpacity accessibilityRole="button" disabled={!geolocation || sharing !== null}
                style={[buttonStyles.buttonPrimary, (!geolocation || sharing !== null) && buttonStyles.buttonDisabled]}
                onPress={() => start(trip.trip_id)}><Text style={buttonStyles.buttonPrimaryText}>{t('driverGps.start')}</Text></TouchableOpacity>}
          </View>
        ))}
      </ScrollView>
    </View>
  );
}
