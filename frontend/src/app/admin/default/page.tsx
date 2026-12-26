'use client';
import { currentRegion, useUiText } from 'components/Language';
import { useLabels } from 'components/Language';
import { useState, useEffect, useCallback } from 'react';
import {
  MdPeople,
  MdFolder,
  MdBarChart,
  MdGpsFixed,
  MdRefresh,
} from 'react-icons/md';

import { DashboardMRIService } from 'services/dashboard-mri.service';
import type { MRIDashboardStats } from 'types/dashboard';
import { EMPTY_DASHBOARD } from 'types/dashboard';

import StatCard from 'components/admin/dashboard-mri/StatCard';
import PipelineDonut from 'components/admin/dashboard-mri/PipelineDonut';
import DemografiaChart from 'components/admin/dashboard-mri/DemografiaChart';
import T2StarSummary from 'components/admin/dashboard-mri/T2StarSummary';
import AdquisicionesChart from 'components/admin/dashboard-mri/AdquisicionesChart';
import CondicionRiesgoChart from 'components/admin/dashboard-mri/CondicionRiesgoChart';
import T2StarBySitio from 'components/admin/dashboard-mri/T2StarBySitio';
import SujetosTable from 'components/admin/dashboard-mri/SujetosTable';

const AUTO_REFRESH_MS = 5 * 60 * 1000; // 5 minutes

const Dashboard = () => {
  const uiText = useUiText();
  const tr = useLabels();
  const [stats, setStats] = useState<MRIDashboardStats>(EMPTY_DASHBOARD);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [lastUpdated, setLastUpdated] = useState<string>('');

  const fetchData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      DashboardMRIService.invalidateCache();
      const data = await DashboardMRIService.fetchStats();
      setStats(data);
      setLastUpdated(new Date().toLocaleTimeString(currentRegion()));
    } catch (err) {
      console.error('[Dashboard] Error fetching stats:', err);
      setError('Error al cargar los datos del dashboard. Intente de nuevo.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchData();
    const interval = setInterval(fetchData, AUTO_REFRESH_MS);
    return () => clearInterval(interval);
  }, [fetchData]);

  // --- Skeleton placeholder ---
  const Skeleton = ({ className }: { className?: string }) => (
    <div
      className={`animate-pulse rounded-[20px] bg-gray-200 dark:bg-navy-700 ${className || ''}`}
    />
  );

  // --- Error banner ---
  if (error && !loading) {
    return (
      <div className="mt-3">
        <div className="flex items-center justify-between mb-6">
          <div>
            <h1 className="text-2xl font-bold text-navy-700 dark:text-white">
              {tr('Panel MRI-UTE')}
            </h1>
            <p className="text-sm text-gray-500">
              {uiText("Estadisticas del estudio de resonancia magnetica")}
            </p>
          </div>
        </div>
        <div className="rounded-[20px] bg-red-50 p-6 text-center dark:bg-red-900/20">
          <p className="mb-3 text-sm text-red-600 dark:text-red-400">{uiText(error)}</p>
          <button
            onClick={fetchData}
            className="rounded-lg bg-red-500 px-4 py-2 text-sm font-medium text-white hover:bg-red-600"
          >
            {uiText("Reintentar")}
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="mt-3">
      {/* Header */}
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-2xl font-bold text-navy-700 dark:text-white">
            {tr('Panel MRI-UTE')}
          </h1>
          <p className="text-sm text-gray-500">
            {uiText("Estadisticas del estudio de resonancia magnetica")}
          </p>
        </div>
        <div className="flex items-center gap-3">
          {lastUpdated && (
            <span className="text-xs text-gray-400">
              {uiText("Actualizado:")} {lastUpdated}
            </span>
          )}
          <button
            onClick={fetchData}
            disabled={loading}
            className="flex items-center gap-1.5 rounded-lg bg-brand-500 px-3 py-2 text-sm font-medium text-white hover:bg-brand-600 disabled:opacity-50"
          >
            <MdRefresh className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
            {uiText("Actualizar")}
          </button>
        </div>
      </div>

      {/* Row 1: Stat Cards */}
      {loading ? (
        <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
          <Skeleton className="h-[90px]" />
          <Skeleton className="h-[90px]" />
          <Skeleton className="h-[90px]" />
          <Skeleton className="h-[90px]" />
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
          <StatCard
            icon={<MdPeople className="h-6 w-6" />}
            title={uiText("Sujetos registrados")}
            value={stats.pacientes.total_pacientes}
          />
          <StatCard
            icon={<MdFolder className="h-6 w-6" />}
            title={uiText("Estudios cargados")}
            value={stats.estudios.total_estudios}
          />
          <StatCard
            icon={<MdBarChart className="h-6 w-6" />}
            title={uiText("Análisis T2*")}
            value={stats.t2star.total_analisis}
          />
          {/*
            PRD 15: antes «Convergencia 100%» — converged no implica fiable
            (un ajuste con parámetros en tope converge) y la tarjeta no
            informaba nada. Ahora: % de fiables sobre EVALUADOS, con n.
            Los análisis previos a la feature de fiabilidad no cuentan en
            contra (no se comprobó, no falló).
          */}
          <StatCard
            icon={<MdGpsFixed className="h-6 w-6" />}
            title={uiText("Ajustes fiables")}
            value={
              stats.t2star.fiables_pct != null
                ? `${stats.t2star.fiables_pct}%`
                : '—'
            }
          />
        </div>
      )}

      {/* Row 2: Pipeline Donut + T2* Summary */}
      <div className="mt-5 grid grid-cols-1 gap-5 lg:grid-cols-2">
        {loading ? (
          <>
            <Skeleton className="h-[340px]" />
            <Skeleton className="h-[340px]" />
          </>
        ) : (
          <>
            <PipelineDonut porEstado={stats.estudios.por_estado} />
            <T2StarSummary t2star={stats.t2star} />
          </>
        )}
      </div>

      {/* Row 3: Adquisiciones por Mes */}
      <div className="mt-5">
        {loading ? (
          <Skeleton className="h-[370px]" />
        ) : (
          <AdquisicionesChart
            adquisicionesPorMes={stats.pacientes.adquisiciones_por_mes}
            estudiosPorMes={stats.estudios.estudios_por_mes}
          />
        )}
      </div>

      {/* Row 4: Demografia + Condiciones de Riesgo */}
      <div className="mt-5 grid grid-cols-1 gap-5 lg:grid-cols-3">
        {loading ? (
          <>
            <Skeleton className="h-[340px] lg:col-span-2" />
            <Skeleton className="h-[340px]" />
          </>
        ) : (
          <>
            <div className="lg:col-span-2">
              <DemografiaChart
                porSexo={stats.pacientes.por_sexo}
                porSitio={stats.pacientes.por_sitio}
              />
            </div>
            <CondicionRiesgoChart
              porCondicion={stats.pacientes.por_condicion_riesgo}
            />
          </>
        )}
      </div>

      {/* Row 5: T2* by Sitio */}
      <div className="mt-5">
        {loading ? (
          <Skeleton className="h-[370px]" />
        ) : (
          <T2StarBySitio porSitio={stats.t2star.por_sitio} />
        )}
      </div>

      {/* Row 6: Sujetos Summary */}
      <div className="mt-5">
        {loading ? (
          <Skeleton className="h-[200px]" />
        ) : (
          <SujetosTable
            totalPacientes={stats.pacientes.total_pacientes}
            edadMedia={stats.pacientes.edad_media}
            imcMedio={stats.pacientes.imc_medio}
            porcentajeFarmaco={stats.pacientes.porcentaje_farmaco}
          />
        )}
      </div>
    </div>
  );
};

export default Dashboard;
