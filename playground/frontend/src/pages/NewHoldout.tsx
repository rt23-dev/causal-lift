import { ArrowLeft } from "lucide-react";
import { useState } from "react";
import { designHoldout } from "../api";
import { FamilyField, PRODUCT_UNITS } from "../components/FamilyField";

interface Props {
  onBack: () => void;
  onCreated: (id: string) => void;
}

const UNIT_OPTIONS = [
  { value: "geo", label: "Geo / DMA", hint: "Billboard, TV, OOH, podcast geo holdouts" },
  { value: "asin", label: "ASIN", hint: "Amazon Sponsored Products SKU-level" },
  { value: "sku", label: "SKU", hint: "Walmart Connect, generic retail SKU" },
  { value: "store_id", label: "Store", hint: "Physical retail store-level" },
];

export default function NewHoldout({ onBack, onCreated }: Props) {
  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState("");
  const [unitCol, setUnitCol] = useState("geo");
  const [familyCol, setFamilyCol] = useState("family");
  const [nTreated, setNTreated] = useState(3);
  const [durationWeeks, setDurationWeeks] = useState(4);
  const [expectedLiftPct, setExpectedLiftPct] = useState(5);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  const family = PRODUCT_UNITS.includes(unitCol) ? familyCol.trim() : "";

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!file) {
      setError("Please upload a baseline CSV first.");
      return;
    }
    setSubmitting(true);
    setError("");
    try {
      const exp = await designHoldout(file, {
        name: name || "Untitled holdout",
        n_treated: nTreated,
        duration_weeks: durationWeeks,
        expected_lift_pct: expectedLiftPct / 100,
        significance_level: 0.05,
        unit_column: unitCol,
        family_column: family || undefined,
      });
      onCreated(exp.id);
    } catch (err) {
      setError((err as Error).message);
      setSubmitting(false);
    }
  }

  const selectedUnit = UNIT_OPTIONS.find((u) => u.value === unitCol)!;

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="bg-white border-b border-slate-100 sticky top-0 z-10">
        <div className="max-w-3xl mx-auto px-6 py-4 flex items-center gap-3">
          <button onClick={onBack} className="text-slate-400 hover:text-slate-600">
            <ArrowLeft className="w-5 h-5" />
          </button>
          <h1 className="font-extrabold text-slate-900">Design a holdout</h1>
        </div>
      </header>

      <main className="max-w-3xl mx-auto px-6 py-8">
        <form
          onSubmit={submit}
          className="bg-white rounded-2xl border border-slate-100 shadow-sm p-8 space-y-6"
        >
          {/* Name */}
          <div>
            <label className="block text-sm font-semibold text-slate-700 mb-2">
              Experiment name
            </label>
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Q2 Amazon Energy-line holdout"
              className="w-full rounded-xl border border-slate-200 px-4 py-2.5 focus:outline-none focus:ring-2 focus:ring-indigo-300"
            />
          </div>

          {/* Unit column */}
          <div>
            <label className="block text-sm font-semibold text-slate-700 mb-2">
              Unit of randomisation
            </label>
            <div className="grid grid-cols-2 gap-2">
              {UNIT_OPTIONS.map((u) => (
                <button
                  type="button"
                  key={u.value}
                  onClick={() => setUnitCol(u.value)}
                  className={`text-left rounded-xl border p-3 transition-colors ${
                    u.value === unitCol
                      ? "border-indigo-400 bg-indigo-50"
                      : "border-slate-200 hover:bg-slate-50"
                  }`}
                >
                  <p className="font-semibold text-sm text-slate-800">{u.label}</p>
                  <p className="text-xs text-slate-500 mt-0.5">{u.hint}</p>
                </button>
              ))}
            </div>
          </div>

          {PRODUCT_UNITS.includes(unitCol) && (
            <FamilyField value={familyCol} onChange={setFamilyCol} />
          )}

          {/* CSV upload */}
          <div>
            <label className="block text-sm font-semibold text-slate-700 mb-2">
              Baseline data (CSV)
            </label>
            <label
              htmlFor="baseline-file"
              className={`block rounded-2xl border-2 border-dashed p-6 cursor-pointer text-center transition-colors ${
                file
                  ? "border-emerald-400 bg-emerald-50"
                  : "border-slate-200 hover:border-indigo-300 hover:bg-slate-50"
              }`}
            >
              <input
                id="baseline-file"
                type="file"
                accept=".csv"
                className="sr-only"
                onChange={(e) => setFile(e.target.files?.[0] || null)}
              />
              {file ? (
                <>
                  <p className="font-semibold text-slate-800 text-sm">{file.name}</p>
                  <p className="text-xs text-slate-500 mt-0.5">
                    {(file.size / 1024).toFixed(1)} KB · click to replace
                  </p>
                </>
              ) : (
                <>
                  <p className="font-semibold text-slate-700 text-sm">
                    Upload your baseline CSV
                  </p>
                  <p className="text-xs text-slate-500 mt-1">
                    Required columns: <code>date</code>, <code>{selectedUnit.value}</code>,{" "}
                    {family && (
                      <>
                        <code>{family}</code>,{" "}
                      </>
                    )}
                    <code>revenue</code>
                  </p>
                  <p className="text-xs text-slate-400 mt-2">click to browse</p>
                </>
              )}
            </label>
          </div>

          {/* Design knobs */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <Field
              label={family ? "# treated families" : "# treated units"}
              value={nTreated}
              onChange={setNTreated}
              min={1}
              max={20}
            />
            <Field
              label="Duration (weeks)"
              value={durationWeeks}
              onChange={setDurationWeeks}
              min={1}
              max={52}
            />
            <Field
              label="Expected lift (%)"
              value={expectedLiftPct}
              onChange={setExpectedLiftPct}
              min={1}
              max={100}
              step={1}
            />
          </div>

          {error && (
            <div className="bg-red-50 border border-red-200 rounded-xl p-3 text-sm text-red-700">
              {error}
            </div>
          )}

          <div className="flex gap-3">
            <button
              type="submit"
              disabled={submitting || !file}
              className="flex-1 bg-indigo-600 hover:bg-indigo-700 disabled:bg-slate-300 text-white font-semibold py-3 rounded-xl"
            >
              {submitting ? "Designing…" : "Design experiment"}
            </button>
            <button
              type="button"
              onClick={onBack}
              className="px-6 border border-slate-200 hover:bg-slate-50 text-slate-700 font-semibold py-3 rounded-xl"
            >
              Cancel
            </button>
          </div>
        </form>
      </main>
    </div>
  );
}

function Field({
  label,
  value,
  onChange,
  min,
  max,
  step = 1,
}: {
  label: string;
  value: number;
  onChange: (v: number) => void;
  min: number;
  max: number;
  step?: number;
}) {
  return (
    <div>
      <label className="block text-xs font-semibold text-slate-500 uppercase tracking-wide mb-1.5">
        {label}
      </label>
      <input
        type="number"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(e) => onChange(parseFloat(e.target.value) || 0)}
        className="w-full rounded-xl border border-slate-200 px-3 py-2 focus:outline-none focus:ring-2 focus:ring-indigo-300"
      />
    </div>
  );
}
