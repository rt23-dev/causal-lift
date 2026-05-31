import { useState } from "react";
import { requestMagicLink } from "../api";

export default function Login() {
  const [email, setEmail] = useState("");
  const [status, setStatus] = useState<"idle" | "sending" | "sent" | "error">("idle");
  const [error, setError] = useState<string>("");

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setStatus("sending");
    try {
      await requestMagicLink(email);
      setStatus("sent");
    } catch (err) {
      setError((err as Error).message);
      setStatus("error");
    }
  }

  return (
    <div className="min-h-screen flex flex-col items-center justify-center px-4 py-16 bg-slate-50">
      <div className="text-center mb-8">
        <div className="inline-flex items-center gap-2 bg-indigo-100 text-indigo-700 text-xs font-semibold px-3 py-1 rounded-full mb-4">
          ✨ Causal incrementality for retail media
        </div>
        <h1 className="text-4xl font-extrabold text-slate-900 tracking-tight">
          causal-<span className="text-indigo-600">lift</span>
        </h1>
        <p className="mt-3 text-slate-500 text-lg max-w-md">
          Measure Amazon Ads, Walmart, billboard, TV, and podcast incrementality —
          with experiments designed to actually be credible.
        </p>
      </div>

      <form
        onSubmit={submit}
        className="w-full max-w-md bg-white rounded-3xl shadow-xl shadow-slate-200 p-8 space-y-5"
      >
        {status !== "sent" ? (
          <>
            <div>
              <label className="block text-sm font-semibold text-slate-700 mb-2">
                Work email
              </label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@company.com"
                className="w-full rounded-xl border border-slate-200 px-4 py-3 focus:outline-none focus:ring-2 focus:ring-indigo-300"
              />
            </div>

            <button
              type="submit"
              disabled={status === "sending"}
              className="w-full bg-indigo-600 hover:bg-indigo-700 disabled:bg-slate-300 text-white font-semibold py-3 rounded-xl transition-colors"
            >
              {status === "sending" ? "Sending…" : "Send sign-in link"}
            </button>

            {error && (
              <p className="text-sm text-red-600 text-center">{error}</p>
            )}

            <p className="text-xs text-center text-slate-400">
              No password. We email you a one-time link, valid for 15 minutes.
            </p>
          </>
        ) : (
          <div className="text-center space-y-4 py-4">
            <div className="text-5xl">📬</div>
            <h2 className="font-bold text-slate-900">Check your email</h2>
            <p className="text-sm text-slate-500">
              We sent a sign-in link to <strong className="text-slate-700">{email}</strong>.
              Click it to continue.
            </p>
            <button
              onClick={() => {
                setStatus("idle");
                setEmail("");
              }}
              className="text-sm text-indigo-600 hover:text-indigo-700"
            >
              Use a different email
            </button>
          </div>
        )}
      </form>

      <p className="mt-8 text-xs text-slate-400 text-center max-w-md">
        Open-source library underneath:{" "}
        <a
          href="https://github.com/rt23-dev/causal-lift"
          target="_blank"
          rel="noreferrer"
          className="underline hover:text-indigo-600"
        >
          github.com/rt23-dev/causal-lift
        </a>
        . MIT licensed.
      </p>
    </div>
  );
}
