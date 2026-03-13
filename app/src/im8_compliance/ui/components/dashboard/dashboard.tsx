import { useState } from "react";
import {
  useGetAssessmentSummarySuspense,
  useListControlsSuspense,
} from "@/lib/api";
import type {
  AssessmentControlOut,
  StatusSummary,
  GroupSummary,
} from "@/lib/api";
import selector from "@/lib/selector";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Badge } from "@/components/ui/badge";

/** Render text containing markdown links [text](url) as clickable spans. */
function RichText({ text }: { text: string }) {
  if (!text) return null;
  const parts = text.split(/(\[[^\]]+\]\([^)]+\))/g);
  return (
    <>
      {parts.map((part, i) => {
        const m = part.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
        if (m) {
          return (
            <a
              key={i}
              href={m[2]}
              target="_blank"
              rel="noopener noreferrer"
              className="text-blue-500 hover:underline"
            >
              {m[1]}
            </a>
          );
        }
        return <span key={i}>{part}</span>;
      })}
    </>
  );
}

/** Format ISO date to short date string. */
function fmtDate(iso: string): string {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleDateString("en-SG", {
      year: "numeric",
      month: "short",
      day: "numeric",
    });
  } catch {
    return iso;
  }
}

const STATUS_COLORS: Record<string, string> = {
  Compliant: "#2ecc71",
  "Partially Compliant": "#f39c12",
  "Shared Responsibility": "#3498db",
  "Customer Responsibility": "#9b59b6",
  "Not Applicable": "#95a5a6",
  "Insufficient Information": "#e74c3c",
};

const PROFILE_DEFS: { key: keyof AssessmentControlOut; label: string; short: string }[] = [
  { key: "profile_low_risk_level_0", label: "Low Risk Level 0", short: "Low L0" },
  { key: "profile_low_risk_level_1", label: "Low Risk Level 1", short: "Low L1" },
  { key: "profile_low_risk_level_2", label: "Low Risk Level 2", short: "Low L2" },
  { key: "profile_medium_risk_level_0", label: "Medium Risk Level 0", short: "Med L0" },
  { key: "profile_medium_risk_level_1", label: "Medium Risk Level 1", short: "Med L1" },
  { key: "profile_medium_risk_level_2", label: "Medium Risk Level 2", short: "Med L2" },
];

const PROFILE_COLORS: Record<string, string> = {
  "Low L0": "#6366f1",
  "Low L1": "#8b5cf6",
  "Low L2": "#a78bfa",
  "Med L0": "#0ea5e9",
  "Med L1": "#38bdf8",
  "Med L2": "#7dd3fc",
};

const CLOUD_COLORS: Record<string, { bg: string; text: string }> = {
  AWS: { bg: "#FF9900", text: "#000" },
  Azure: { bg: "#0078D4", text: "#fff" },
  GCP: { bg: "#AF87FF", text: "#000" },
};

// --- Tooltip wrapper ---
function Tip({
  children,
  text,
}: {
  children: React.ReactNode;
  text: string;
}) {
  return (
    <span className="relative group/tip cursor-default">
      {children}
      <span className="pointer-events-none absolute left-1/2 -translate-x-1/2 bottom-full mb-1.5 z-50 hidden group-hover/tip:block whitespace-nowrap rounded bg-popover text-popover-foreground border px-2.5 py-1 text-xs shadow-md">
        {text}
      </span>
    </span>
  );
}

// --- Cloud pill ---
function CloudPill({
  cloud,
  url,
  note,
}: {
  cloud: string;
  url: string;
  note: string;
}) {
  const c = CLOUD_COLORS[cloud] ?? { bg: "#666", text: "#fff" };
  const label = note ? `${cloud}: ${note}` : cloud;
  const inner = (
    <span
      className="inline-flex items-center rounded-full px-2 py-0.5 text-[10px] font-semibold leading-none"
      style={{ backgroundColor: c.bg, color: c.text }}
    >
      {cloud}
    </span>
  );

  if (url) {
    return (
      <Tip text={label}>
        <a href={url} target="_blank" rel="noopener noreferrer">
          {inner}
        </a>
      </Tip>
    );
  }
  return note ? <Tip text={label}>{inner}</Tip> : inner;
}

// --- Donut chart with tooltips ---
function DonutChart({
  data,
  total,
}: {
  data: StatusSummary[];
  total: number;
}) {
  const [hovered, setHovered] = useState<string | null>(null);
  const filtered = data.filter((d) => d.count > 0);
  let cumulative = 0;
  const segments = filtered.map((d) => {
    const start = cumulative;
    cumulative += d.count;
    return { ...d, start, end: cumulative };
  });

  const size = 220;
  const cx = size / 2;
  const cy = size / 2;
  const r = 90;
  const innerR = 62;

  function arcPath(
    startFrac: number,
    endFrac: number,
    outerR: number,
    iR: number
  ) {
    const s = startFrac * 2 * Math.PI - Math.PI / 2;
    const e = endFrac * 2 * Math.PI - Math.PI / 2;
    const x1 = cx + outerR * Math.cos(s);
    const y1 = cy + outerR * Math.sin(s);
    const x2 = cx + outerR * Math.cos(e);
    const y2 = cy + outerR * Math.sin(e);
    const x3 = cx + iR * Math.cos(e);
    const y3 = cy + iR * Math.sin(e);
    const x4 = cx + iR * Math.cos(s);
    const y4 = cy + iR * Math.sin(s);
    const large = endFrac - startFrac > 0.5 ? 1 : 0;
    return `M ${x1} ${y1} A ${outerR} ${outerR} 0 ${large} 1 ${x2} ${y2} L ${x3} ${y3} A ${iR} ${iR} 0 ${large} 0 ${x4} ${y4} Z`;
  }

  return (
    <div className="flex flex-col items-center gap-4">
      <svg
        width={size}
        height={size}
        viewBox={`0 0 ${size} ${size}`}
        className="overflow-visible"
      >
        {segments.map((seg, i) => {
          const startFrac = seg.start / total;
          const endFrac = seg.end / total;
          const isHovered = hovered === seg.status;
          return (
            <g key={i}>
              <path
                d={arcPath(
                  startFrac,
                  endFrac,
                  isHovered ? r + 5 : r,
                  isHovered ? innerR - 3 : innerR
                )}
                fill={seg.color}
                opacity={hovered && !isHovered ? 0.4 : 1}
                onMouseEnter={() => setHovered(seg.status)}
                onMouseLeave={() => setHovered(null)}
                className="cursor-pointer transition-opacity duration-150"
              />
            </g>
          );
        })}
        <text
          x={cx}
          y={cy - 6}
          textAnchor="middle"
          className="fill-foreground text-2xl font-bold"
        >
          {total}
        </text>
        <text
          x={cx}
          y={cy + 14}
          textAnchor="middle"
          className="fill-muted-foreground text-xs"
        >
          Controls
        </text>
      </svg>
      {hovered && (
        <div
          className="text-sm font-medium rounded-md px-3 py-1"
          style={{
            backgroundColor:
              STATUS_COLORS[hovered] ?? "#666",
            color: "#fff",
          }}
        >
          {hovered}:{" "}
          {data.find((d) => d.status === hovered)?.count ?? 0} (
          {(
            ((data.find((d) => d.status === hovered)?.count ?? 0) / total) *
            100
          ).toFixed(1)}
          %)
        </div>
      )}
      <div className="flex flex-wrap justify-center gap-2">
        {filtered.map((d) => (
          <div key={d.status} className="flex items-center gap-1.5 text-xs">
            <div
              className="w-2.5 h-2.5 rounded-full"
              style={{ backgroundColor: d.color }}
            />
            <span>
              {d.status}: {d.count}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

// --- Horizontal bar chart with tooltip ---
function HorizontalBar({ groups }: { groups: GroupSummary[] }) {
  const maxTotal = Math.max(...groups.map((g) => g.total));
  const [hovered, setHovered] = useState<{
    group: string;
    x: number;
    y: number;
    data: GroupSummary;
  } | null>(null);

  return (
    <div className="space-y-2 relative">
      {hovered && (
        <div
          className="fixed z-50 bg-popover text-popover-foreground border rounded-lg shadow-lg p-3 text-xs pointer-events-none"
          style={{ left: hovered.x + 12, top: hovered.y - 10 }}
        >
          <div className="font-semibold mb-1">
            {hovered.data.group_id.toUpperCase()} – {hovered.data.group_title}
          </div>
          <div className="space-y-0.5">
            {[
              ["Compliant", hovered.data.compliant],
              ["Partially Compliant", hovered.data.partially_compliant],
              ["Shared Responsibility", hovered.data.shared_responsibility],
              ["Customer Responsibility", hovered.data.customer_responsibility],
              ["Not Applicable", hovered.data.not_applicable],
            ]
              .filter(([, v]) => (v as number) > 0)
              .map(([label, value]) => (
                <div key={label as string} className="flex items-center gap-1.5">
                  <div
                    className="w-2 h-2 rounded-full"
                    style={{
                      backgroundColor:
                        STATUS_COLORS[label as string] ?? "#666",
                    }}
                  />
                  <span>
                    {label}: {value}
                  </span>
                </div>
              ))}
          </div>
        </div>
      )}
      {groups.map((g) => {
        const parts = [
          { count: g.compliant, color: STATUS_COLORS["Compliant"], label: "Compliant" },
          { count: g.partially_compliant, color: STATUS_COLORS["Partially Compliant"], label: "Partially Compliant" },
          { count: g.shared_responsibility, color: STATUS_COLORS["Shared Responsibility"], label: "Shared Responsibility" },
          { count: g.customer_responsibility, color: STATUS_COLORS["Customer Responsibility"], label: "Customer Responsibility" },
          { count: g.not_applicable, color: STATUS_COLORS["Not Applicable"], label: "Not Applicable" },
        ];
        return (
          <div
            key={g.group_id}
            className="flex items-center gap-2 cursor-pointer"
            onMouseMove={(e) =>
              setHovered({
                group: g.group_id,
                x: e.clientX,
                y: e.clientY,
                data: g,
              })
            }
            onMouseLeave={() => setHovered(null)}
          >
            <Tip text={g.group_title}>
              <div className="w-10 text-xs font-mono text-right shrink-0">
                {g.group_id.toUpperCase()}
              </div>
            </Tip>
            <div className="flex-1 flex h-5 rounded overflow-hidden bg-muted">
              {parts
                .filter((p) => p.count > 0)
                .map((p, i) => (
                  <div
                    key={i}
                    className="h-full"
                    style={{
                      width: `${(p.count / maxTotal) * 100}%`,
                      backgroundColor: p.color,
                    }}
                  />
                ))}
            </div>
            <div className="w-6 text-xs text-muted-foreground text-right">
              {g.total}
            </div>
          </div>
        );
      })}
    </div>
  );
}

// --- Profile bars with tooltip ---
function ProfileBars({
  profiles,
}: {
  profiles: {
    label: string;
    compliant: number;
    partial_or_shared: number;
    other: number;
    total: number;
  }[];
}) {
  const maxTotal = Math.max(...profiles.map((p) => p.total));
  return (
    <div className="space-y-3">
      {profiles.map((p) => (
        <Tip
          key={p.label}
          text={`${p.label}: ${p.compliant} compliant, ${p.partial_or_shared} partial/shared, ${p.other} other (${p.total} total)`}
        >
          <div>
            <div className="flex justify-between text-xs mb-1">
              <span className="font-medium">{p.label}</span>
              <span className="text-muted-foreground">
                {p.total} controls
              </span>
            </div>
            <div className="flex h-6 rounded overflow-hidden bg-muted">
              {p.compliant > 0 && (
                <div
                  style={{
                    width: `${(p.compliant / maxTotal) * 100}%`,
                    backgroundColor: STATUS_COLORS["Compliant"],
                  }}
                  className="h-full"
                />
              )}
              {p.partial_or_shared > 0 && (
                <div
                  style={{
                    width: `${(p.partial_or_shared / maxTotal) * 100}%`,
                    backgroundColor: STATUS_COLORS["Partially Compliant"],
                  }}
                  className="h-full"
                />
              )}
              {p.other > 0 && (
                <div
                  style={{
                    width: `${(p.other / maxTotal) * 100}%`,
                    backgroundColor: STATUS_COLORS["Customer Responsibility"],
                  }}
                  className="h-full"
                />
              )}
            </div>
          </div>
        </Tip>
      ))}
    </div>
  );
}

// --- Main dashboard ---
export function Dashboard({ versionId }: { versionId?: number }) {
  const { data: summary } = useGetAssessmentSummarySuspense({
    params: { version_id: versionId ?? null },
    ...selector(),
  });
  const { data: controls } = useListControlsSuspense({
    params: { version_id: versionId ?? null },
    ...selector(),
  });

  const [groupFilter, setGroupFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [profileFilter, setProfileFilter] = useState("all");
  const [search, setSearch] = useState("");

  const uniqueGroups = [
    ...new Map(controls.map((c) => [c.group_id, c.group_title])),
  ];

  const filtered = controls.filter((c: AssessmentControlOut) => {
    if (groupFilter !== "all" && c.group_id !== groupFilter) return false;
    if (statusFilter !== "all" && c.compliance_status !== statusFilter)
      return false;
    if (profileFilter !== "all") {
      const pDef = PROFILE_DEFS.find((p) => p.short === profileFilter);
      if (pDef && !c[pDef.key]) return false;
    }
    if (search) {
      const s = search.toLowerCase();
      return (
        c.control_id.toLowerCase().includes(s) ||
        c.control_title.toLowerCase().includes(s) ||
        c.statement.toLowerCase().includes(s) ||
        c.databricks_capability.toLowerCase().includes(s)
      );
    }
    return true;
  });

  function getControlProfiles(c: AssessmentControlOut): string[] {
    return PROFILE_DEFS.filter((p) => c[p.key]).map((p) => p.short);
  }

  return (
    <div className="space-y-6">
      {/* KPI Cards */}
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-4">
        {summary.by_status.map((s) => (
          <Tip key={s.status} text={`${((s.count / summary.total_controls) * 100).toFixed(1)}% of controls`}>
            <Card
              className="border-l-4"
              style={{ borderLeftColor: s.color }}
            >
              <CardContent className="p-4 text-center">
                <div
                  className="text-3xl font-bold"
                  style={{ color: s.color }}
                >
                  {s.count}
                </div>
                <div className="text-xs text-muted-foreground mt-1">
                  {s.status}
                </div>
              </CardContent>
            </Card>
          </Tip>
        ))}
      </div>

      {/* Charts Row */}
      <div className="grid lg:grid-cols-2 gap-6">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Compliance Overview</CardTitle>
          </CardHeader>
          <CardContent className="flex justify-center">
            <DonutChart
              data={summary.by_status}
              total={summary.total_controls}
            />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Profile Coverage</CardTitle>
            <p className="text-xs text-muted-foreground mt-1">
              IM8 profiles are cumulative baselines by risk tier and priority level.
            </p>
          </CardHeader>
          <CardContent className="space-y-4">
            <ProfileBars profiles={summary.by_profile} />
            <div className="rounded-md border bg-muted/40 p-3 text-xs text-muted-foreground space-y-2">
              <div className="font-semibold text-foreground text-sm">Profile Reference</div>
              <div className="grid grid-cols-2 gap-x-6 gap-y-1.5">
                <div>
                  <span className="font-semibold">Low-Risk</span> — Systems handling
                  non-sensitive government data (e.g. public info portals).
                </div>
                <div>
                  <span className="font-semibold">Medium-Risk</span> — Systems handling
                  sensitive data requiring stricter controls (e.g. citizen services).
                </div>
                <div>
                  <span className="font-semibold">Level 0 (Must-Haves)</span> — Mandatory
                  controls for central oversight. Agencies cannot deviate.
                </div>
                <div>
                  <span className="font-semibold">Level 1 (Should-Haves)</span> — Standard
                  secure baseline. Deviations require IDSC/CISO approval.
                </div>
                <div>
                  <span className="font-semibold">Level 2 (Good-to-Haves)</span> — Advanced
                  controls (EDR, UEBA, commit signing). Recommended for mature postures.
                </div>
                <div>
                  <span className="font-semibold">Cumulative</span> — Each level includes
                  all controls from the previous level (L2 ⊇ L1 ⊇ L0).
                </div>
              </div>
              <p className="text-[10px] opacity-70">
                Source:{" "}
                <a
                  href="https://github.com/GovTechSG/tech-standards"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="underline"
                >
                  GovTechSG/tech-standards
                </a>{" "}
                — IM8 Reform OSCAL Catalog v2025.05.13
              </p>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Group Breakdown */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">
            Compliance by Control Group
          </CardTitle>
        </CardHeader>
        <CardContent>
          <HorizontalBar groups={summary.by_group} />
        </CardContent>
      </Card>

      {/* Filters + Table */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Control Details</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="flex flex-wrap gap-4 mb-4">
            <Select value={groupFilter} onValueChange={setGroupFilter}>
              <SelectTrigger className="w-[220px]">
                <SelectValue placeholder="All Groups" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All Groups</SelectItem>
                {uniqueGroups.map(([id, title]) => (
                  <SelectItem key={id} value={id}>
                    {id.toUpperCase()} - {title}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Select value={statusFilter} onValueChange={setStatusFilter}>
              <SelectTrigger className="w-[220px]">
                <SelectValue placeholder="All Statuses" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All Statuses</SelectItem>
                {Object.keys(STATUS_COLORS).map((s) => (
                  <SelectItem key={s} value={s}>
                    {s}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Select value={profileFilter} onValueChange={setProfileFilter}>
              <SelectTrigger className="w-[180px]">
                <SelectValue placeholder="All Profiles" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All Profiles</SelectItem>
                {PROFILE_DEFS.map((p) => (
                  <SelectItem key={p.short} value={p.short}>
                    {p.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Input
              placeholder="Search controls..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-[250px]"
            />
            <span className="text-sm text-muted-foreground self-center">
              {filtered.length} controls
            </span>
          </div>
          <div className="rounded-md border overflow-auto max-h-[600px]">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="w-[70px]">ID</TableHead>
                  <TableHead className="w-[160px]">Control</TableHead>
                  <TableHead className="w-[50px]">Group</TableHead>
                  <TableHead className="w-[140px]">Status</TableHead>
                  <TableHead>Requirement</TableHead>
                  <TableHead>Databricks Capability</TableHead>
                  <TableHead className="w-[90px]">Published</TableHead>
                  <TableHead className="w-[90px]">Modified</TableHead>
                  <TableHead className="w-[160px]">Profiles</TableHead>
                  <TableHead className="w-[140px]">Cloud Docs</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {filtered.map((c: AssessmentControlOut) => (
                  <TableRow key={c.control_id}>
                    <TableCell className="font-mono text-xs">
                      {c.control_id}
                    </TableCell>
                    <TableCell className="text-sm font-medium">
                      {c.control_title}
                    </TableCell>
                    <TableCell className="text-xs">
                      {c.group_id.toUpperCase()}
                    </TableCell>
                    <TableCell>
                      <Badge
                        style={{
                          backgroundColor:
                            STATUS_COLORS[c.compliance_status] ?? "#bdc3c7",
                          color: "#fff",
                        }}
                      >
                        {c.compliance_status}
                      </Badge>
                    </TableCell>
                    <TableCell className="text-xs max-w-[300px] whitespace-pre-line">
                      <RichText text={c.statement} />
                      {c.references && (() => {
                        try {
                          const refs = JSON.parse(c.references) as { text: string; resource_title: string; resource_url: string }[];
                          if (refs.length === 0) return null;
                          return (
                            <div className="mt-1.5 pt-1.5 border-t border-muted space-y-0.5">
                              <div className="text-[10px] font-semibold text-muted-foreground">References:</div>
                              {refs.map((r, i) => (
                                <div key={i} className="text-[10px] text-muted-foreground">
                                  {r.resource_url ? (
                                    <a href={r.resource_url} target="_blank" rel="noopener noreferrer" className="text-blue-500 hover:underline">
                                      {r.text}
                                    </a>
                                  ) : (
                                    <span>{r.text}</span>
                                  )}
                                </div>
                              ))}
                            </div>
                          );
                        } catch { return null; }
                      })()}
                    </TableCell>
                    <TableCell className="text-xs max-w-[300px]">
                      <RichText text={c.databricks_capability} />
                      {(c.cloud_note_aws ||
                        c.cloud_note_azure ||
                        c.cloud_note_gcp) && (
                        <div className="mt-1 space-y-0.5 text-[10px] text-muted-foreground">
                          {c.cloud_note_aws && (
                            <div>
                              <span className="font-semibold text-[#FF9900]">
                                AWS:
                              </span>{" "}
                              {c.cloud_note_aws}
                            </div>
                          )}
                          {c.cloud_note_azure && (
                            <div>
                              <span className="font-semibold text-[#0078D4]">
                                Azure:
                              </span>{" "}
                              {c.cloud_note_azure}
                            </div>
                          )}
                          {c.cloud_note_gcp && (
                            <div>
                              <span className="font-semibold text-[#AF87FF]">
                                GCP:
                              </span>{" "}
                              {c.cloud_note_gcp}
                            </div>
                          )}
                        </div>
                      )}
                    </TableCell>
                    <TableCell className="text-[10px] text-muted-foreground whitespace-nowrap">
                      {fmtDate(c.published)}
                    </TableCell>
                    <TableCell className="text-[10px] text-muted-foreground whitespace-nowrap">
                      {fmtDate(c.last_modified_date)}
                    </TableCell>
                    <TableCell>
                      <div className="flex flex-wrap gap-1">
                        {getControlProfiles(c).map((p) => (
                          <span
                            key={p}
                            className="inline-flex items-center rounded-full px-1.5 py-0.5 text-[9px] font-semibold leading-none text-white"
                            style={{ backgroundColor: PROFILE_COLORS[p] ?? "#666" }}
                          >
                            {p}
                          </span>
                        ))}
                        {getControlProfiles(c).length === 0 && (
                          <span className="text-[10px] text-muted-foreground">—</span>
                        )}
                      </div>
                    </TableCell>
                    <TableCell>
                      <div className="flex flex-wrap gap-1">
                        {c.evidence_url_aws && (
                          <CloudPill
                            cloud="AWS"
                            url={c.evidence_url_aws}
                            note={c.cloud_note_aws}
                          />
                        )}
                        {c.evidence_url_azure && (
                          <CloudPill
                            cloud="Azure"
                            url={c.evidence_url_azure}
                            note={c.cloud_note_azure}
                          />
                        )}
                        {c.evidence_url_gcp && (
                          <CloudPill
                            cloud="GCP"
                            url={c.evidence_url_gcp}
                            note={c.cloud_note_gcp}
                          />
                        )}
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
