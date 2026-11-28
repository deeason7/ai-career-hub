import { readinessOnlyPreview } from "../lib/preview";
import Workspace from "./workspace";

export default function Home() {
  if (readinessOnlyPreview(process.env)) {
    return (
      <main className="shell content">
        <section className="panel status-panel">
          <h1>Career Hub preview</h1>
          <p>This preview can check the API. Sign-in and job tracking require an isolated test API.</p>
          <a href="/api/readiness">Check API readiness</a>
        </section>
      </main>
    );
  }
  return <Workspace />;
}
