import { ArrowLeft } from "lucide-react";
import { useEffect, useState } from "react";
import { analyzeHoldout, type Experiment, getExperiment } from "../api";
import { FamilyField, PRODUCT_UNITS } from "../components/FamilyField";

interface Props {
  experimentId: string;
  onBack: () => void;
  onCreated: (id: string) => void;
}

export default function ExperimentView({ experimentId, onBack, onCreated }: Props) {
  const [exp, setExp] = useState<Experiment | null>(null);
  const [error, setError] = useState<string>("");

  useEffect(() => {
    getExperiment(experimentId)
      .then(setExp)
      .catch((e) => setError((e as Error).message));
  }, [experimentId]);

  if (error) {
    return (
      <Shell onBack={onBack}>
        <div className="bg-red-50 border border-red-200 rounded-xl p-4 text-sm text-red-700">
          {error}
        </div>
      </Shell>
    );
  }

  if (!exp) {
    return (
      <Shell onBack={onBack}>
        <div className="flex items-center justify-center py-12">
          <div className="w-8 h-8 rounded-full border-4 border-indigo-200 border-t-indigo-600 animate-spin" />
        </div>
      </Shell>
    );
  }

  return (
    <Shell onBack={onBack} title={exp.name}>
      {exp.type === "holdout_design" && <DesignView exp={exp} onCreated={onCreated} />}
      {exp.type === "holdout_result" && <ResultView exp={exp} />}
      {exp.type === "mmm" && <MmmView exp={exp} />}
    </Shell>
  );
}

function Shell({
  children,
  onBack,
  title,
}: {
  children: React.ReactNode;
  onBack: () => void;
  title?: string;
}) {
  return (
    <div className="min-h-screen bg-slate-50">
      <header className="bg-white border-b border-slate-100 sticky top-0 z-10">
        <div className="max-w-4xl mx-auto px-6 py-4 flex items-center gap-3">
          <button onClick={onBack} className="text-slate-400 hover:text-slate-600">
            <ArrowLeft className="w-5 h-5" />
          </button>
          <h1 className="font-extrabold text-slate-900">{title ?? "Experiment"}</h1>
        </div>
      </header>
      <main className="max-w-4xl mx-auto px-6 py-8 space-y-6">{children}</main>
    </div>
  );
}

// ── Holdout design view (with "add post data" panel) ──────────────────────────

function DesignView({ exp, onCreated }: { exp: Experiment; onCreated: (id: string) => void }) {
  const d = exp.payload.design;
  const cfg = exp.payload.config;

  return (
    <>
      <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-6 space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="font-bold text-slate-900">Experiment design</h2>
          <span className="text-xs font-semibold bg-amber-100 text-amber-700 px-3 py-1 rounded-full">
            Awaiting results
          </span>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <Stat label="Treated units" value={countLabel(d.treated_geos, d.treated_families)} />
          <Stat label="Control units" value={countLabel(d.control_geos, d.control_families)} />
          <Stat label="Duration" value={`${d.duration_weeks} wks`} />
          <Stat
            label="Sig level"
            value={`α=${(d.significance_level * 100).toFixed(0)}%`}
          />
        </div>

        <div className="bg-slate-50 rounded-xl p-4 space-y-2 text-sm">
          {d.treated_families && (
            <div className="flex justify-between gap-4">
              <span className="text-slate-500">Treated families</span>
              <span className="font-mono text-slate-800 text-right">
                {d.treated_families.join(", ")}
              </span>
            </div>
          )}
          <div className="flex justify-between gap-4">
            <span className="text-slate-500 shrink-0">Treated units</span>
            <span className="font-mono text-slate-800 text-right">{d.treated_geos.join(", ")}</span>
          </div>
          {d.assignment === "random" && (
            <div className="flex justify-between">
              <span className="text-slate-500">Assignment</span>
              <span className="font-semibold text-slate-800">Random (seed {d.seed})</span>
            </div>
          )}
          <div className="flex justify-between">
            <span className="text-slate-500">Power at expected lift</span>
            <span className="font-semibold text-slate-800">
              {(d.power_at_expected_lift * 100).toFixed(0)}%
            </span>
          </div>
          <div className="flex justify-between">
            <span className="text-slate-500">Min detectable effect (80% power)</span>
            <span className="font-semibold text-slate-800">
              {percent(d.minimum_detectable_effect)}
            </span>
          </div>
          <div className="flex justify-between">
            <span className="text-slate-500">Treated/control similarity</span>
            <span className="font-semibold text-slate-800">
              {d.similarity_score.toFixed(2)}{" "}
              <span className="text-xs text-slate-400">
                ({d.similarity_score > 0.7 ? "good" : d.similarity_score > 0.5 ? "ok" : "poor"})
              </span>
            </span>
          </div>
        </div>

        <p className="text-xs text-slate-500 leading-relaxed">{d.rationale}</p>
        <Warnings items={d.warnings} />
      </div>

      <AddResultPanel
        parentId={exp.id}
        treatedUnits={d.treated_geos}
        unitColumn={cfg.unit_column}
        familyColumn={cfg.family_column ?? ""}
        onCreated={onCreated}
      />
    </>
  );
}

function AddResultPanel({
  parentId,
  treatedUnits,
  unitColumn,
  familyColumn,
  onCreated,
}: {
  parentId: string;
  treatedUnits: string[];
  unitColumn: string;
  familyColumn: string;
  onCreated: (id: string) => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [family, setFamily] = useState(familyColumn);
  const [preEnd, setPreEnd] = useState("");
  const [postStart, setPostStart] = useState("");
  const [spendChange, setSpendChange] = useState<string>("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!file || !preEnd || !postStart) {
      setError("Upload the post-experiment CSV and fill both date fields.");
      return;
    }
    setSubmitting(true);
    setError("");
    try {
      const exp = await analyzeHoldout(file, {
        parent_id: parentId,
        pre_period_end: preEnd,
        post_period_start: postStart,
        treated_units: treatedUnits,
        spend_change: spendChange ? parseFloat(spendChange) : undefined,
        unit_column: unitColumn,
        family_column: family.trim() || undefined,
      });
      onCreated(exp.id);
    } catch (err) {
      setError((err as Error).message);
      setSubmitting(false);
    }
  }

  return (
    <form
      onSubmit={submit}
      className="bg-white rounded-2xl border border-slate-100 shadow-sm p-6 space-y-4"
    >
      <div>
        <h2 className="font-bold text-slate-900">Add results when the test is done</h2>
        <p className="text-xs text-slate-500 mt-1">
          Upload combined pre + post period data with the same{" "}
          <code>{unitColumn}</code> column. We'll compute the verdict.
        </p>
      </div>

      <label
        htmlFor="result-file"
        className={`block rounded-2xl border-2 border-dashed p-4 cursor-pointer text-center transition-colors ${
          file
            ? "border-emerald-400 bg-emerald-50"
            : "border-slate-200 hover:border-indigo-300 hover:bg-slate-50"
        }`}
      >
        <input
          id="result-file"
          type="file"
          accept=".csv"
          className="sr-only"
          onChange={(e) => setFile(e.target.files?.[0] || null)}
        />
        <p className="font-semibold text-slate-700 text-sm">
          {file ? file.name : "Upload post-experiment CSV"}
        </p>
      </label>

      {PRODUCT_UNITS.includes(unitColumn) && <FamilyField value={family} onChange={setFamily} />}

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <DateField label="Pre-period ends" value={preEnd} onChange={setPreEnd} />
        <DateField label="Post-period starts" value={postStart} onChange={setPostStart} />
        <div>
          <label className="block text-xs font-semibold text-slate-500 uppercase tracking-wide mb-1.5">
            Spend change ($)
          </label>
          <input
            type="number"
            value={spendChange}
            onChange={(e) => setSpendChange(e.target.value)}
            placeholder="optional"
            className="w-full rounded-xl border border-slate-200 px-3 py-2 focus:outline-none focus:ring-2 focus:ring-indigo-300"
          />
        </div>
      </div>

      {error && (
        <div className="bg-red-50 border border-red-200 rounded-xl p-3 text-sm text-red-700">
          {error}
        </div>
      )}

      <button
        type="submit"
        disabled={submitting}
        className="w-full bg-indigo-600 hover:bg-indigo-700 disabled:bg-slate-300 text-white font-semibold py-3 rounded-xl"
      >
        {submitting ? "Analysing…" : "Run analysis"}
      </button>
    </form>
  );
}

function DateField({
  label,
  value,
  onChange,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
}) {
  return (
    <div>
      <label className="block text-xs font-semibold text-slate-500 uppercase tracking-wide mb-1.5">
        {label}
      </label>
      <input
        type="date"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="w-full rounded-xl border border-slate-200 px-3 py-2 focus:outline-none focus:ring-2 focus:ring-indigo-300"
      />
    </div>
  );
}

// ── Result view ───────────────────────────────────────────────────────────────

const VERDICT_STYLE: Record<string, { bg: string; text: string; label: string }> = {
  LIFT_DETECTED: { bg: "bg-emerald-100", text: "text-emerald-700", label: "Lift detected" },
  NEGATIVE_LIFT: { bg: "bg-red-100", text: "text-red-700", label: "Negative lift" },
  NO_EFFECT: { bg: "bg-slate-100", text: "text-slate-600", label: "No effect" },
  INCONCLUSIVE: { bg: "bg-amber-100", text: "text-amber-700", label: "Inconclusive" },
};

function ResultView({ exp }: { exp: Experiment }) {
  const r = exp.payload.result;
  const style = VERDICT_STYLE[r.verdict] ?? VERDICT_STYLE.INCONCLUSIVE;
  const [ciLo, ciHi] = r.confidence_interval as [number | null, number | null];

  return (
    <>
      <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-6 space-y-4">
        <div className="flex items-center justify-between">
          <span
            className={`text-sm font-bold px-3 py-1 rounded-full ${style.bg} ${style.text}`}
          >
            {style.label}
          </span>
          {r.p_value !== undefined && (
            <span className="text-xs text-slate-400">p = {r.p_value.toFixed(3)}</span>
          )}
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <Stat
            label="Measured lift"
            value={`${(r.measured_lift_pct * 100).toFixed(1)}%`}
            highlight
          />
          <Stat
            label="95% CI"
            value={ciLo === null ? "Not testable" : `[${percent(ciLo)}, ${percent(ciHi)}]`}
          />
          {r.implied_iroas !== null && r.implied_iroas !== undefined && (
            <Stat label="Implied iROAS" value={`${r.implied_iroas.toFixed(2)}x`} />
          )}
          {r.spend_change !== null && r.spend_change !== undefined && (
            <Stat
              label="Spend change"
              value={`$${Number(r.spend_change).toLocaleString()}`}
            />
          )}
        </div>

        <div className="bg-slate-50 rounded-xl p-4 space-y-2 text-sm">
          {r.treated_families && (
            <div className="flex justify-between gap-4">
              <span className="text-slate-500">Treated families</span>
              <span className="font-mono text-slate-800 text-right">
                {r.treated_families.join(", ")}
              </span>
            </div>
          )}
          <div className="flex justify-between gap-4">
            <span className="text-slate-500 shrink-0">Treated units</span>
            <span className="font-mono text-slate-800 text-right">{r.treated_geos.join(", ")}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-slate-500">Controls</span>
            <span className="font-semibold text-slate-800">
              {countLabel(r.control_geos, r.control_families)}
            </span>
          </div>
          <div className="flex justify-between">
            <span className="text-slate-500">Pre-period weekly average (treated)</span>
            <span className="font-semibold text-slate-800">
              ${Math.round(r.pre_period_treated_baseline).toLocaleString()}
            </span>
          </div>
          <div className="flex justify-between">
            <span className="text-slate-500">Post-period weekly average (treated)</span>
            <span className="font-semibold text-slate-800">
              ${Math.round(r.post_period_treated_actual).toLocaleString()}
            </span>
          </div>
          <div className="flex justify-between">
            <span className="text-slate-500">Counterfactual estimate</span>
            <span className="font-semibold text-slate-800">
              ${Math.round(r.counterfactual_estimate).toLocaleString()}
            </span>
          </div>
        </div>

        <p className="text-xs text-slate-500 leading-relaxed">{r.rationale}</p>
        <Warnings items={r.warnings} />
      </div>
    </>
  );
}

// ── MMM view (existing) ───────────────────────────────────────────────────────

function MmmView({ exp }: { exp: Experiment }) {
  const r = exp.payload.result;
  return (
    <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-6 space-y-4">
      <h2 className="font-bold text-slate-900">MMM result</h2>
      <p className="text-sm text-slate-500">
        Method: {r.method_used} · R²={r.r_squared} · {r.observations} observations
      </p>
      <table className="w-full text-sm">
        <thead className="text-xs uppercase tracking-wider text-slate-400">
          <tr>
            <th className="text-left py-2">Channel</th>
            <th className="text-right py-2">iROAS</th>
            <th className="text-right py-2">CI</th>
            <th className="text-right py-2">Verdict</th>
          </tr>
        </thead>
        <tbody>
          {r.channels.map((c: any /* eslint-disable-line @typescript-eslint/no-explicit-any */) => (
            <tr key={c.channel} className="border-t border-slate-100">
              <td className="py-2 font-medium">{c.channel}</td>
              <td className="py-2 text-right font-mono">{c.incremental_roas}x</td>
              <td className="py-2 text-right font-mono text-xs text-slate-500">
                [{c.confidence_interval[0]}, {c.confidence_interval[1]}]
              </td>
              <td className="py-2 text-right">
                <span className="text-xs font-semibold">{c.recommendation}</span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ── Small UI primitives ───────────────────────────────────────────────────────

/** The API sends null when a figure could not be calculated. */
function percent(value: number | null): string {
  return value === null ? "—" : `${(value * 100).toFixed(1)}%`;
}

function countLabel(units: string[], families?: string[] | null): string {
  if (!families) return String(units.length);
  return `${units.length} in ${families.length} ${families.length === 1 ? "family" : "families"}`;
}

/** Experiments saved before warnings existed have none. */
function Warnings({ items }: { items?: string[] }) {
  if (!items?.length) return null;
  return (
    <ul className="bg-amber-50 border border-amber-200 rounded-xl p-3 text-sm text-amber-800 space-y-1">
      {items.map((w) => (
        <li key={w}>{w}</li>
      ))}
    </ul>
  );
}

function Stat({
  label,
  value,
  highlight,
}: {
  label: string;
  value: string | number;
  highlight?: boolean;
}) {
  return (
    <div className={`rounded-xl p-3 ${highlight ? "bg-indigo-50" : "bg-slate-50"}`}>
      <p
        className={`text-xs uppercase tracking-wide ${highlight ? "text-indigo-500" : "text-slate-400"}`}
      >
        {label}
      </p>
      <p
        className={`text-lg font-bold ${highlight ? "text-indigo-700" : "text-slate-800"}`}
      >
        {value}
      </p>
    </div>
  );
}
