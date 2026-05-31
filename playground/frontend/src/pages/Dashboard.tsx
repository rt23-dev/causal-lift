import { useEffect, useState } from "react";
import {
  deleteExperiment,
  type ExperimentSummary,
  listExperiments,
  logout,
  type User,
} from "../api";

interface Props {
  user: User;
  onSignOut: () => void;
  onNewHoldout: () => void;
  onOpen: (id: string) => void;
}

const TYPE_LABEL: Record<string, string> = {
  mmm: "MMM analysis",
  holdout_design: "Holdout — designed",
  holdout_result: "Holdout — result",
};

const TYPE_STYLE: Record<string, string> = {
  mmm: "bg-violet-100 text-violet-700",
  holdout_design: "bg-amber-100 text-amber-700",
  holdout_result: "bg-emerald-100 text-emerald-700",
};

function timeAgo(seconds: number): string {
  const diff = Math.floor(Date.now() / 1000) - seconds;
  if (diff < 60) return `${diff}s ago`;
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return `${Math.floor(diff / 86400)}d ago`;
}

export default function Dashboard({ user, onSignOut, onNewHoldout, onOpen }: Props) {
  const [experiments, setExperiments] = useState<ExperimentSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string>("");

  async function refresh() {
    try {
      setExperiments(await listExperiments());
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    refresh();
  }, []);

  async function handleDelete(id: string) {
    if (!confirm("Delete this experiment? This can't be undone.")) return;
    await deleteExperiment(id);
    refresh();
  }

  async function handleSignOut() {
    await logout();
    onSignOut();
  }

  return (
    <div className="min-h-screen bg-slate-50">
      {/* Header */}
      <header className="bg-white border-b border-slate-100 sticky top-0 z-10">
        <div className="max-w-5xl mx-auto px-6 py-4 flex items-center justify-between">
          <div>
            <h1 className="font-extrabold text-slate-900 tracking-tight">
              causal-<span className="text-indigo-600">lift</span>
            </h1>
            <p className="text-xs text-slate-400">{user.email}</p>
          </div>
          <div className="flex items-center gap-3">
            <button
              onClick={onNewHoldout}
              className="bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-semibold px-4 py-2 rounded-lg"
            >
              + New holdout
            </button>
            <button
              onClick={handleSignOut}
              className="text-sm text-slate-500 hover:text-slate-700"
            >
              Sign out
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-5xl mx-auto px-6 py-8 space-y-6">
        <div>
          <h2 className="text-xl font-bold text-slate-900">Your experiments</h2>
          <p className="text-sm text-slate-500 mt-1">
            Designs you saved and analyses you ran.  Click any row to view results
            or add post-experiment data.
          </p>
        </div>

        {error && (
          <div className="bg-red-50 border border-red-200 rounded-xl p-4 text-sm text-red-700">
            {error}
          </div>
        )}

        {loading ? (
          <div className="flex items-center justify-center py-12">
            <div className="w-8 h-8 rounded-full border-4 border-indigo-200 border-t-indigo-600 animate-spin" />
          </div>
        ) : experiments.length === 0 ? (
          <EmptyState onNewHoldout={onNewHoldout} />
        ) : (
          <div className="bg-white rounded-2xl border border-slate-100 shadow-sm overflow-hidden">
            <table className="w-full text-sm">
              <thead className="bg-slate-50 text-xs uppercase tracking-wider text-slate-400">
                <tr>
                  <th className="text-left px-6 py-3 font-semibold">Name</th>
                  <th className="text-left px-6 py-3 font-semibold">Type</th>
                  <th className="text-left px-6 py-3 font-semibold">Created</th>
                  <th className="text-right px-6 py-3 font-semibold">Actions</th>
                </tr>
              </thead>
              <tbody>
                {experiments.map((exp) => (
                  <tr key={exp.id} className="border-t border-slate-100 hover:bg-slate-50">
                    <td className="px-6 py-3">
                      <button
                        onClick={() => onOpen(exp.id)}
                        className="text-left font-medium text-slate-800 hover:text-indigo-600"
                      >
                        {exp.name}
                      </button>
                    </td>
                    <td className="px-6 py-3">
                      <span
                        className={`text-xs font-semibold px-2.5 py-0.5 rounded-full ${TYPE_STYLE[exp.type]}`}
                      >
                        {TYPE_LABEL[exp.type]}
                      </span>
                    </td>
                    <td className="px-6 py-3 text-slate-500">{timeAgo(exp.created_at)}</td>
                    <td className="px-6 py-3 text-right">
                      <button
                        onClick={() => handleDelete(exp.id)}
                        className="text-xs text-red-500 hover:text-red-700"
                      >
                        Delete
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </main>
    </div>
  );
}

function EmptyState({ onNewHoldout }: { onNewHoldout: () => void }) {
  return (
    <div className="bg-white rounded-2xl border border-dashed border-slate-200 p-12 text-center space-y-4">
      <div className="text-5xl">🧪</div>
      <h3 className="font-bold text-slate-900">No experiments yet</h3>
      <p className="text-sm text-slate-500 max-w-md mx-auto">
        Start by designing a geo or SKU-level holdout. Upload baseline revenue,
        pick the units to test, and we'll compute the statistical power before
        you commit any budget.
      </p>
      <button
        onClick={onNewHoldout}
        className="bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-semibold px-4 py-2 rounded-lg"
      >
        Design your first holdout
      </button>
    </div>
  );
}
