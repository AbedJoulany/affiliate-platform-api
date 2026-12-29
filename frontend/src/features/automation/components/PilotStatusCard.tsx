import { Card } from "@/components/ui/primitives";
import type { AutomationPilot } from "../types/operations";

type PilotStatusCardProps = {
  pilot: AutomationPilot | undefined;
  loading: boolean;
  error: boolean;
};

export function PilotStatusCard({
  pilot,
  loading,
  error,
}: PilotStatusCardProps) {
  const status =
    pilot?.lifecycle_state ??
    (loading ? "loading" : error ? "unavailable" : "not configured");
  return (
    <Card
      aria-label="12-hour pilot status"
      className="border-amber-500/30 bg-amber-500/5"
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="font-semibold">12-hour pilot</h2>
          <p className="mt-1 text-sm text-muted-foreground">
            Contract visibility. Lifecycle changes require an explicit owner
            action in the control panel.
          </p>
          <p className="mt-2 text-xs text-amber-700 dark:text-amber-300">
            AI uses a monitored estimated budget, not a provider-side hard token
            guarantee. Eligibility is either verified free-tier evidence or an
            explicit bounded owner cost acceptance.
          </p>
        </div>
        <span
          className="rounded-md border border-border px-2 py-1 text-xs font-medium"
          role="status"
        >
          {status}
        </span>
      </div>
      {pilot ? (
        <>
          <div className="mt-4 grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <span className="text-muted-foreground">Dates</span>
              <br />
              {pilot.start_date} → {pilot.end_date}
            </div>
            <div>
              <span className="text-muted-foreground">Timezone</span>
              <br />
              {pilot.timezone}
            </div>
            <div>
              <span className="text-muted-foreground">Expiry</span>
              <br />
              {new Date(pilot.expires_at).toLocaleString()}
            </div>
            <div>
              <span className="text-muted-foreground">Closeout</span>
              <br />
              {pilot.closeout_reason ?? "none"}
            </div>
          </div>
          <div className="mt-4 overflow-x-auto">
            <table
              className="w-full min-w-[720px] text-left text-xs"
              aria-label="Pilot slots"
            >
              <thead>
                <tr className="border-b border-border">
                  <th className="p-2">Slot</th>
                  <th className="p-2">Scheduled</th>
                  <th className="p-2">State</th>
                  <th className="p-2">Discovery</th>
                  <th className="p-2">AI</th>
                  <th className="p-2">Publication</th>
                </tr>
              </thead>
              <tbody>
                {pilot.slots.map((slot) => (
                  <tr key={slot.id} className="border-b border-border/60">
                    <td className="p-2">{slot.slot_key}</td>
                    <td className="p-2">
                      {slot.local_date} {slot.local_time}
                    </td>
                    <td className="p-2">{slot.status}</td>
                    <td className="p-2">
                      {slot.discovery_request_reserved ? "reserved" : "unused"}
                    </td>
                    <td className="p-2">
                      {slot.ai_attempt_reserved
                        ? `${slot.ai_reserved_tokens} reserved`
                        : "unused"}
                    </td>
                    <td className="p-2">
                      {slot.publication_attempt_reserved
                        ? "reserved"
                        : "unused"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="mt-4 grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <span className="text-muted-foreground">Publications</span>
              <br />
              {pilot.accounting.publication_attempts} attempts,{" "}
              {pilot.accounting.confirmed_publications ?? "unavailable"}{" "}
              confirmed
            </div>
            <div>
              <span className="text-muted-foreground">
                Publication capacity
              </span>
              <br />
              {pilot.accounting.remaining_total_publications} total remaining
            </div>
            <div>
              <span className="text-muted-foreground">Discovery</span>
              <br />
              {pilot.accounting.discovery_attempts} used,{" "}
              {pilot.accounting.remaining_discovery_requests} remaining
            </div>
            <div>
              <span className="text-muted-foreground">AI attempts</span>
              <br />
              {pilot.accounting.ai_attempts} used,{" "}
              {pilot.accounting.remaining_ai_attempts} remaining
            </div>
            <div>
              <span className="text-muted-foreground">AI tokens reserved</span>
              <br />
              {pilot.accounting.reserved_ai_tokens}
            </div>
            <div>
              <span className="text-muted-foreground">AI tokens settled</span>
              <br />
              {pilot.accounting.settled_ai_tokens ?? "unavailable"}
            </div>
            <div>
              <span className="text-muted-foreground">AI tokens uncertain</span>
              <br />
              {pilot.accounting.uncertain_ai_tokens ?? "unavailable"}
            </div>
            <div>
              <span className="text-muted-foreground">AI capacity</span>
              <br />
              {pilot.accounting.remaining_total_ai_tokens} total remaining
            </div>
            <div>
              <span className="text-muted-foreground">AI eligibility</span>
              <br />
              {pilot.eligibility_mode}
            </div>
          </div>
        </>
      ) : (
        <p className="mt-4 text-sm text-muted-foreground">
          No pilot contract is configured for this workspace.
        </p>
      )}
    </Card>
  );
}
