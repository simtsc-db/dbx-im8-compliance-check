import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import type { UseQueryOptions, UseSuspenseQueryOptions } from "@tanstack/react-query";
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
export interface AssessmentSummaryOut {
    by_group: GroupSummary[];
    by_profile: ProfileCoverage[];
    by_status: StatusSummary[];
    catalog_version: string;
    total_controls: number;
}
export interface CatalogVersionOut {
    catalog_last_modified: string | null;
    catalog_version: string;
    control_count: number;
}
export interface ControlOut {
    assessed_at: string | null;
    assessed_by: string | null;
    catalog_version: string;
    cloud_note_aws: string;
    cloud_note_azure: string;
    cloud_note_gcp: string;
    compliance_status: string;
    control_id: string;
    control_title: string;
    databricks_capability: string;
    evidence_url_aws: string;
    evidence_url_azure: string;
    evidence_url_gcp: string;
    group_id: string;
    group_title: string;
    last_modified: string | null;
    profile_low_risk_level_0: boolean;
    profile_low_risk_level_1: boolean;
    profile_low_risk_level_2: boolean;
    profile_medium_risk_level_0: boolean;
    profile_medium_risk_level_1: boolean;
    profile_medium_risk_level_2: boolean;
    published: string | null;
    recommendations: string;
    references: string;
    risk_rationale: string;
    ssp_profile_level: string;
    statement: string;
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
    catalog_version?: string | null;
    group_id?: string | null;
    status?: string | null;
    search?: string | null;
}
export const listControls = async (params?: ListControlsParams, options?: RequestInit): Promise<{
    data: ControlOut[];
}> =>{
    const searchParams = new URLSearchParams();
    if (params?.catalog_version != null) searchParams.set("catalog_version", String(params?.catalog_version));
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
    data: ControlOut[];
}>(options?: {
    params?: ListControlsParams;
    query?: Omit<UseQueryOptions<{
        data: ControlOut[];
    }, ApiError, TData>, "queryKey" | "queryFn">;
}) {
    return useQuery({
        queryKey: listControlsKey(options?.params),
        queryFn: ()=>listControls(options?.params),
        ...options?.query
    });
}
export function useListControlsSuspense<TData = {
    data: ControlOut[];
}>(options?: {
    params?: ListControlsParams;
    query?: Omit<UseSuspenseQueryOptions<{
        data: ControlOut[];
    }, ApiError, TData>, "queryKey" | "queryFn">;
}) {
    return useSuspenseQuery({
        queryKey: listControlsKey(options?.params),
        queryFn: ()=>listControls(options?.params),
        ...options?.query
    });
}
export interface ExportCsvParams {
    catalog_version?: string | null;
}
export const exportCsv = async (params?: ExportCsvParams, options?: RequestInit): Promise<{
    data: unknown;
}> =>{
    const searchParams = new URLSearchParams();
    if (params?.catalog_version != null) searchParams.set("catalog_version", String(params?.catalog_version));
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
export interface GetAssessmentSummaryParams {
    catalog_version?: string | null;
}
export const getAssessmentSummary = async (params?: GetAssessmentSummaryParams, options?: RequestInit): Promise<{
    data: AssessmentSummaryOut;
}> =>{
    const searchParams = new URLSearchParams();
    if (params?.catalog_version != null) searchParams.set("catalog_version", String(params?.catalog_version));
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
export const listCatalogVersions = async (options?: RequestInit): Promise<{
    data: CatalogVersionOut[];
}> =>{
    const res = await fetch("/api/catalog-versions", {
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
export const listCatalogVersionsKey = ()=>{
    return [
        "/api/catalog-versions"
    ] as const;
};
export function useListCatalogVersions<TData = {
    data: CatalogVersionOut[];
}>(options?: {
    query?: Omit<UseQueryOptions<{
        data: CatalogVersionOut[];
    }, ApiError, TData>, "queryKey" | "queryFn">;
}) {
    return useQuery({
        queryKey: listCatalogVersionsKey(),
        queryFn: ()=>listCatalogVersions(),
        ...options?.query
    });
}
export function useListCatalogVersionsSuspense<TData = {
    data: CatalogVersionOut[];
}>(options?: {
    query?: Omit<UseSuspenseQueryOptions<{
        data: CatalogVersionOut[];
    }, ApiError, TData>, "queryKey" | "queryFn">;
}) {
    return useSuspenseQuery({
        queryKey: listCatalogVersionsKey(),
        queryFn: ()=>listCatalogVersions(),
        ...options?.query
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
