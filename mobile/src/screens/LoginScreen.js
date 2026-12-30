import React, { useState, useEffect } from 'react';
import { View, Text, TextInput, TouchableOpacity, StyleSheet, KeyboardAvoidingView, Platform, Modal, Pressable, ScrollView } from 'react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { useAuth } from '../auth/AuthContext';
import client, { getStoredApiUrl, setApiUrl, hasStoredApiUrl } from '../api/client';
import { colors, fonts, loginBrandColors, radii, scheme } from '../theme/styles';
import { BRAND_SHORT, BRAND_TAGLINE } from '../brand';
import { useLocale } from '../i18n/locale.js';
import LanguageToggle from '../components/LanguageToggle';

const LOGIN_RENDERED = '__sonloc_login_rendered__';

function LoginLayout({ children }) {
  return (
    <KeyboardAvoidingView
      style={styles.screen}
      behavior={Platform.select({ ios: 'padding', android: 'height' })} // i18n-ignore
    >
      <ScrollView contentContainerStyle={styles.container} keyboardShouldPersistTaps="handled">
        <View style={styles.card}>
          <View style={styles.logoSection}>
            <View style={styles.brand}>
              <Text style={styles.logoText}>{BRAND_SHORT}</Text>
              <Text style={styles.logoSubtext}>{BRAND_TAGLINE}</Text>
            </View>
            <LanguageToggle activeColors={loginBrandColors} />
          </View>
          <View style={styles.form}>{children}</View>
        </View>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

export default function LoginScreen() {
  const { login } = useAuth();
  const { t } = useLocale();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [showServerModal, setShowServerModal] = useState(false);
  const [serverUrl, setServerUrlLocal] = useState('');
  const [serverDisplay, setServerDisplay] = useState('');
  const [needsSetup, setNeedsSetup] = useState(null);
  const [connectUrl, setConnectUrl] = useState('');
  const [connecting, setConnecting] = useState(false);
  const [connectError, setConnectError] = useState('');
  const [modalError, setModalError] = useState('');
  const [modalChecking, setModalChecking] = useState(false);
  const [renderGuard] = useState(() => {
    // Guard against duplicate renders  -  only allow one instance
    if (global[LOGIN_RENDERED]) return false;
    global[LOGIN_RENDERED] = true;
    return true;
  });

  useEffect(() => {
    return () => { global[LOGIN_RENDERED] = false; };
  }, []);

  useEffect(() => {
    AsyncStorage.getItem('sentry_last_username').then((saved) => {
      if (saved) setUsername(saved);
    }).catch(() => {});

    hasStoredApiUrl().then((hasUrl) => {
      if (hasUrl) {
        setNeedsSetup(false);
        getStoredApiUrl().then((url) => setServerDisplay(url || ''));
      } else {
        setNeedsSetup(true);
      }
    });
  }, []);

  const handleConnect = async () => {
    const trimmed = connectUrl.replace(/\/+$/, '').trim();
    if (!trimmed) {
      setConnectError(t('auth.enterServerUrl'));
      return;
    }
    setConnecting(true);
    setConnectError('');
    try {
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 5000);
      const resp = await fetch(`${trimmed}/api/health`, { signal: controller.signal });
      clearTimeout(timeout);
      if (!resp.ok) throw new Error(t('auth.badResponse'));
      await setApiUrl(trimmed);
      setServerDisplay(trimmed);
      setNeedsSetup(false);
    } catch (err) {
      setConnectError(t('auth.couldNotConnectWith', { message: err.message }));
    } finally {
      setConnecting(false);
    }
  };

  const handleLogin = async () => {
    if (!username || !password) {
      setError(t('auth.credentialsRequired'));
      return;
    }
    setError('');
    setLoading(true);
    AsyncStorage.setItem('sentry_last_username', username).catch(() => {});
    try {
      await login(username, password);
    } catch (err) {
      if (err.response?.status === 401) {
        setError(t('auth.invalidCredentials'));
        setPassword('');
      } else {
        setError(t('auth.connectionError'));
      }
    } finally {
      setLoading(false);
    }
  };

  const openServerModal = () => {
    getStoredApiUrl().then((url) => {
      setServerUrlLocal(url || '');
      setModalError('');
      setModalChecking(false);
      setShowServerModal(true);
    });
  };

  const saveServerUrl = async () => {
    const trimmed = serverUrl.replace(/\/+$/, '').trim();
    if (!trimmed) return;
    setModalChecking(true);
    setModalError('');
    try {
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 5000);
      const resp = await fetch(`${trimmed}/api/health`, { signal: controller.signal });
      clearTimeout(timeout);
      if (!resp.ok) throw new Error(t('auth.badResponse'));
      await setApiUrl(trimmed);
      setServerDisplay(trimmed);
      setShowServerModal(false);
    } catch {
      setModalError(t('auth.couldNotConnect'));
    } finally {
      setModalChecking(false);
    }
  };

  if (!renderGuard) return null;
  if (needsSetup === null) return null;

  if (needsSetup) {
    return (
      <LoginLayout>
        <Text style={styles.fieldLabel}>{t('auth.serverUrl')}</Text>
        <TextInput
          style={styles.input}
          accessibilityLabel={t('auth.serverUrl')}
          value={connectUrl}
          onChangeText={(v) => { setConnectUrl(v); setConnectError(''); }}
          placeholder="http://192.168.1.100:5000"
          placeholderTextColor={colors.textPlaceholder}
          autoCapitalize="none"
          autoCorrect={false}
          keyboardType="url"
          returnKeyType="done"
          onSubmitEditing={handleConnect}
        />
        <TouchableOpacity
          style={[styles.loginButton, connecting && styles.loginButtonDisabled]}
          onPress={handleConnect}
          disabled={connecting}
        >
          <Text style={styles.loginButtonText}>{connecting ? t('auth.connecting') : t('auth.connect')}</Text>
        </TouchableOpacity>
        {connectError ? <Text style={styles.error}>{connectError}</Text> : null}
      </LoginLayout>
    );
  }

  return (
    <>
      <LoginLayout>
        <View style={styles.field}>
          <Text style={styles.fieldLabel}>{t('auth.username')}</Text>
          <TextInput
            style={styles.input}
            accessibilityLabel={t('auth.username')}
            value={username}
            onChangeText={setUsername}
            autoCapitalize="none"
            autoCorrect={false}
            autoComplete="username"
          />
        </View>
        <View style={styles.field}>
          <Text style={styles.fieldLabel}>{t('auth.password')}</Text>
          <TextInput
            style={styles.input}
            accessibilityLabel={t('auth.password')}
            value={password}
            onChangeText={setPassword}
            secureTextEntry
            autoComplete="current-password"
            returnKeyType="go"
            onSubmitEditing={handleLogin}
          />
        </View>
        <TouchableOpacity
          style={[styles.loginButton, loading && styles.loginButtonDisabled]}
          onPress={handleLogin}
          disabled={loading}
        >
          <Text style={styles.loginButtonText}>{loading ? t('auth.loggingIn') : t('auth.login')}</Text>
        </TouchableOpacity>
        {error ? <Text style={styles.error}>{error}</Text> : null}
        <TouchableOpacity style={styles.serverInfo} onPress={openServerModal}>
          <Text style={styles.version}>v1.9.0</Text>
          {serverDisplay ? (
            <Text style={styles.serverUrlText} numberOfLines={1}>{serverDisplay}</Text>
          ) : null}
        </TouchableOpacity>
      </LoginLayout>

      {/* Server URL modal */}
      <Modal visible={showServerModal} transparent animationType="fade">
        <Pressable style={styles.modalOverlay} onPress={() => setShowServerModal(false)}>
          <Pressable style={styles.modalCard} onPress={() => {}}>
            <Text style={styles.modalTitle}>{t('auth.serverUrl')}</Text>
            <TextInput
              style={styles.modalInput}
              value={serverUrl}
              onChangeText={(v) => { setServerUrlLocal(v); setModalError(''); }}
              placeholder="http://10.1.10.150:5000"
              autoCapitalize="none"
              autoCorrect={false}
              keyboardType="url"
              placeholderTextColor={colors.textPlaceholder}
              returnKeyType="done"
              onSubmitEditing={saveServerUrl}
              autoFocus
            />
            {modalError ? <Text style={styles.modalErrorText}>{modalError}</Text> : null}
            <View style={styles.modalActions}>
              <TouchableOpacity
                style={[styles.modalSaveBtn, modalChecking && styles.loginButtonDisabled]}
                onPress={saveServerUrl}
                disabled={modalChecking}
              >
                <Text style={styles.modalSaveBtnText}>{modalChecking ? t('auth.checking') : t('auth.save')}</Text>
              </TouchableOpacity>
              <TouchableOpacity style={styles.modalCancelBtn} onPress={() => setShowServerModal(false)}>
                <Text style={styles.modalCancelBtnText}>{t('auth.cancel')}</Text>
              </TouchableOpacity>
            </View>
          </Pressable>
        </Pressable>
      </Modal>

    </>
  );
}

const styles = StyleSheet.create({
  screen: {
    flex: 1,
    backgroundColor: colors.canvas,
  },
  container: {
    flexGrow: 1,
    justifyContent: 'center',
    alignItems: 'center',
    padding: 16,
  },
  card: {
    width: '100%',
    maxWidth: 440,
    padding: 22,
    backgroundColor: colors.background,
    borderWidth: 1,
    borderColor: colors.cardBorder,
    borderRadius: radii.card,
  },
  logoSection: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: 12,
    marginBottom: 24,
  },
  brand: {
    flex: 1,
  },
  logoText: {
    fontFamily: fonts.mono,
    fontSize: 30,
    fontWeight: '700',
    color: scheme === 'dark' ? loginBrandColors.accent : loginBrandColors.onAccent,
    letterSpacing: 2,
  },
  logoSubtext: {
    fontFamily: fonts.mono,
    fontSize: 11,
    color: colors.textMuted,
    marginTop: 4,
  },
  form: {
    gap: 12,
  },
  field: {
    gap: 6,
  },
  input: {
    borderWidth: 1,
    borderColor: colors.inputBorder,
    borderRadius: radii.input,
    paddingHorizontal: 14,
    paddingVertical: 12,
    fontSize: 15,
    color: colors.textPrimary,
    backgroundColor: colors.inputBg,
    minHeight: 48,
  },
  loginButton: {
    backgroundColor: loginBrandColors.accent,
    borderRadius: radii.button,
    paddingVertical: 14,
    alignItems: 'center',
    minHeight: 48,
    marginTop: 8,
  },
  loginButtonDisabled: {
    opacity: 0.6,
  },
  loginButtonText: {
    color: loginBrandColors.onAccent,
    fontFamily: fonts.mono,
    fontSize: 14,
    fontWeight: '700',
    letterSpacing: 1,
  },
  error: {
    color: colors.danger,
    fontSize: 13,
    textAlign: 'center',
    marginTop: 8,
  },
  fieldLabel: {
    fontSize: 13,
    fontWeight: '600',
    color: colors.textPrimary,
  },
  serverInfo: {
    alignItems: 'center',
    marginTop: 16,
  },
  version: {
    fontFamily: fonts.mono,
    fontSize: 11,
    color: colors.textPlaceholder,
    textAlign: 'center',
  },
  serverUrlText: {
    fontFamily: fonts.mono,
    fontSize: 9,
    color: colors.textPlaceholder,
    marginTop: 2,
    textAlign: 'center',
  },
  // Server URL modal
  modalOverlay: {
    flex: 1,
    backgroundColor: colors.overlay,
    justifyContent: 'center',
    alignItems: 'center',
    padding: 24,
  },
  modalCard: {
    backgroundColor: colors.background,
    borderRadius: radii.card,
    padding: 20,
    width: '100%',
    maxWidth: 320,
    borderWidth: 1,
    borderColor: colors.cardBorder,
  },
  modalTitle: {
    fontFamily: fonts.mono,
    fontSize: 12,
    fontWeight: '700',
    color: colors.textMuted,
    letterSpacing: 0.5,
    marginBottom: 12,
  },
  modalInput: {
    borderWidth: 1,
    borderColor: colors.inputBorder,
    borderRadius: radii.input,
    paddingHorizontal: 12,
    paddingVertical: 10,
    fontSize: 13,
    fontFamily: fonts.mono,
    color: colors.textPrimary,
    backgroundColor: colors.inputBg,
    marginBottom: 16,
  },
  modalErrorText: {
    color: colors.danger,
    fontSize: 12,
    marginBottom: 12,
  },
  modalActions: {
    flexDirection: 'row',
    gap: 8,
  },
  modalSaveBtn: {
    flex: 1,
    backgroundColor: loginBrandColors.accent,
    borderRadius: radii.button,
    paddingVertical: 12,
    alignItems: 'center',
  },
  modalSaveBtnText: {
    fontFamily: fonts.mono,
    fontSize: 13,
    fontWeight: '700',
    color: loginBrandColors.onAccent,
    letterSpacing: 0.5,
  },
  modalCancelBtn: {
    flex: 1,
    backgroundColor: colors.cardBorder,
    borderRadius: radii.button,
    paddingVertical: 12,
    alignItems: 'center',
  },
  modalCancelBtnText: {
    fontFamily: fonts.mono,
    fontSize: 13,
    fontWeight: '700',
    color: colors.textPrimary,
    letterSpacing: 0.5,
  },
});
