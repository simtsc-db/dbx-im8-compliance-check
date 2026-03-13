import { useQuery, useSuspenseQuery, useMutation } from "@tanstack/react-query";
import type { UseQueryOptions, UseSuspenseQueryOptions, UseMutationOptions } from "@tanstack/react-query";
export class ApiError extends Error {
    status: number;
    statusText: string;
    body: unknown;
    constructor(status: number, statusText: string, body: unknown){
        super(`HTTP ${status}: ${statusText}`);
        this.name = "ApiError";
        this.status = status;
        this.statusText = statusText;
        this.body = body;
    }
}
export interface AssessmentControlOut {
    cloud_note_aws: string;
    cloud_note_azure: string;
    cloud_note_gcp: string;
    compliance_status: string;
    control_id: string;
    control_title: string;
    databricks_capability: string;
    evidence_url: string;
    evidence_url_aws: string;
    evidence_url_azure: string;
    evidence_url_gcp: string;
    group_id: string;
    group_title: string;
    guidance: string;
    id: number;
    last_modified_date: string;
    notes: string;
    profile_low_risk_level_0: boolean;
    profile_low_risk_level_1: boolean;
    profile_low_risk_level_2: boolean;
    profile_medium_risk_level_0: boolean;
    profile_medium_risk_level_1: boolean;
    profile_medium_risk_level_2: boolean;
    published: string;
    references: string;
    risk_statement: string;
    statement: string;
    version_id: number;
}
export interface AssessmentSummaryOut {
    by_group: GroupSummary[];
    by_profile: ProfileCoverage[];
    by_status: StatusSummary[];
    total_controls: number;
}
export interface AssessmentVersionOut {
    created_at: string;
    description: string;
    id: number;
    is_current: boolean;
    version_label: string;
}
export interface ControlUpdateIn {
    compliance_status?: string | null;
    databricks_capability?: string | null;
    evidence_url?: string | null;
    notes?: string | null;
}
export interface GroupSummary {
    compliant: number;
    customer_responsibility: number;
    group_id: string;
    group_title: string;
    insufficient_information: number;
    not_applicable: number;
    partially_compliant: number;
    shared_responsibility: number;
    total: number;
}
export interface HTTPValidationError {
    detail?: ValidationError[];
}
export interface ProfileCoverage {
    compliant: number;
    label: string;
    other: number;
    partial_or_shared: number;
    profile: string;
    total: number;
}
export interface StatusSummary {
    color: string;
    count: number;
    status: string;
}
export interface ValidationError {
    ctx?: Record<string, unknown>;
    input?: unknown;
    loc: (string | number)[];
    msg: string;
    type: string;
}
export interface VersionOut {
    version: string;
}
export interface ListControlsParams {
    version_id?: number | null;
    group_id?: string | null;
    status?: string | null;
    search?: string | null;
}
export const listControls = async (params?: ListControlsParams, options?: RequestInit): Promise<{
    data: AssessmentControlOut[];
}> =>{
    const searchParams = new URLSearchParams();
    if (params?.version_id != null) searchParams.set("version_id", String(params?.version_id));
    if (params?.group_id != null) searchParams.set("group_id", String(params?.group_id));
    if (params?.status != null) searchParams.set("status", String(params?.status));
    if (params?.search != null) searchParams.set("search", String(params?.search));
    const queryString = searchParams.toString();
    const url = queryString ? `/api/assessment/controls?${queryString}` : "/api/assessment/controls";
    const res = await fetch(url, {
        ...options,
        method: "GET"
    });
    if (!res.ok) {
        const body = await res.text();
        let parsed: unknown;
        try {
            parsed = JSON.parse(body);
        } catch  {
            parsed = body;
        }
        throw new ApiError(res.status, res.statusText, parsed);
    }
    return {
        data: await res.json()
    };
};
export const listControlsKey = (params?: ListControlsParams)=>{
    return [
        "/api/assessment/controls",
        params
    ] as const;
};
export function useListControls<TData = {
    data: AssessmentControlOut[];
}>(options?: {
    params?: ListControlsParams;
    query?: Omit<UseQueryOptions<{
        data: AssessmentControlOut[];
    }, ApiError, TData>, "queryKey" | "queryFn">;
}) {
    return useQuery({
        queryKey: listControlsKey(options?.params),
        queryFn: ()=>listControls(options?.params),
        ...options?.query
    });
}
export function useListControlsSuspense<TData = {
    data: AssessmentControlOut[];
}>(options?: {
    params?: ListControlsParams;
    query?: Omit<UseSuspenseQueryOptions<{
        data: AssessmentControlOut[];
    }, ApiError, TData>, "queryKey" | "queryFn">;
}) {
    return useSuspenseQuery({
        queryKey: listControlsKey(options?.params),
        queryFn: ()=>listControls(options?.params),
        ...options?.query
    });
}
export interface UpdateControlParams {
    control_id: string;
}
export const updateControl = async (params: UpdateControlParams, data: ControlUpdateIn, options?: RequestInit): Promise<{
    data: AssessmentControlOut;
}> =>{
    const res = await fetch(`/api/assessment/controls/${params.control_id}`, {
        ...options,
        method: "PUT",
        headers: {
            "Content-Type": "application/json",
            ...options?.headers
        },
        body: JSON.stringify(data)
    });
    if (!res.ok) {
        const body = await res.text();
        let parsed: unknown;
        try {
            parsed = JSON.parse(body);
        } catch  {
            parsed = body;
        }
        throw new ApiError(res.status, res.statusText, parsed);
    }
    return {
        data: await res.json()
    };
};
export function useUpdateControl(options?: {
    mutation?: UseMutationOptions<{
        data: AssessmentControlOut;
    }, ApiError, {
        params: UpdateControlParams;
        data: ControlUpdateIn;
    }>;
}) {
    return useMutation({
        mutationFn: (vars)=>updateControl(vars.params, vars.data),
        ...options?.mutation
    });
}
export interface ExportCsvParams {
    version_id?: number | null;
}
export const exportCsv = async (params?: ExportCsvParams, options?: RequestInit): Promise<{
    data: unknown;
}> =>{
    const searchParams = new URLSearchParams();
    if (params?.version_id != null) searchParams.set("version_id", String(params?.version_id));
    const queryString = searchParams.toString();
    const url = queryString ? `/api/assessment/export/csv?${queryString}` : "/api/assessment/export/csv";
    const res = await fetch(url, {
        ...options,
        method: "GET"
    });
    if (!res.ok) {
        const body = await res.text();
        let parsed: unknown;
        try {
            parsed = JSON.parse(body);
        } catch  {
            parsed = body;
        }
        throw new ApiError(res.status, res.statusText, parsed);
    }
    return {
        data: await res.json()
    };
};
export const exportCsvKey = (params?: ExportCsvParams)=>{
    return [
        "/api/assessment/export/csv",
        params
    ] as const;
};
export function useExportCsv<TData = {
    data: unknown;
}>(options?: {
    params?: ExportCsvParams;
    query?: Omit<UseQueryOptions<{
        data: unknown;
    }, ApiError, TData>, "queryKey" | "queryFn">;
}) {
    return useQuery({
        queryKey: exportCsvKey(options?.params),
        queryFn: ()=>exportCsv(options?.params),
        ...options?.query
    });
}
export function useExportCsvSuspense<TData = {
    data: unknown;
}>(options?: {
    params?: ExportCsvParams;
    query?: Omit<UseSuspenseQueryOptions<{
        data: unknown;
    }, ApiError, TData>, "queryKey" | "queryFn">;
}) {
    return useSuspenseQuery({
        queryKey: exportCsvKey(options?.params),
        queryFn: ()=>exportCsv(options?.params),
        ...options?.query
    });
}
export interface ExportOscalParams {
    version_id?: number | null;
}
export const exportOscal = async (params?: ExportOscalParams, options?: RequestInit): Promise<{
    data: unknown;
}> =>{
    const searchParams = new URLSearchParams();
    if (params?.version_id != null) searchParams.set("version_id", String(params?.version_id));
    const queryString = searchParams.toString();
    const url = queryString ? `/api/assessment/export/oscal?${queryString}` : "/api/assessment/export/oscal";
    const res = await fetch(url, {
        ...options,
        method: "GET"
    });
    if (!res.ok) {
        const body = await res.text();
        let parsed: unknown;
        try {
            parsed = JSON.parse(body);
        } catch  {
            parsed = body;
        }
        throw new ApiError(res.status, res.statusText, parsed);
    }
    return {
        data: await res.json()
    };
};
export const exportOscalKey = (params?: ExportOscalParams)=>{
    return [
        "/api/assessment/export/oscal",
        params
    ] as const;
};
export function useExportOscal<TData = {
    data: unknown;
}>(options?: {
    params?: ExportOscalParams;
    query?: Omit<UseQueryOptions<{
        data: unknown;
    }, ApiError, TData>, "queryKey" | "queryFn">;
}) {
    return useQuery({
        queryKey: exportOscalKey(options?.params),
        queryFn: ()=>exportOscal(options?.params),
        ...options?.query
    });
}
export function useExportOscalSuspense<TData = {
    data: unknown;
}>(options?: {
    params?: ExportOscalParams;
    query?: Omit<UseSuspenseQueryOptions<{
        data: unknown;
    }, ApiError, TData>, "queryKey" | "queryFn">;
}) {
    return useSuspenseQuery({
        queryKey: exportOscalKey(options?.params),
        queryFn: ()=>exportOscal(options?.params),
        ...options?.query
    });
}
export interface GetAssessmentSummaryParams {
    version_id?: number | null;
}
export const getAssessmentSummary = async (params?: GetAssessmentSummaryParams, options?: RequestInit): Promise<{
    data: AssessmentSummaryOut;
}> =>{
    const searchParams = new URLSearchParams();
    if (params?.version_id != null) searchParams.set("version_id", String(params?.version_id));
    const queryString = searchParams.toString();
    const url = queryString ? `/api/assessment/summary?${queryString}` : "/api/assessment/summary";
    const res = await fetch(url, {
        ...options,
        method: "GET"
    });
    if (!res.ok) {
        const body = await res.text();
        let parsed: unknown;
        try {
            parsed = JSON.parse(body);
        } catch  {
            parsed = body;
        }
        throw new ApiError(res.status, res.statusText, parsed);
    }
    return {
        data: await res.json()
    };
};
export const getAssessmentSummaryKey = (params?: GetAssessmentSummaryParams)=>{
    return [
        "/api/assessment/summary",
        params
    ] as const;
};
export function useGetAssessmentSummary<TData = {
    data: AssessmentSummaryOut;
}>(options?: {
    params?: GetAssessmentSummaryParams;
    query?: Omit<UseQueryOptions<{
        data: AssessmentSummaryOut;
    }, ApiError, TData>, "queryKey" | "queryFn">;
}) {
    return useQuery({
        queryKey: getAssessmentSummaryKey(options?.params),
        queryFn: ()=>getAssessmentSummary(options?.params),
        ...options?.query
    });
}
export function useGetAssessmentSummarySuspense<TData = {
    data: AssessmentSummaryOut;
}>(options?: {
    params?: GetAssessmentSummaryParams;
    query?: Omit<UseSuspenseQueryOptions<{
        data: AssessmentSummaryOut;
    }, ApiError, TData>, "queryKey" | "queryFn">;
}) {
    return useSuspenseQuery({
        queryKey: getAssessmentSummaryKey(options?.params),
        queryFn: ()=>getAssessmentSummary(options?.params),
        ...options?.query
    });
}
export const listVersions = async (options?: RequestInit): Promise<{
    data: AssessmentVersionOut[];
}> =>{
    const res = await fetch("/api/assessment/versions", {
        ...options,
        method: "GET"
    });
    if (!res.ok) {
        const body = await res.text();
        let parsed: unknown;
        try {
            parsed = JSON.parse(body);
        } catch  {
            parsed = body;
        }
        throw new ApiError(res.status, res.statusText, parsed);
    }
    return {
        data: await res.json()
    };
};
export const listVersionsKey = ()=>{
    return [
        "/api/assessment/versions"
    ] as const;
};
export function useListVersions<TData = {
    data: AssessmentVersionOut[];
}>(options?: {
    query?: Omit<UseQueryOptions<{
        data: AssessmentVersionOut[];
    }, ApiError, TData>, "queryKey" | "queryFn">;
}) {
    return useQuery({
        queryKey: listVersionsKey(),
        queryFn: ()=>listVersions(),
        ...options?.query
    });
}
export function useListVersionsSuspense<TData = {
    data: AssessmentVersionOut[];
}>(options?: {
    query?: Omit<UseSuspenseQueryOptions<{
        data: AssessmentVersionOut[];
    }, ApiError, TData>, "queryKey" | "queryFn">;
}) {
    return useSuspenseQuery({
        queryKey: listVersionsKey(),
        queryFn: ()=>listVersions(),
        ...options?.query
    });
}
export const refreshAssessment = async (options?: RequestInit): Promise<{
    data: AssessmentVersionOut;
}> =>{
    const res = await fetch("/api/assessment/versions/refresh", {
        ...options,
        method: "POST"
    });
    if (!res.ok) {
        const body = await res.text();
        let parsed: unknown;
        try {
            parsed = JSON.parse(body);
        } catch  {
            parsed = body;
        }
        throw new ApiError(res.status, res.statusText, parsed);
    }
    return {
        data: await res.json()
    };
};
export function useRefreshAssessment(options?: {
    mutation?: UseMutationOptions<{
        data: AssessmentVersionOut;
    }, ApiError, void>;
}) {
    return useMutation({
        mutationFn: ()=>refreshAssessment(),
        ...options?.mutation
    });
}
export interface SetCurrentVersionParams {
    version_id: number;
}
export const setCurrentVersion = async (params: SetCurrentVersionParams, options?: RequestInit): Promise<{
    data: AssessmentVersionOut;
}> =>{
    const res = await fetch(`/api/assessment/versions/${params.version_id}/set-current`, {
        ...options,
        method: "POST"
    });
    if (!res.ok) {
        const body = await res.text();
        let parsed: unknown;
        try {
            parsed = JSON.parse(body);
        } catch  {
            parsed = body;
        }
        throw new ApiError(res.status, res.statusText, parsed);
    }
    return {
        data: await res.json()
    };
};
export function useSetCurrentVersion(options?: {
    mutation?: UseMutationOptions<{
        data: AssessmentVersionOut;
    }, ApiError, {
        params: SetCurrentVersionParams;
    }>;
}) {
    return useMutation({
        mutationFn: (vars)=>setCurrentVersion(vars.params),
        ...options?.mutation
    });
}
export const version = async (options?: RequestInit): Promise<{
    data: VersionOut;
}> =>{
    const res = await fetch("/api/version", {
        ...options,
        method: "GET"
    });
    if (!res.ok) {
        const body = await res.text();
        let parsed: unknown;
        try {
            parsed = JSON.parse(body);
        } catch  {
            parsed = body;
        }
        throw new ApiError(res.status, res.statusText, parsed);
    }
    return {
        data: await res.json()
    };
};
export const versionKey = ()=>{
    return [
        "/api/version"
    ] as const;
};
export function useVersion<TData = {
    data: VersionOut;
}>(options?: {
    query?: Omit<UseQueryOptions<{
        data: VersionOut;
    }, ApiError, TData>, "queryKey" | "queryFn">;
}) {
    return useQuery({
        queryKey: versionKey(),
        queryFn: ()=>version(),
        ...options?.query
    });
}
export function useVersionSuspense<TData = {
    data: VersionOut;
}>(options?: {
    query?: Omit<UseSuspenseQueryOptions<{
        data: VersionOut;
    }, ApiError, TData>, "queryKey" | "queryFn">;
}) {
    return useSuspenseQuery({
        queryKey: versionKey(),
        queryFn: ()=>version(),
        ...options?.query
    });
}
