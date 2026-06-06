import { useEffect, useRef, useState } from "react";
import { getJob, getLanguages, submitJob, type Job, type Language } from "./api";

const SAMPLES: Record<string, string> = {
  python: 'print(sum(range(10)))',
  node: 'console.log([...Array(5)].map((_, i) => i * i).join(" "))',
  go: 'package main\nimport "fmt"\nfunc main() { fmt.Println("hello, go") }',
  c: '#include <stdio.h>\nint main(){ printf("%d\\n", 6*7); return 0; }',
};

export function App() {
  const [languages, setLanguages] = useState<Language[]>([]);
  const [language, setLanguage] = useState("python");
  const [source, setSource] = useState(SAMPLES.python);
  const [job, setJob] = useState<Job | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const poll = useRef<number | null>(null);

  useEffect(() => {
    getLanguages().then(setLanguages).catch(() => {});
    return () => {
      if (poll.current) window.clearInterval(poll.current);
    };
  }, []);

  function pickLanguage(id: string) {
    setLanguage(id);
    if (SAMPLES[id]) setSource(SAMPLES[id]);
  }

  async function run() {
    setBusy(true);
    setError(null);
    setJob(null);
    try {
      const { id } = await submitJob(language, source);
      if (poll.current) window.clearInterval(poll.current);
      poll.current = window.setInterval(async () => {
        const j = await getJob(id);
        setJob(j);
        if (!["queued", "running"].includes(j.status)) {
          if (poll.current) window.clearInterval(poll.current);
          setBusy(false);
        }
      }, 500);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <div className="wrap">
      <header>
        <h1>run</h1>
        <span className="sub">code execution sandbox</span>
      </header>

      <div className="controls">
        <select value={language} onChange={(e) => pickLanguage(e.target.value)}>
          {languages.map((l) => (
            <option key={l.id} value={l.id}>
              {l.id} {l.version}
            </option>
          ))}
        </select>
        <button onClick={run} disabled={busy}>
          {busy ? "running..." : "run"}
        </button>
      </div>

      <textarea
        value={source}
        onChange={(e) => setSource(e.target.value)}
        spellCheck={false}
        rows={12}
      />

      {error && <div className="error">{error}</div>}

      {job && (
        <div className="result">
          <div className="status">
            status: <b className={job.status}>{job.status}</b>
            {job.exit_code != null && <> · exit {job.exit_code}</>}
            {job.runtime_ms != null && <> · {job.runtime_ms} ms</>}
          </div>
          {job.stdout && <pre className="stdout">{job.stdout}</pre>}
          {job.stderr && <pre className="stderr">{job.stderr}</pre>}
        </div>
      )}

      <footer>Serb David · Cloud Computing</footer>
    </div>
  );
}
