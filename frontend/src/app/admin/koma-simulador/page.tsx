'use client';

import { useUiText } from 'components/Language';
/**
 * Simulador KomaMRI — página del panel admin.
 *
 * FASE B: flujo funcional completo sobre los endpoints existentes.
 *   Scanner → Fantoma → Secuencia → Simular → Resultados
 *   + historial de jobs + log post-mortem.
 */

import { useEffect, useState } from 'react';
import { MdScience, MdArrowBack, MdArrowForward } from 'react-icons/md';
import { FaGithub } from 'react-icons/fa';
import Swal from 'sweetalert2';

import Card from 'components/card';
import HealthBadge from 'components/admin/koma/HealthBadge';
import KomaGuide from 'components/admin/koma/KomaGuide';
import ScannerForm from 'components/admin/koma/ScannerForm';
import PhantomPicker from 'components/admin/koma/PhantomPicker';
import SequencePicker from 'components/admin/koma/SequencePicker';
import SimPanel, { SimParams } from 'components/admin/koma/SimPanel';
import LiveConsole from 'components/admin/koma/LiveConsole';
import ResultsViewer from 'components/admin/koma/ResultsViewer';
import JobsHistoryPanel from 'components/admin/koma/JobsHistoryPanel';

import { KomaService } from 'services/koma.service';
import type {
  JobResult,
  PhantomSpec,
  ScannerSpec,
  SequenceSpec,
  SimulateRequest,
} from 'types/koma.types';

const STEPS = ['Scanner', 'Fantoma', 'Secuencia', 'Simular', 'Resultados'] as const;

export default function KomaSimuladorPage() {
  const uiText = useUiText();
  const [step, setStep] = useState(0);

  // Estado del wizard
  const [scanner, setScanner] = useState<ScannerSpec>({});
  const [phantom, setPhantom] = useState<PhantomSpec>({ type: 'brain2D' });
  const [sequence, setSequence] = useState<SequenceSpec>({ source: 'default' });
  const [epiReady, setEpiReady] = useState(false);
  const invalidEpi = sequence.source === 'epi_blipped' && !epiReady;
  const [simParams, setSimParams] = useState<SimParams>({
    gpu: true,
    auto_reconstruct: true,
  });

  const [running, setRunning] = useState(false);
  const [currentJob, setCurrentJob] = useState<JobResult | null>(null);
  const [jobsRefreshKey, setJobsRefreshKey] = useState(0);
  const [gpuAvailable, setGpuAvailable] = useState(false);
  const [liveLog, setLiveLog] = useState('');

  useEffect(() => {
    KomaService.health()
      .then((h) => setGpuAvailable(h.gpu_available))
      .catch(() => setGpuAvailable(false));
  }, []);

  const cleanScanner = (s: ScannerSpec): ScannerSpec | undefined => {
    const e = Object.fromEntries(Object.entries(s).filter(([, v]) => v != null && !Number.isNaN(v)));
    return Object.keys(e).length ? e : undefined;
  };

  const runSimulation = async () => {
    const name =
      `koma_${phantom.type}_` +
      (sequence.source === 'default' ? 'epi' : (sequence.path?.split('/').pop()?.slice(0, 20) ?? 'seq'));

    const payload: SimulateRequest = {
      name,
      sequence,
      phantom,
      scanner: cleanScanner(scanner),
      sim_params: { gpu: simParams.gpu && gpuAvailable },
      auto_reconstruct: simParams.auto_reconstruct,
      recon: simParams.reconSize ? { reconSize: simParams.reconSize } : undefined,
    };

    setRunning(true);
    setLiveLog('');
    setCurrentJob(null);

    let jobId = '';
    try {
      const start = await KomaService.simulate(payload);
      jobId = start.job_id;
      setJobsRefreshKey((k) => k + 1);
    } catch (e: any) {
      setRunning(false);
      Swal.fire('Error', uiText(e.message) ?? uiText("No se pudo lanzar la simulación"), 'error');
      return;
    }

    // Polling de log incremental + estado hasta done
    let offset = 0;
    const poll = async () => {
      try {
        const lg = await KomaService.jobLog(jobId, offset);
        offset = lg.offset;
        if (lg.chunk) setLiveLog((prev) => prev + lg.chunk);
        if (lg.done) {
          const job = await KomaService.getJob(jobId);
          setCurrentJob(job);
          setRunning(false);
          setJobsRefreshKey((k) => k + 1);
          setStep(4);
          if (job.status === 'failed') {
            Swal.fire(uiText("La simulación falló"), uiText(job.error) ?? uiText("Error desconocido"), 'error');
          } else {
            Swal.fire({
              icon: 'success',
              title: uiText("Simulación completada"),
              text: `${job.elapsed_s}s · ${job.gpu_used ? 'GPU' : 'CPU'}`,
              timer: 2500,
              showConfirmButton: false,
            });
          }
          return;
        }
        setTimeout(poll, 800);
      } catch (e: any) {
        setRunning(false);
        Swal.fire('Error', uiText(e.message) ?? uiText("Error siguiendo la simulación"), 'error');
      }
    };
    poll();
  };

  const renderStep = () => {
    switch (step) {
      case 0:
        return <ScannerForm value={scanner} onChange={setScanner} />;
      case 1:
        return <PhantomPicker value={phantom} onChange={setPhantom} />;
      case 2:
        return <SequencePicker value={sequence} onChange={setSequence} epiReady={epiReady} onReady={setEpiReady} />;
      case 3:
        return (
          <div>
            <SimPanel
              value={simParams}
              onChange={setSimParams}
              onRun={runSimulation}
              running={running}
              gpuAvailable={gpuAvailable}
            />
            {(running || liveLog) && <LiveConsole log={liveLog} running={running} />}
          </div>
        );
      case 4:
        return <ResultsViewer job={currentJob} />;
      default:
        return null;
    }
  };

  return (
    <div className="mt-3 grid grid-cols-1 gap-5 xl:grid-cols-3">
      {/* Columna principal */}
      <Card extra="xl:col-span-2 p-5">
        <header className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="flex items-center gap-2 text-xl font-bold text-navy-700 dark:text-white">
            <MdScience className="h-6 w-6" /> {uiText("Simulador KomaMRI")}
          </h2>
          <div className="flex items-center gap-3">
            <a
              href="https://juliahealth.org/KomaMRI.jl/stable/"
              target="_blank"
              rel="noopener noreferrer"
              title={uiText("Documentación de KomaMRI")}
              className="flex items-center rounded-lg p-1 transition-opacity hover:opacity-70"
            >
              <img src="/svg/koma-logo.svg" alt={uiText("KomaMRI docs")} className="h-6 w-auto" />
            </a>
            <a
              href="https://github.com/JuliaHealth/KomaMRI.jl"
              target="_blank"
              rel="noopener noreferrer"
              title={uiText("Repositorio KomaMRI.jl en GitHub")}
              className="text-navy-700 transition-colors hover:text-brand-500 dark:text-white"
            >
              <FaGithub className="h-6 w-6" />
            </a>
            <HealthBadge />
          </div>
        </header>

        {/* Stepper */}
        <nav className="mt-5 flex flex-wrap gap-2">
          {STEPS.map((s, i) => (
            <button
              key={s}
              onClick={() => setStep(i)}
              disabled={i === 3 && invalidEpi}
              className={`rounded-full px-3 py-1 text-sm font-medium transition-colors ${
                i === step
                  ? 'bg-brand-500 text-white'
                  : 'bg-gray-100 text-gray-600 hover:bg-gray-200 dark:bg-navy-700 dark:text-gray-300'
              }`}
            >
              {i + 1}. {s}
            </button>
          ))}
        </nav>

        {/* Contenido del paso activo */}
        <section className="mt-6 min-h-[220px]">{renderStep()}</section>

        {/* Navegación */}
        <footer className="mt-6 flex justify-between border-t border-gray-100 pt-4 dark:border-navy-700">
          <button
            onClick={() => setStep((s) => Math.max(0, s - 1))}
            disabled={step === 0}
            className="inline-flex items-center gap-1 rounded-xl px-4 py-2 text-sm font-medium text-gray-600 hover:bg-gray-100 disabled:opacity-40 dark:text-gray-300 dark:hover:bg-navy-700"
          >
            <MdArrowBack /> {uiText("Atrás")}
          </button>
          {step < STEPS.length - 1 && (
            <button
              onClick={() => setStep((s) => Math.min(STEPS.length - 1, s + 1))}
              disabled={step === 2 && invalidEpi}
              className="inline-flex items-center gap-1 rounded-xl bg-brand-500 px-4 py-2 text-sm font-medium text-white hover:bg-brand-600"
            >
              {uiText("Siguiente")} <MdArrowForward />
            </button>
          )}
        </footer>
      </Card>

      {/* Columna lateral */}
      <div className="flex flex-col gap-5">
        <KomaGuide />
        <JobsHistoryPanel
          refreshKey={jobsRefreshKey}
          activeId={currentJob?.job_id}
          onSelect={(j) => {
            setCurrentJob(j);
            setStep(4);
          }}
        />
      </div>
    </div>
  );
}
