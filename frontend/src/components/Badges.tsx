import { ComplaintStatus, Severity, VerificationStatus } from "../types";

export function StatusBadge({ status, label }: { status: ComplaintStatus; label?: string }) {
  const cls =
    status === "Finished"
      ? "bg-emerald-100 text-emerald-800 border-emerald-200"
      : status === "Under Review"
      ? "bg-amber-100 text-amber-900 border-amber-200"
      : "bg-slate-200 text-slate-800 border-slate-300";
  return (
    <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold border ${cls}`}>
      {label || status}
    </span>
  );
}

export function SeverityBadge({ severity, emergency }: { severity: Severity; emergency?: boolean }) {
  const cls =
    emergency || severity === "Critical"
      ? "bg-red-100 text-red-800 border-red-200"
      : severity === "High"
      ? "bg-amber-100 text-amber-900 border-amber-200"
      : severity === "Medium"
      ? "bg-slate-200 text-slate-800 border-slate-300"
      : "bg-slate-100 text-slate-600 border-slate-200";
  return (
    <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold border ${cls}`}>
      {emergency ? "EMERGENCY OVERRIDE" : severity}
    </span>
  );
}

export function VerificationBadge({ status }: { status: VerificationStatus }) {
  const cls =
    status === "Verified"
      ? "bg-emerald-50 text-emerald-700 border-emerald-200"
      : status === "Suspicious"
      ? "bg-red-50 text-red-700 border-red-200"
      : "bg-amber-50 text-amber-800 border-amber-200";
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-semibold border ${cls}`}>
      Evidence: {status}
    </span>
  );
}
