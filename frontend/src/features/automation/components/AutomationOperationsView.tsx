"use client";

import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import {
  BarChart3,
  ClipboardList,
  Eye,
  FileClock,
  LockKeyhole,
  RefreshCw,
  ShieldAlert,
} from "lucide-react";
import {
  ErrorState,
  EmptyState,
  LoadingState,
  NoActiveWorkspaceState,
} from "@/components/common/states";
import { ToastOverlay } from "@/components/common/ToastOverlay";
import { PageContainer, PageHeader } from "@/components/layout/page";
import {
  Badge,
  Button,
  Card,
  Input,
  Select,
  Textarea,
} from "@/components/ui/primitives";
import { getApiErrorMessage, type ApiError } from "@/services/api-client";
import { useActiveWorkspaceId } from "@/lib/workspace";
import {
  useAutomationAuditEvents,
  useAutomationBudgetSummary,
  useAutomationPilot,
  useAutomationReservation,
  useAutomationRun,
  useAutomationReservations,
  useAutomationRuns,
  useRefreshAutomationOperations,
  useReleaseAutomationReservation,
  useReviewAutomationReservation,
  useResolveTelegramAttempt,
  useUnresolvedTelegramAttempts,
} from "../hooks/useAutomationOperations";
import type {
  AutomationAuditEvent,
  AutomationBudgetSummary,
  AutomationReservation,
  AutomationRun,
  ReservationStatus,
} from "../types/operations";
import { PilotStatusCard } from "./PilotStatusCard";
import { PilotLifecyclePanel } from "./PilotLifecyclePanel";

type Tab = "summary" | "runs" | "reservations" | "audit";

const numberFormatter = new Intl.NumberFormat("ar");
const dateFormatter = new Intl.DateTimeFormat("ar", {
  dateStyle: "medium",
  timeStyle: "short",
});

function formatNumber(value: number | null | undefined): string {
  return value === null || value === undefined
    ? "غير متاح"
    : numberFormatter.format(value);
}

function formatDate(value: string | null | undefined): string {
  if (!value) return "غير متاح";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "غير متاح" : dateFormatter.format(date);
}

function statusLabel(status: string): string {
  const labels: Record<string, string> = {
    reserved: "محجوز",
    submitted: "أُرسل للمزوّد",
    settled: "تمت التسوية",
    uncertain: "غير مؤكد",
    released: "تم التحرير",
    completed: "مكتمل",
    completed_with_errors: "مكتمل مع أخطاء",
    needs_operator_review: "يحتاج مراجعة",
    failed: "فشل",
    running: "قيد التنفيذ",
    claimed: "مُطالب به",
    missed: "فائت",
    cancelled: "ملغى",
  };
  return labels[status] ?? status;
}

function statusTone(
  status: string,
): "neutral" | "success" | "warning" | "error" | "info" {
  if (["settled", "completed"].includes(status)) return "success";
  if (
    ["uncertain", "needs_operator_review", "reserved", "submitted"].includes(
      status,
    )
  )
    return "warning";
  if (["failed", "cancelled"].includes(status)) return "error";
  if (["running", "claimed"].includes(status)) return "info";
  return "neutral";
}

function StatusBadge({ status }: { status: string }) {
  return <Badge tone={statusTone(status)}>{statusLabel(status)}</Badge>;
}

function SectionTitle({
  icon,
  title,
  description,
}: {
  icon: ReactNode;
  title: string;
  description?: string;
}) {
  return (
    <div className="flex items-start gap-3">
      <span className="mt-0.5 text-primary" aria-hidden>
        {icon}
      </span>
      <div>
        <h2 className="font-semibold">{title}</h2>
        {description ? (
          <p className="mt-1 text-sm text-muted-foreground">{description}</p>
        ) : null}
      </div>
    </div>
  );
}

function UsageCard({
  title,
  usage,
}: {
  title: string;
  usage: { requests: number; tokens: number };
}) {
  return (
    <Card>
      <p className="text-sm text-muted-foreground">{title}</p>
      <p className="mt-2 text-xl font-semibold">
        {formatNumber(usage.requests)}
      </p>
      <p className="text-xs text-muted-foreground">طلب</p>
      <p className="mt-3 text-lg font-medium">{formatNumber(usage.tokens)}</p>
      <p className="text-xs text-muted-foreground">رمز</p>
    </Card>
  );
}

function BudgetSummary({ data }: { data: AutomationBudgetSummary }) {
  const pilot = useAutomationPilot();
  return (
    <div className="space-y-5">
      <PilotStatusCard
        pilot={pilot.data}
        loading={pilot.isPending}
        error={pilot.isError}
      />
      <PilotLifecyclePanel
        pilot={pilot.data}
        loading={pilot.isPending}
        error={pilot.error ?? null}
      />
      <TelegramAttemptsCard />
      <Card className="border-amber-500/40 bg-amber-500/5" role="status">
        <div className="flex items-start gap-3">
          <LockKeyhole
            className="mt-0.5 size-5 shrink-0 text-amber-600"
            aria-hidden
          />
          <div>
            <h2 className="font-semibold">التشغيل التلقائي غير متاح</h2>
            <p className="mt-1 text-sm text-muted-foreground">
              هذه الصفحة تعرض الحسابات التشغيلية فقط. لا توجد هنا أدوات لتفعيل
              الأتمتة أو تعديل الميزانية.
            </p>
          </div>
        </div>
      </Card>
      <div className="flex flex-wrap gap-x-5 gap-y-2 text-sm text-muted-foreground">
        <span>
          اليوم المحاسبي:{" "}
          <b className="text-foreground">{data.workspace_usage_date}</b>
        </span>
        <span>
          المتاح لمساحة العمل: {formatNumber(data.remaining_workspace_requests)}{" "}
          طلب / {formatNumber(data.remaining_workspace_tokens)} رمز
        </span>
        <span>
          المتاح العام: {formatNumber(data.remaining_global_requests)} طلب /{" "}
          {formatNumber(data.remaining_global_tokens)} رمز
        </span>
      </div>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        <UsageCard title="محجوز" usage={data.reserved} />
        <UsageCard title="أُرسل" usage={data.submitted} />
        <UsageCard title="تمت تسويته" usage={data.settled} />
        <UsageCard title="غير مؤكد ومحتفظ به" usage={data.uncertain} />
        <UsageCard title="تم تحريره" usage={data.released} />
      </div>
      <Card>
        <SectionTitle
          icon={<BarChart3 className="size-5" />}
          title="الاستهلاك المحتسب"
          description="القيم مصدرها حساب الخادم ولا يعاد احتسابها في الواجهة."
        />
        <div className="mt-4 grid gap-3 sm:grid-cols-2">
          <Metric label="الطلبات المحتسبة" value={data.accounted.requests} />
          <Metric label="الرموز المحتسبة" value={data.accounted.tokens} />
        </div>
      </Card>
    </div>
  );
}

function TelegramAttemptsCard() {
  const workspaceId = useActiveWorkspaceId();
  const attempts = useUnresolvedTelegramAttempts();
  const resolve = useResolveTelegramAttempt();
  if (attempts.isError)
    return (
      <Card className="border-amber-500/40">
        <p role="alert" className="text-sm">
          تعذر تحميل محاولات Telegram غير المؤكدة.
        </p>
      </Card>
    );
  if (!attempts.data?.length) return null;
  return (
    <Card className="border-amber-500/40 bg-amber-500/5">
      <SectionTitle
        icon={<ShieldAlert className="size-5" />}
        title="محاولات Telegram غير المؤكدة"
        description="لا تعيد هذه الأداة الإرسال ولا ترفع الحظر؛ تسجل فقط نتيجة تحقق المشغل."
      />
      <div className="mt-4 space-y-3">
        {attempts.data.map((attempt) => (
          <div
            key={attempt.id}
            className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-border p-3"
          >
            <div className="text-sm">
              <p>
                المحاولة {attempt.attempt_number} ·{" "}
                {formatDate(attempt.occurred_at)}
              </p>
              <p className="mt-1 font-mono text-xs text-muted-foreground">
                {attempt.id}
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button
                variant="outline"
                disabled={resolve.isPending || !workspaceId}
                onClick={() => {
                  const reason = window
                    .prompt("دليل التسليم المؤكد:", "تم التحقق من وصول الرسالة")
                    ?.trim();
                  if (reason && workspaceId)
                    void resolve.mutateAsync({
                      workspaceId,
                      attemptId: attempt.id,
                      payload: { outcome: "confirmed_delivered", reason },
                    });
                }}
              >
                تأكيد التسليم
              </Button>
              <Button
                variant="outline"
                disabled={resolve.isPending || !workspaceId}
                onClick={() => {
                  const reason = window
                    .prompt(
                      "دليل عدم التسليم المؤكد:",
                      "تم التحقق من عدم وصول الرسالة",
                    )
                    ?.trim();
                  if (reason && workspaceId)
                    void resolve.mutateAsync({
                      workspaceId,
                      attemptId: attempt.id,
                      payload: { outcome: "confirmed_not_delivered", reason },
                    });
                }}
              >
                تأكيد عدم التسليم
              </Button>
            </div>
          </div>
        ))}
      </div>
    </Card>
  );
}

function Metric({ label, value }: { label: string; value: number | null }) {
  return (
    <div className="rounded-md border border-border p-3">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="mt-1 text-lg font-semibold">{formatNumber(value)}</p>
    </div>
  );
}

function Pagination({
  page,
  pageSize,
  total,
  onChange,
}: {
  page: number;
  pageSize: number;
  total: number;
  onChange: (page: number) => void;
}) {
  const lastPage = Math.max(1, Math.ceil(total / pageSize));
  return (
    <div className="mt-4 flex items-center justify-between gap-3 text-sm text-muted-foreground">
      <span>
        صفحة {page} من {lastPage} · {formatNumber(total)} نتيجة
      </span>
      <div className="flex gap-2">
        <Button
          variant="outline"
          disabled={page <= 1}
          onClick={() => onChange(page - 1)}
        >
          السابق
        </Button>
        <Button
          variant="outline"
          disabled={page >= lastPage}
          onClick={() => onChange(page + 1)}
        >
          التالي
        </Button>
      </div>
    </div>
  );
}

function RunList({
  data,
  onDetails,
  onPageChange,
}: {
  data: {
    items: AutomationRun[];
    page: number;
    page_size: number;
    total: number;
  };
  onDetails: (id: string) => void;
  onPageChange: (page: number) => void;
}) {
  if (data.items.length === 0)
    return (
      <EmptyState
        title="لا توجد تشغيلات"
        description="لم تُسجّل تشغيلات أتمتة ضمن المرشحات الحالية."
      />
    );
  return (
    <>
      <div
        aria-label="عرض سطح المكتب للتشغيلات"
        className="hidden overflow-x-auto sm:block"
      >
        <table className="w-full min-w-[760px] text-sm">
          <thead>
            <tr className="border-b border-border text-start text-muted-foreground">
              <th className="p-3 text-start">التاريخ</th>
              <th className="p-3 text-start">الحالة</th>
              <th className="p-3 text-start">الاختيار</th>
              <th className="p-3 text-start">المحتوى</th>
              <th className="p-3 text-start">الطابور</th>
              <th className="p-3 text-start">إجراء</th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((run) => (
              <tr key={run.id} className="border-b border-border last:border-0">
                <td className="p-3">
                  <div>{run.local_date}</div>
                  <div className="text-xs text-muted-foreground">
                    {formatDate(run.scheduled_for)}
                  </div>
                </td>
                <td className="p-3">
                  <StatusBadge status={run.status} />
                  {run.error_category ? (
                    <div className="mt-1 text-xs text-muted-foreground">
                      {run.error_category}
                    </div>
                  ) : null}
                </td>
                <td className="p-3">{formatNumber(run.selected_count)}</td>
                <td className="p-3">
                  {formatNumber(run.generated_count)} /{" "}
                  {formatNumber(run.failed_count)} فشل
                </td>
                <td className="p-3">{formatNumber(run.queued_count)}</td>
                <td className="p-3">
                  <Button
                    variant="outline"
                    className="px-3"
                    onClick={() => onDetails(run.id)}
                  >
                    <Eye className="size-4" aria-hidden />
                    تفاصيل
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div aria-label="عرض الجوال للتشغيلات" className="space-y-3 sm:hidden">
        {data.items.map((run) => (
          <Card key={run.id} className="space-y-3">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="text-xs text-muted-foreground">التاريخ</p>
                <p className="mt-1">{run.local_date}</p>
                <p className="text-xs text-muted-foreground">
                  {formatDate(run.scheduled_for)}
                </p>
              </div>
              <StatusBadge status={run.status} />
            </div>
            <div className="grid grid-cols-2 gap-3 text-sm">
              <Metric label="الاختيار" value={run.selected_count} />
              <Metric label="المحتوى" value={run.generated_count} />
              <Metric label="الفشل" value={run.failed_count} />
              <Metric label="الطابور" value={run.queued_count} />
            </div>
            {run.error_category ? (
              <p className="break-words text-xs text-muted-foreground">
                {run.error_category}
              </p>
            ) : null}
            <Button
              variant="outline"
              className="w-full"
              onClick={() => onDetails(run.id)}
            >
              <Eye className="size-4" aria-hidden />
              تفاصيل التشغيل
            </Button>
          </Card>
        ))}
      </div>
      <Pagination
        page={data.page}
        pageSize={data.page_size}
        total={data.total}
        onChange={onPageChange}
      />
    </>
  );
}

function ReservationList({
  data,
  onDetails,
  onRelease,
  onReview,
  onPageChange,
}: {
  data: {
    items: AutomationReservation[];
    page: number;
    page_size: number;
    total: number;
  };
  onDetails: (id: string) => void;
  onRelease: (item: AutomationReservation, trigger: HTMLElement) => void;
  onReview: (item: AutomationReservation, trigger: HTMLElement) => void;
  onPageChange: (page: number) => void;
}) {
  if (data.items.length === 0)
    return (
      <EmptyState
        title="لا توجد حجوزات"
        description="لم تُسجّل حجوزات ذكاء اصطناعي ضمن المرشحات الحالية."
      />
    );
  return (
    <>
      <div
        aria-label="عرض سطح المكتب للحجوزات"
        className="hidden overflow-x-auto sm:block"
      >
        <table className="w-full min-w-[980px] text-sm">
          <thead>
            <tr className="border-b border-border text-muted-foreground">
              <th className="p-3 text-start">المزوّد / النموذج</th>
              <th className="p-3 text-start">الحالة</th>
              <th className="p-3 text-start">الرموز المحجوزة</th>
              <th className="p-3 text-start">الاستخدام الموثوق</th>
              <th className="p-3 text-start">التاريخ</th>
              <th className="p-3 text-start">إجراءات</th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((item) => (
              <tr
                key={item.id}
                className="border-b border-border last:border-0"
              >
                <td className="p-3">
                  <div className="font-medium">{item.provider}</div>
                  <div className="text-xs text-muted-foreground">
                    {item.actual_model ?? item.requested_model}
                  </div>
                </td>
                <td className="p-3">
                  <StatusBadge status={item.status} />
                  {item.reviewed_at ? (
                    <div className="mt-1 text-xs text-emerald-700 dark:text-emerald-300">
                      تمت المراجعة
                    </div>
                  ) : null}
                </td>
                <td className="p-3">{formatNumber(item.reserved_tokens)}</td>
                <td className="p-3">
                  {item.usage_complete
                    ? formatNumber(item.actual_total_tokens)
                    : "غير متاح"}
                </td>
                <td className="p-3">{formatDate(item.created_at)}</td>
                <td className="p-3">
                  <div className="flex flex-wrap gap-2">
                    <Button
                      variant="outline"
                      className="px-3"
                      onClick={() => onDetails(item.id)}
                    >
                      تفاصيل
                    </Button>
                    {item.status === "reserved" ? (
                      <Button
                        variant="danger"
                        className="px-3"
                        onClick={(event) =>
                          onRelease(item, event.currentTarget)
                        }
                      >
                        تحرير آمن
                      </Button>
                    ) : null}
                    {item.status === "uncertain" && !item.reviewed_at ? (
                      <Button
                        variant="outline"
                        className="px-3"
                        onClick={(event) => onReview(item, event.currentTarget)}
                      >
                        مراجعة
                      </Button>
                    ) : null}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div aria-label="عرض الجوال للحجوزات" className="space-y-3 sm:hidden">
        {data.items.map((item) => (
          <Card key={item.id} className="space-y-3">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="font-medium">{item.provider}</p>
                <p className="break-words text-xs text-muted-foreground">
                  {item.actual_model ?? item.requested_model}
                </p>
              </div>
              <StatusBadge status={item.status} />
            </div>
            {item.reviewed_at ? (
              <p className="text-xs text-emerald-700 dark:text-emerald-300">
                تمت المراجعة
              </p>
            ) : null}
            <div className="grid grid-cols-2 gap-3 text-sm">
              <Metric label="الرموز المحجوزة" value={item.reserved_tokens} />
              <Metric
                label="الاستخدام الموثوق"
                value={item.usage_complete ? item.actual_total_tokens : null}
              />
            </div>
            <p className="text-xs text-muted-foreground">
              {formatDate(item.created_at)}
            </p>
            <div className="flex flex-wrap gap-2">
              <Button
                variant="outline"
                className="flex-1"
                onClick={() => onDetails(item.id)}
              >
                تفاصيل الحجز
              </Button>
              {item.status === "reserved" ? (
                <Button
                  variant="danger"
                  className="flex-1"
                  onClick={(event) => onRelease(item, event.currentTarget)}
                >
                  تحرير آمن
                </Button>
              ) : null}
              {item.status === "uncertain" && !item.reviewed_at ? (
                <Button
                  variant="outline"
                  className="flex-1"
                  onClick={(event) => onReview(item, event.currentTarget)}
                >
                  مراجعة
                </Button>
              ) : null}
            </div>
          </Card>
        ))}
      </div>
      <Pagination
        page={data.page}
        pageSize={data.page_size}
        total={data.total}
        onChange={onPageChange}
      />
    </>
  );
}

function AuditList({
  data,
  onPageChange,
}: {
  data: {
    items: AutomationAuditEvent[];
    page: number;
    page_size: number;
    total: number;
  };
  onPageChange: (page: number) => void;
}) {
  if (data.items.length === 0)
    return (
      <EmptyState
        title="لا يوجد سجل عمليات"
        description="يسجل هذا العرض العمليات الناجحة فقط."
      />
    );
  return (
    <>
      <div className="hidden overflow-x-auto sm:block">
        <table className="w-full min-w-[800px] text-sm">
          <thead>
            <tr className="border-b border-border text-muted-foreground">
              <th className="p-3 text-start">العملية</th>
              <th className="p-3 text-start">الحالة</th>
              <th className="p-3 text-start">الهدف</th>
              <th className="p-3 text-start">السبب</th>
              <th className="p-3 text-start">التاريخ</th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((event) => (
              <tr
                key={event.id}
                className="border-b border-border last:border-0"
              >
                <td className="p-3">
                  {event.action === "reservation_release"
                    ? "تحرير حجز"
                    : "مراجعة حجز"}
                </td>
                <td className="p-3">
                  <StatusBadge status={event.outcome} />
                </td>
                <td className="p-3 font-mono text-xs">
                  {event.target_reservation_id}
                </td>
                <td className="max-w-xs p-3">{event.reason}</td>
                <td className="p-3">{formatDate(event.occurred_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="space-y-3 sm:hidden">
        {data.items.map((event) => (
          <Card key={event.id} className="space-y-2">
            <div className="flex items-start justify-between gap-3">
              <p className="font-medium">
                {event.action === "reservation_release"
                  ? "تحرير حجز"
                  : "مراجعة حجز"}
              </p>
              <StatusBadge status={event.outcome} />
            </div>
            <p className="break-all font-mono text-xs">
              {event.target_reservation_id}
            </p>
            <p className="break-words text-sm">{event.reason}</p>
            <p className="text-xs text-muted-foreground">
              {formatDate(event.occurred_at)}
            </p>
          </Card>
        ))}
      </div>
      <Pagination
        page={data.page}
        pageSize={data.page_size}
        total={data.total}
        onChange={onPageChange}
      />
    </>
  );
}

function DetailDialog({
  title,
  children,
  onClose,
  returnFocus,
}: {
  title: string;
  children: ReactNode;
  onClose: () => void;
  returnFocus?: HTMLElement | null;
}) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    if (!dialogRef.current?.contains(document.activeElement))
      dialogRef.current?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        closeRef.current();
        return;
      }
      if (event.key !== "Tab" || !dialogRef.current) return;
      const focusable = Array.from(
        dialogRef.current.querySelectorAll<HTMLElement>(
          "button, textarea, input, select, [href], [tabindex]:not([tabindex='-1'])",
        ),
      ).filter((element) => !element.hasAttribute("disabled"));
      if (focusable.length === 0) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      const target =
        returnFocus && document.contains(returnFocus)
          ? returnFocus
          : previous && document.contains(previous)
            ? previous
            : document.querySelector<HTMLElement>(
                '[role="tab"][aria-selected="true"]',
              );
      target?.focus();
    };
  }, [returnFocus]);
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
      role="presentation"
    >
      <div
        ref={dialogRef}
        className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-xl border border-border bg-surface p-5 shadow-xl"
        role="dialog"
        aria-modal="true"
        aria-labelledby="automation-operation-dialog-title"
        tabIndex={-1}
      >
        <div className="flex items-center justify-between gap-3">
          <h2
            id="automation-operation-dialog-title"
            className="text-lg font-semibold"
          >
            {title}
          </h2>
          <Button variant="ghost" onClick={onClose} aria-label="إغلاق">
            إغلاق
          </Button>
        </div>
        {children}
      </div>
    </div>
  );
}

function ReservationDetails({
  item,
  onClose,
}: {
  item: AutomationReservation;
  onClose: () => void;
}) {
  return (
    <DetailDialog title="تفاصيل حجز الذكاء الاصطناعي" onClose={onClose}>
      <div className="mt-5 grid gap-3 sm:grid-cols-2">
        <Detail label="المعرّف" value={item.id} mono />
        <Detail label="الحالة" value={statusLabel(item.status)} />
        <Detail label="المزوّد" value={item.provider} />
        <Detail label="النموذج المطلوب" value={item.requested_model} />
        <Detail
          label="النموذج الفعلي"
          value={item.actual_model ?? "غير متاح"}
        />
        <Detail
          label="الرموز المحجوزة"
          value={formatNumber(item.reserved_tokens)}
        />
        <Detail
          label="إجمالي الاستخدام الموثوق"
          value={
            item.usage_complete
              ? formatNumber(item.actual_total_tokens)
              : "غير متاح"
          }
        />
        <Detail label="أُرسل في" value={formatDate(item.submitted_at)} />
        <Detail label="أُغلقت التسوية في" value={formatDate(item.settled_at)} />
        <Detail label="أُنشئ في" value={formatDate(item.created_at)} />
      </div>
      {item.status === "uncertain" ? (
        <Card className="mt-5 border-amber-500/40 bg-amber-500/5">
          <p className="text-sm">
            قد يكون طلب المزوّد قد تم قبوله. يبقى الحجز محتسباً حتى تتوفر نتيجة
            موثوقة. المراجعة لا تحرر الميزانية ولا تعيد الطلب.
          </p>
          {item.reviewed_at ? (
            <p className="mt-2 text-xs text-muted-foreground">
              تمت المراجعة في {formatDate(item.reviewed_at)}
              {item.review_note ? `: ${item.review_note}` : ""}
            </p>
          ) : null}
        </Card>
      ) : null}
    </DetailDialog>
  );
}

function RunDetails({
  run,
  onClose,
}: {
  run: AutomationRun;
  onClose: () => void;
}) {
  return (
    <DetailDialog title="تفاصيل تشغيل الأتمتة" onClose={onClose}>
      <div className="mt-5 grid gap-3 sm:grid-cols-2">
        <Detail label="المعرّف" value={run.id} mono />
        <Detail label="الحالة" value={statusLabel(run.status)} />
        <Detail label="اليوم المحلي" value={run.local_date} />
        <Detail label="مقرر في" value={formatDate(run.scheduled_for)} />
        <Detail label="بدأ في" value={formatDate(run.started_at)} />
        <Detail label="اكتمل في" value={formatDate(run.completed_at)} />
        <Detail
          label="المنتجات المختارة"
          value={formatNumber(run.selected_count)}
        />
        <Detail
          label="العناصر في الطابور"
          value={formatNumber(run.queued_count)}
        />
      </div>
      <div className="mt-5">
        <h3 className="font-medium">عناصر التشغيل</h3>
        {run.items.length === 0 ? (
          <p className="mt-2 text-sm text-muted-foreground">
            لا توجد عناصر في هذه الصفحة.
          </p>
        ) : (
          <ul className="mt-3 space-y-2">
            {run.items.map((item) => (
              <li
                key={item.id}
                className="rounded-md border border-border p-3 text-sm"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span>الترتيب {item.selection_rank}</span>
                  <StatusBadge status={item.status} />
                </div>
                {item.failure_category ? (
                  <p className="mt-1 text-xs text-muted-foreground">
                    {item.failure_category}
                  </p>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </div>
    </DetailDialog>
  );
}

function Detail({
  label,
  value,
  mono = false,
}: {
  label: string;
  value: string;
  mono?: boolean;
}) {
  return (
    <div className="rounded-md border border-border p-3">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className={mono ? "mt-1 break-all font-mono text-xs" : "mt-1"}>
        {value}
      </p>
    </div>
  );
}

function ActionDialog({
  mode,
  reservation,
  busy,
  error,
  onClose,
  onSubmit,
  returnFocus,
}: {
  mode: "release" | "review";
  reservation: AutomationReservation;
  busy: boolean;
  error: string | null;
  onClose: () => void;
  onSubmit: (value: string) => void;
  returnFocus?: HTMLElement | null;
}) {
  const [value, setValue] = useState("");
  const isRelease = mode === "release";
  return (
    <DetailDialog
      title={isRelease ? "تحرير حجز قبل الإرسال" : "مراجعة نتيجة غير مؤكدة"}
      onClose={busy ? () => undefined : onClose}
      returnFocus={returnFocus}
    >
      <form
        className="mt-5 space-y-4"
        onSubmit={(event) => {
          event.preventDefault();
          onSubmit(value.trim());
        }}
      >
        <p className="text-sm text-muted-foreground">
          الحجز: <span className="font-mono text-xs">{reservation.id}</span>
        </p>
        {isRelease ? (
          <p className="rounded-md border border-amber-500/40 bg-amber-500/5 p-3 text-sm">
            لا يمكن التحرير إلا إذا أثبت الخادم أن الطلب لم يصل إلى المزوّد. لا
            تستخدم هذا الإجراء لإجبار حالة غير مؤكدة.
          </p>
        ) : (
          <p className="rounded-md border border-amber-500/40 bg-amber-500/5 p-3 text-sm">
            قد يكون الإرسال قد حدث. ستبقى الميزانية محتسبة؛ المراجعة لا تسوي
            الاستخدام ولا تحرر الحجز ولا تعيد طلب الذكاء الاصطناعي.
          </p>
        )}
        <label className="grid gap-1.5 text-sm">
          {isRelease ? "سبب التحرير (مطلوب)" : "ملاحظة المراجعة (اختيارية)"}
          <Textarea
            autoFocus
            maxLength={1000}
            value={value}
            onChange={(event) => setValue(event.target.value)}
            placeholder={
              isRelease
                ? "اكتب سبباً واضحاً للتحرير"
                : "اكتب ملاحظة تشغيلية قصيرة"
            }
            required={isRelease}
          />
          <span className="text-xs text-muted-foreground">
            {value.length}/1000
          </span>
        </label>
        {error ? (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button
            type="button"
            variant="outline"
            disabled={busy}
            onClick={onClose}
          >
            إلغاء
          </Button>
          <Button
            type="submit"
            variant={isRelease ? "danger" : "primary"}
            loading={busy}
          >
            {isRelease ? "تأكيد التحرير" : "تأكيد المراجعة"}
          </Button>
        </div>
      </form>
    </DetailDialog>
  );
}

export function AutomationOperationsView() {
  const workspaceId = useActiveWorkspaceId();
  const [tab, setTab] = useState<Tab>("summary");
  const [runPage, setRunPage] = useState(1);
  const [reservationPage, setReservationPage] = useState(1);
  const [auditPage, setAuditPage] = useState(1);
  const [reservationStatus, setReservationStatus] = useState<
    ReservationStatus | ""
  >("");
  const [provider, setProvider] = useState<"" | "openai" | "gemini">("");
  const [model, setModel] = useState("");
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [selectedReservationId, setSelectedReservationId] = useState<
    string | null
  >(null);
  const [action, setAction] = useState<{
    mode: "release" | "review";
    reservation: AutomationReservation;
    returnFocus: HTMLElement | null;
  } | null>(null);
  const [actionKey, setActionKey] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [toast, setToast] = useState<{
    message: string;
    tone: "success" | "error";
  } | null>(null);
  const budget = useAutomationBudgetSummary();
  const runs = useAutomationRuns(
    { page: runPage, page_size: 25 },
    tab === "runs",
  );
  const reservations = useAutomationReservations(
    {
      page: reservationPage,
      page_size: 25,
      status: reservationStatus || undefined,
      provider: provider || undefined,
      model: model.trim() || undefined,
    },
    tab === "reservations" || tab === "summary",
  );
  const audit = useAutomationAuditEvents(
    { page: auditPage, page_size: 25 },
    tab === "audit",
  );
  const runDetail = useAutomationRun(selectedRunId);
  const reservationDetail = useAutomationReservation(selectedReservationId);
  const release = useReleaseAutomationReservation();
  const review = useReviewAutomationReservation();
  const refresh = useRefreshAutomationOperations(workspaceId);

  useEffect(() => {
    setTab("summary");
    setRunPage(1);
    setReservationPage(1);
    setAuditPage(1);
    setSelectedRunId(null);
    setSelectedReservationId(null);
    setAction(null);
    setActionKey(null);
    setActionError(null);
  }, [workspaceId]);

  const actionReservation = action?.reservation;
  const openAction = (
    mode: "release" | "review",
    reservation: AutomationReservation,
    returnFocus: HTMLElement,
  ) => {
    setAction({ mode, reservation, returnFocus });
    setActionKey(
      typeof crypto !== "undefined" && "randomUUID" in crypto
        ? crypto.randomUUID()
        : `${reservation.id}-${Date.now()}`,
    );
    setActionError(null);
  };
  const handleAction = async (value: string) => {
    if (
      !workspaceId ||
      !action ||
      !actionKey ||
      (action.mode === "release" && !value)
    )
      return;
    try {
      if (action.mode === "release")
        await release.mutateAsync({
          workspaceId,
          reservationId: action.reservation.id,
          payload: { reason: value, idempotency_key: actionKey },
        });
      else
        await review.mutateAsync({
          workspaceId,
          reservationId: action.reservation.id,
          payload: value
            ? { note: value, idempotency_key: actionKey }
            : { idempotency_key: actionKey },
        });
      setAction(null);
      setActionKey(null);
      setActionError(null);
      setToast({
        message:
          action.mode === "release"
            ? "تم تحرير الحجز الآمن."
            : "تم تسجيل المراجعة. بقيت حالة الحساب كما هي.",
        tone: "success",
      });
      await refresh();
    } catch (error) {
      const apiError = error as ApiError;
      setActionError(
        apiError.status === 409
          ? "تغيّرت حالة الحجز. تم تحديث الحالة من الخادم."
          : apiError.status === 0
            ? "تعذر تأكيد النتيجة. لم نفترض نجاح العملية، وتم تحديث الحالة من الخادم."
            : getApiErrorMessage(error, "تعذر إكمال العملية."),
      );
      await refresh();
    }
  };

  const selectedReservation =
    reservationDetail.data ??
    reservations.data?.items.find(
      (item) => item.id === selectedReservationId,
    ) ??
    null;
  const hasBlockingError = budget.isError && !budget.data;
  const tabs = useMemo(
    () => [
      { id: "summary" as const, label: "الملخص" },
      { id: "runs" as const, label: "التشغيلات" },
      { id: "reservations" as const, label: "الحجوزات" },
      { id: "audit" as const, label: "سجل العمليات" },
    ],
    [],
  );

  if (!workspaceId)
    return (
      <PageContainer>
        <PageHeader
          title="عمليات الأتمتة"
          description="عرض تشغيلي آمن للحجوزات والتشغيلات."
        />
        <NoActiveWorkspaceState />
      </PageContainer>
    );
  if (budget.isPending)
    return (
      <PageContainer>
        <PageHeader
          title="عمليات الأتمتة"
          description="عرض تشغيلي آمن للحجوزات والتشغيلات."
        />
        <LoadingState rows={7} />
      </PageContainer>
    );
  if (hasBlockingError)
    return (
      <PageContainer>
        <ErrorState
          message={getApiErrorMessage(
            budget.error,
            "تعذر تحميل عمليات الأتمتة.",
          )}
          onRetry={() => void budget.refetch()}
        />
      </PageContainer>
    );

  return (
    <PageContainer wide>
      <PageHeader
        title="عمليات الأتمتة"
        description="مراجعة الاستخدام والتشغيلات والحجوزات ضمن مساحة العمل الحالية."
        actions={
          <Button variant="outline" onClick={() => void refresh()}>
            <RefreshCw className="size-4" aria-hidden />
            تحديث
          </Button>
        }
      />
      <div dir="rtl" className="space-y-5">
        <Card className="border-blue-500/30 bg-blue-500/5">
          <div className="flex items-start gap-3">
            <ShieldAlert
              className="mt-0.5 size-5 shrink-0 text-blue-600"
              aria-hidden
            />
            <p className="text-sm">
              هذه أدوات تشغيل ومراجعة فقط. الأتمتة غير متاحة للتشغيل التلقائي،
              ولا توجد هنا إعادة محاولة لطلبات الذكاء الاصطناعي أو أدوات نشر.
            </p>
          </div>
        </Card>
        <div
          className="flex flex-wrap gap-2"
          role="tablist"
          aria-label="أقسام عمليات الأتمتة"
        >
          {tabs.map((item) => (
            <Button
              key={item.id}
              role="tab"
              aria-selected={tab === item.id}
              variant={tab === item.id ? "primary" : "outline"}
              onClick={() => setTab(item.id)}
            >
              {item.label}
            </Button>
          ))}
        </div>
        {tab === "summary" && budget.data ? (
          <BudgetSummary data={budget.data} />
        ) : null}
        {tab === "runs" ? (
          <Card>
            <SectionTitle
              icon={<FileClock className="size-5" />}
              title="تشغيلات الأتمتة"
              description="قراءة مقسمة من الخادم مع عرض محدود لعناصر التشغيل."
            />
            <div className="mt-5">
              {runs.isPending ? (
                <LoadingState rows={5} />
              ) : runs.isError ? (
                <ErrorState
                  message={getApiErrorMessage(
                    runs.error,
                    "تعذر تحميل التشغيلات.",
                  )}
                  onRetry={() => void runs.refetch()}
                />
              ) : runs.data ? (
                <RunList
                  data={runs.data}
                  onDetails={setSelectedRunId}
                  onPageChange={setRunPage}
                />
              ) : null}
            </div>
          </Card>
        ) : null}
        {tab === "reservations" ? (
          <Card>
            <SectionTitle
              icon={<ClipboardList className="size-5" />}
              title="حجوزات الذكاء الاصطناعي"
              description="الحسابات الموثوقة تبقى منفصلة عن الحجوزات غير المؤكدة."
            />
            <div className="mt-4 grid gap-3 sm:grid-cols-3">
              <label className="grid gap-1 text-sm">
                الحالة
                <Select
                  value={reservationStatus}
                  onChange={(event) => {
                    setReservationPage(1);
                    setReservationStatus(
                      event.target.value as ReservationStatus | "",
                    );
                  }}
                >
                  <option value="">الكل</option>
                  {[
                    "reserved",
                    "submitted",
                    "settled",
                    "uncertain",
                    "released",
                  ].map((status) => (
                    <option key={status} value={status}>
                      {statusLabel(status)}
                    </option>
                  ))}
                </Select>
              </label>
              <label className="grid gap-1 text-sm">
                المزوّد
                <Select
                  value={provider}
                  onChange={(event) => {
                    setReservationPage(1);
                    setProvider(event.target.value as "" | "openai" | "gemini");
                  }}
                >
                  <option value="">الكل</option>
                  <option value="openai">OpenAI</option>
                  <option value="gemini">Gemini</option>
                </Select>
              </label>
              <label className="grid gap-1 text-sm">
                النموذج
                <Input
                  value={model}
                  onChange={(event) => {
                    setReservationPage(1);
                    setModel(event.target.value);
                  }}
                  maxLength={128}
                  placeholder="تصفية النموذج"
                />
              </label>
            </div>
            <div className="mt-5">
              {reservations.isPending ? (
                <LoadingState rows={5} />
              ) : reservations.isError ? (
                <ErrorState
                  message={getApiErrorMessage(
                    reservations.error,
                    "تعذر تحميل الحجوزات.",
                  )}
                  onRetry={() => void reservations.refetch()}
                />
              ) : reservations.data ? (
                <ReservationList
                  data={reservations.data}
                  onDetails={setSelectedReservationId}
                  onRelease={(item, trigger) =>
                    openAction("release", item, trigger)
                  }
                  onReview={(item, trigger) =>
                    openAction("review", item, trigger)
                  }
                  onPageChange={setReservationPage}
                />
              ) : null}
            </div>
          </Card>
        ) : null}
        {tab === "audit" ? (
          <Card>
            <SectionTitle
              icon={<FileClock className="size-5" />}
              title="سجل عمليات المشغل"
              description="السجل يعرض العمليات الناجحة فقط، وليس سجل محاولات أمني شامل."
            />
            <div className="mt-5">
              {audit.isPending ? (
                <LoadingState rows={5} />
              ) : audit.isError ? (
                <ErrorState
                  message={getApiErrorMessage(
                    audit.error,
                    "تعذر تحميل سجل العمليات.",
                  )}
                  onRetry={() => void audit.refetch()}
                />
              ) : audit.data ? (
                <AuditList data={audit.data} onPageChange={setAuditPage} />
              ) : null}
            </div>
          </Card>
        ) : null}
      </div>
      {runDetail.data && selectedRunId ? (
        <RunDetails
          run={runDetail.data}
          onClose={() => setSelectedRunId(null)}
        />
      ) : null}
      {selectedReservation ? (
        <ReservationDetails
          item={selectedReservation}
          onClose={() => setSelectedReservationId(null)}
        />
      ) : null}
      {action && actionReservation ? (
        <ActionDialog
          mode={action.mode}
          reservation={actionReservation}
          busy={release.isPending || review.isPending}
          error={actionError}
          onClose={() => {
            setAction(null);
            setActionKey(null);
            setActionError(null);
          }}
          onSubmit={(value) => void handleAction(value)}
          returnFocus={action.returnFocus}
        />
      ) : null}
      <ToastOverlay
        message={toast?.message ?? null}
        tone={toast?.tone}
        onDismiss={() => setToast(null)}
      />
    </PageContainer>
  );
}
