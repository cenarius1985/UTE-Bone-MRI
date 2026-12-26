'use client';

/**
 * Configuración de almacenamiento remoto (Neon Postgres).
 * Accesible desde el engranaje ⚙ del navbar (solo admin / super-admin).
 * Permite ingresar/probar/guardar el connection string de Neon. El DSN (con
 * password) se guarda CIFRADO en Mongo (vía remote-sync-api) y nunca se
 * devuelve en claro fuera de "revelar" (admin).
 */

import {useLabels,useLocale} from 'components/Language';
import { useEffect, useState } from 'react';
import Swal from 'sweetalert2';
import {
  MdCloudQueue, MdSave, MdWifiTethering, MdLock, MdContentCopy,
  MdVisibility, MdVisibilityOff, MdKey,
} from 'react-icons/md';

import Card from 'components/card';
import AdminGuard from 'components/auth/AdminGuard';
import { RemoteSyncService, RemoteConfigStatus } from 'services/remote-sync.service';

function RemoteStorageSettings() {
  const tr = useLabels();
  const locale = useLocale();
  const [status, setStatus] = useState<RemoteConfigStatus | null>(null);
  const [neonDsn, setNeonDsn] = useState('');
  const [enabled, setEnabled] = useState(true);
  const [loading, setLoading] = useState(true);
  const [testing, setTesting] = useState(false);
  const [saving, setSaving] = useState(false);
  // DSN guardado revelado (en claro). null = aún no revelado.
  const [revealedDsn, setRevealedDsn] = useState<string | null>(null);
  const [showDsn, setShowDsn] = useState(false);
  const [revealing, setRevealing] = useState(false);

  const loadStatus = async () => {
    setLoading(true);
    try {
      const cfg = await RemoteSyncService.getConfig();
      setStatus(cfg);
      setEnabled(cfg.enabled);
      // Reset del DSN revelado (puede haber cambiado).
      setRevealedDsn(null);
      setShowDsn(false);
    } catch {
      setStatus({ configured: false, enabled: false, neon_host: null, has_credentials: false, updated_at: null });
    } finally {
      setLoading(false);
    }
  };

  /** Obtiene el DSN guardado en claro (cacheado en revealedDsn). */
  const fetchStoredDsn = async (): Promise<string> => {
    if (revealedDsn !== null) return revealedDsn;
    const s = await RemoteSyncService.revealSecret();
    const dsn = s.neon_dsn ?? '';
    setRevealedDsn(dsn);
    return dsn;
  };

  const handleRevealToggle = async () => {
    if (revealedDsn !== null) {
      setShowDsn(v => !v);
      return;
    }
    setRevealing(true);
    try {
      await fetchStoredDsn();
      setShowDsn(true);
    } catch (e: any) {
      Swal.fire({ icon: 'error', title: tr("No se pudo revelar"), text: String(e?.message ?? e), confirmButtonColor: '#422AFB' });
    } finally {
      setRevealing(false);
    }
  };

  const handleCopyDsn = async () => {
    try {
      const dsn = await fetchStoredDsn();
      if (!dsn) {
        Swal.fire({ icon: 'info', title: tr("Sin connection string"), text: tr("No hay DSN guardado todavía."), confirmButtonColor: '#422AFB' });
        return;
      }
      await navigator.clipboard.writeText(dsn);
      Swal.fire({ icon: 'success', title: tr("Connection string copiado"), timer: 2000, showConfirmButton: false });
    } catch (e: any) {
      Swal.fire({ icon: 'error', title: tr("No se pudo copiar"), text: String(e?.message ?? e), confirmButtonColor: '#422AFB' });
    }
  };

  useEffect(() => { loadStatus(); }, []);

  const handleTest = async () => {
    setTesting(true);
    try {
      const r = await RemoteSyncService.testConnection({
        neon_dsn: neonDsn || undefined,
      });
      Swal.fire({
        icon: r.success ? 'success' : 'warning',
        title: r.success ? tr("Conexión OK") : tr("No se pudo conectar"),
        text: r.message,
        confirmButtonColor: '#422AFB',
      });
    } catch (e: any) {
      Swal.fire({ icon: 'error', title: tr("Error al probar"), text: String(e?.message ?? e), confirmButtonColor: '#422AFB' });
    } finally {
      setTesting(false);
    }
  };

  const handleCopy = async () => {
    // DSN a compartir: el recién escrito tiene prioridad; si no, el guardado en claro.
    let dsn = neonDsn;
    if (!dsn && status?.has_credentials) {
      try { dsn = await fetchStoredDsn(); } catch { /* se incluye sin DSN abajo */ }
    }
    const lines = [
      tr("# Almacenamiento remoto Neon Postgres — MRI-US"),
      'NEON_DATABASE_URL=' + (dsn || ' ' + tr("# no hay connection string guardado todavía — ingrésalo arriba")),
      tr("# Neon Object Storage (binarios de adjuntos)"),
      'AWS_ENDPOINT_URL_S3=https://br-noisy-river-b4v1xmkh.storage.c-6.us-east-2.aws.neon.tech',
      'AWS_REGION=us-east-2',
      'NEON_S3_BUCKET=data',
    ];
    const text = lines.join('\n');
    try {
      await navigator.clipboard.writeText(text);
      Swal.fire({
        icon: 'success',
        title: tr("Credenciales copiadas"),
        html: tr("Compártelas con tu equipo: péguenlas en el <b>.env</b> o en <b>⚙ → Almacenamiento remoto</b> de la otra máquina."),
        timer: 3000,
        showConfirmButton: false,
      });
    } catch {
      // Fallback si el navegador bloquea el portapapeles (p.ej. sin HTTPS)
      Swal.fire({
        icon: 'info',
        title: tr("Copia manual"),
        text,
        confirmButtonColor: '#422AFB',
      });
    }
  };

  const handleSave = async () => {
    if (!(neonDsn.startsWith('postgresql://') || neonDsn.startsWith('postgres://'))) {
      Swal.fire({ icon: 'warning', title: tr("Connection string inválido"), text: tr("Debe comenzar con postgresql://"), confirmButtonColor: '#422AFB' });
      return;
    }
    setSaving(true);
    try {
      await RemoteSyncService.saveConfig({
        neon_dsn: neonDsn,
        enabled,
      });
      setNeonDsn('');
      await loadStatus();
      Swal.fire({ icon: 'success', title: tr("Configuración guardada"), text: tr("El respaldo remoto quedó actualizado."), confirmButtonColor: '#422AFB' });
    } catch (e: any) {
      Swal.fire({ icon: 'error', title: tr("No se pudo guardar"), text: String(e?.message ?? e), confirmButtonColor: '#422AFB' });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="mt-3 flex h-full w-full flex-col gap-5">
      <div className="flex items-center gap-3">
        <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand-100 dark:bg-brand-900/30">
          <MdCloudQueue className="h-5 w-5 text-brand-600 dark:text-brand-400" />
        </div>
        <div>
          <h1 className="text-xl font-bold text-navy-700 dark:text-white">{tr("Almacenamiento remoto (Neon Postgres)")}</h1>
          <p className="text-xs text-gray-400">
            {tr("Respaldo de registros en la nube — doble salida (local + remoto), sin sobrescribir lo local.")} </p>
        </div>
      </div>

      {/* Estado actual */}
      <Card extra="p-5">
        <p className="mb-3 text-sm font-semibold text-gray-700 dark:text-white">{tr("Estado")}</p>
        {loading ? (
          <p className="text-sm text-gray-400">{tr("Cargando…")}</p>
        ) : (
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className={`rounded-full px-2.5 py-1 font-semibold ${status?.configured ? 'bg-emerald-100 text-emerald-700' : 'bg-red-100 text-red-600'}`}>
              {status?.configured ? tr("Configurado") : tr("No configurado")}
            </span>
            <span className={`rounded-full px-2.5 py-1 font-semibold ${status?.enabled ? 'bg-emerald-100 text-emerald-700' : 'bg-gray-100 text-gray-500'}`}>
              {status?.enabled ? tr("Activo") : tr("Inactivo")}
            </span>
            <span className={`rounded-full px-2.5 py-1 font-semibold ${status?.has_credentials ? 'bg-blue-100 text-blue-700' : 'bg-gray-100 text-gray-500'}`}>
              {status?.has_credentials ? tr("DSN guardado (cifrado)") : tr("Sin credenciales")}
            </span>
            {status?.neon_host && (
              <span className="rounded-full bg-gray-100 px-2.5 py-1 font-mono text-gray-500">{status.neon_host}</span>
            )}
            {status?.updated_at && (
              <span className="text-gray-400">{tr("Actualizado:")} {new Date(status.updated_at).toLocaleString(locale === 'es' ? 'es-CL' : 'en-US')}</span>
            )}
          </div>
        )}
      </Card>

      {/* Formulario */}
      <Card extra="p-5">
        <p className="mb-4 text-sm font-semibold text-gray-700 dark:text-white">{tr("Credenciales Neon")}</p>
        <div className="flex flex-col gap-4 max-w-2xl">
          <div>
            <label className="mb-1 flex items-center gap-1 text-xs font-medium text-gray-600 dark:text-gray-300">
              <MdLock className="h-3.5 w-3.5" /> {tr("Connection string (postgresql://…)")} </label>
            <input
              type="password"
              value={neonDsn}
              onChange={e => setNeonDsn(e.target.value)}
              placeholder={
                status?.has_credentials
                  ? tr("•••••••• (se conserva si lo dejas vacío)")
                  : 'postgresql://user:pass@ep-xxx-pooler.aws.neon.tech/neondb?sslmode=require'
              }
              className="w-full rounded-lg border border-gray-200 px-3 py-2 font-mono text-sm text-navy-700 outline-none focus:border-brand-500 dark:border-navy-600 dark:bg-navy-900 dark:text-white"
            />
            <p className="mt-1 text-[11px] text-gray-400">
              {tr("Cópialo del")} <b>.env</b> {tr("de MRI-US (")}<code>NEON_DATABASE_URL</code>{tr(") o del dashboard de Neon (Connection string del pooler). Se guarda cifrado en el servidor; déjalo vacío para conservar el actual.")} </p>
          </div>

          {/* DSN guardado: revelar (ojo) + copiar — solo admin (AdminGuard) */}
          {status?.has_credentials && (
            <div>
              <label className="mb-1 flex items-center gap-1 text-xs font-medium text-gray-600 dark:text-gray-300">
                <MdKey className="h-3.5 w-3.5" /> {tr("Connection string guardado")} </label>
              <div className="flex items-center gap-2">
                <input
                  type="text"
                  readOnly
                  value={showDsn && revealedDsn !== null ? revealedDsn : '••••••••••••••••••••'}
                  onFocus={e => e.target.select()}
                  className="w-full rounded-lg border border-gray-200 bg-gray-50 px-3 py-2 font-mono text-sm text-navy-700 outline-none dark:border-navy-600 dark:bg-navy-900 dark:text-white"
                />
                <button
                  type="button"
                  onClick={handleRevealToggle}
                  disabled={revealing}
                  title={showDsn ? tr("Ocultar") : tr("Revelar connection string")}
                  className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-gray-200 text-gray-600 hover:bg-gray-50 disabled:opacity-40 dark:border-navy-600 dark:text-gray-300 dark:hover:bg-navy-700"
                >
                  {showDsn ? <MdVisibilityOff className="h-4 w-4" /> : <MdVisibility className="h-4 w-4" />}
                </button>
                <button
                  type="button"
                  onClick={handleCopyDsn}
                  title={tr("Copiar solo el connection string")}
                  className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-gray-200 text-gray-600 hover:bg-gray-50 dark:border-navy-600 dark:text-gray-300 dark:hover:bg-navy-700"
                >
                  <MdContentCopy className="h-4 w-4" />
                </button>
              </div>
              <p className="mt-1 text-[11px] text-gray-400">
                {tr("Como admin puedes revelar y copiar el DSN para compartirlo con tu equipo.")} </p>
            </div>
          )}

          <label className="flex items-center gap-2 text-sm text-gray-700 dark:text-gray-200">
            <input
              type="checkbox"
              checked={enabled}
              onChange={e => setEnabled(e.target.checked)}
              className="h-4 w-4 rounded border-gray-300 text-brand-500 focus:ring-brand-500"
            />
            {tr("Activar respaldo remoto (habilita el guardado en la nube)")} </label>

          <div className="flex items-center gap-2 pt-1">
            <button
              onClick={handleTest}
              disabled={testing || (!neonDsn && !status?.has_credentials)}
              className="flex items-center gap-1.5 rounded-lg border border-gray-200 px-4 py-2 text-sm font-medium text-gray-600 hover:bg-gray-50 disabled:opacity-40 dark:border-navy-600 dark:text-gray-300 dark:hover:bg-navy-700"
            >
              <MdWifiTethering className="h-4 w-4" /> {testing ? tr("Probando…") : tr("Probar conexión")}
            </button>
            <button
              onClick={handleSave}
              disabled={saving || !neonDsn}
              className="flex items-center gap-1.5 rounded-lg bg-brand-500 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-600 disabled:opacity-40"
            >
              <MdSave className="h-4 w-4" /> {saving ? tr("Guardando…") : tr("Guardar")}
            </button>
            <button
              onClick={handleCopy}
              disabled={!status?.has_credentials && !neonDsn}
              title={tr("Copiar credenciales para compartir con el equipo")}
              className="flex items-center gap-1.5 rounded-lg border border-emerald-200 px-4 py-2 text-sm font-medium text-emerald-600 hover:bg-emerald-50 disabled:opacity-40 dark:border-emerald-800 dark:hover:bg-emerald-900/20"
            >
              <MdContentCopy className="h-4 w-4" /> {tr("Copiar credenciales")} </button>
          </div>
        </div>
      </Card>

      <p className="text-xs text-gray-400">
        {tr("La base remota es")} <b>Neon Postgres</b> {tr("(proyecto")} <code>mri-us</code>{tr(", tablas")} <code>pacientes</code>,
        <code> campos_paciente</code> {tr("y")} <code>paciente_archivos</code>{tr("); los binarios de adjuntos viven en Neon Object Storage (bucket privado")} <code>data</code>{tr("). Las funciones Convex quedaron obsoletas.")} </p>
    </div>
  );
}

export default function RemoteStoragePage() {
  return (
    <AdminGuard>
      <RemoteStorageSettings />
    </AdminGuard>
  );
}
