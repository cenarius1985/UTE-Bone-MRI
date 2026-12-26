import { useUiText } from 'components/Language';
import type { JointFit, JointProfile } from 'types/tricomponent.types';

const ms = (v: number | null) => v == null ? 'abierto' : (v / 1000).toFixed(2);

function Profile({ curve, label, value }: { curve: JointProfile; label: string; value: number }) {
  const uiText = useUiText();
  const start = Math.log(curve.us[0]);
  const end = Math.log(curve.us[curve.us.length - 1]);
  const x = (u: number) => 36 + 320 * (Math.log(u) - start) / (end - start);
  const cap = Math.max(10, Math.ceil(curve.cutoff * 1.25));
  const y = (d: number) => 130 - Math.max(0, Math.min(cap, d)) * 110 / cap;
  return (
    <div>
      <h4 className="font-semibold">{uiText(label)} · {ms(value)} ms</h4>
      <div className="text-xs">{curve.valid
        ? uiText("IC 95 % aproximado · {{0}} – {{1}} ms", ms(curve.lower), ms(curve.upper))
        : uiText("Perfil inestable o con varias soluciones")}</div>
      <svg viewBox="0 0 395 166" role="img" aria-label={label + ', perfil de verosimilitud'}>
        <path d="M36 20V130H356" stroke="currentColor" fill="none" />
        <path d={`M36 ${y(curve.cutoff)}H356`} stroke="#d97706" strokeDasharray="4 3" />
        <polyline fill="none" stroke="#0891b2" strokeWidth="2"
          points={curve.us.map((u, i) => x(u) + ',' + y(curve.delta[i])).join(' ')} />
        {curve.us.map((u, i) => (
          <circle key={u} cx={x(u)} cy={y(curve.delta[i])} r="3" fill="#0891b2">
            <title>{ms(u)} ms · Δ = {curve.delta[i].toFixed(3)}</title>
          </circle>
        ))}
        <g fontSize="11" fill="currentColor">
          <text x="5" y="24">≥{cap}</text><text x="5" y={y(curve.cutoff) + 4}>{curve.cutoff.toFixed(2)}</text><text x="20" y="134">0</text>
          <text x="36" y="148">{ms(curve.us[0])}</text>
          <text x="196" y="148" textAnchor="middle">{uiText("T2* (ms, escala log)")}</text>
          <text x="356" y="148" textAnchor="end">{ms(curve.us[curve.us.length - 1])}</text>
        </g>
      </svg>
    </div>
  );
}

export default function JointPanel({ fit }: { fit: JointFit }) {
  const uiText = useUiText();
  if ('error' in fit) return <p role="alert">{uiText(fit.error)}</p>;
  const stable = fit.converged && fit.pw.closed && fit.bm.closed && !fit.flags.length;
  return (
    <section className="space-y-3 rounded-xl bg-white p-5 text-sm dark:bg-navy-800">
      <h3 className="font-bold">{uiText("Ajuste conjunto de cortical y médula · exploratorio")}</h3>
      <p>{uiText("Agua ligada")} {ms(fit.bw_us)} {uiText("ms · ΔAICc (dos − tres componentes)")} {fit.comparison_ok && fit.converged
        ? fit.delta_aicc.toFixed(2) : uiText("sin convergencia")}{uiText(". Un valor positivo favorece tres componentes.")}</p>
      {!stable && <p className="font-semibold">{uiText("Interpretar con cautela. Hay límites activos, perfiles abiertos o problemas de convergencia.")} {fit.flags.join(', ')}</p>}
      <div className="grid gap-4 md:grid-cols-2">
        <Profile curve={fit.pw} value={fit.pw_us} label={uiText("Agua de poro")} />
        <Profile curve={fit.bm} value={fit.bm_us} label={uiText("Grasa compartida")} />
      </div>
      <p className="text-xs">{uiText("El eje vertical muestra el cambio en −2 log L. La línea discontinua marca el umbral aproximado del 95 %. Los intervalos pueden ser imprecisos cerca de un límite.")}</p>
    </section>
  );
}
