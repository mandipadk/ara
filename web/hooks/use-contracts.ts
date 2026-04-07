"use client";

import { useQuery } from "@tanstack/react-query";
import {
  api,
  type ContractsResponse,
  type ContractAward,
  type MomentumResponse,
  type MomentumEntry,
  type LeadersResponse,
  type LeaderEntry,
  type AgencyBreakdown,
} from "@/lib/api";

// ---------------------------------------------------------------------------
// Mock data -- realistic defense contractors & agencies for offline dev
// ---------------------------------------------------------------------------

const MOCK_CONTRACTS: ContractAward[] = [
  {
    id: "SAM-2026-001",
    award_date: new Date(Date.now() - 1 * 86_400_000).toISOString(),
    recipient: "Lockheed Martin Corp",
    ticker: "LMT",
    agency: "Department of Defense",
    sub_agency: "U.S. Army",
    amount: 2_340_000_000,
    description: "Next-generation integrated air and missile defense system",
    contract_type: "Definitive Contract",
    impact_score: 0.92,
    sam_gov_id: "W56HZV-26-C-0042",
  },
  {
    id: "SAM-2026-002",
    award_date: new Date(Date.now() - 1.5 * 86_400_000).toISOString(),
    recipient: "RTX Corporation",
    ticker: "RTX",
    agency: "Department of Defense",
    sub_agency: "U.S. Navy",
    amount: 1_870_000_000,
    description: "Standard Missile-6 production lot FY26",
    contract_type: "Definitive Contract",
    impact_score: 0.87,
    sam_gov_id: "N00024-26-C-5318",
  },
  {
    id: "SAM-2026-003",
    award_date: new Date(Date.now() - 2 * 86_400_000).toISOString(),
    recipient: "Northrop Grumman Corp",
    ticker: "NOC",
    agency: "Department of Defense",
    sub_agency: "U.S. Air Force",
    amount: 3_100_000_000,
    description: "B-21 Raider long-range strike bomber LRIP Lot 3",
    contract_type: "Definitive Contract",
    impact_score: 0.95,
    sam_gov_id: "FA8616-26-C-0001",
  },
  {
    id: "SAM-2026-004",
    award_date: new Date(Date.now() - 2.5 * 86_400_000).toISOString(),
    recipient: "General Dynamics Corp",
    ticker: "GD",
    agency: "Department of Defense",
    sub_agency: "U.S. Navy",
    amount: 945_000_000,
    description: "Virginia-class submarine advance procurement materials",
    contract_type: "Modification",
    impact_score: 0.78,
    sam_gov_id: "N00024-26-C-2301",
  },
  {
    id: "SAM-2026-005",
    award_date: new Date(Date.now() - 3 * 86_400_000).toISOString(),
    recipient: "Boeing Company",
    ticker: "BA",
    agency: "NASA",
    sub_agency: "Space Launch System",
    amount: 720_000_000,
    description: "Space Launch System core stage production and integration",
    contract_type: "Modification",
    impact_score: 0.65,
    sam_gov_id: "NNM12AA41C-MOD42",
  },
  {
    id: "SAM-2026-006",
    award_date: new Date(Date.now() - 3.5 * 86_400_000).toISOString(),
    recipient: "L3Harris Technologies",
    ticker: "LHX",
    agency: "Department of Defense",
    sub_agency: "Space Force",
    amount: 560_000_000,
    description: "Next-gen OPIR satellite ground segment modernization",
    contract_type: "Definitive Contract",
    impact_score: 0.82,
    sam_gov_id: "FA8818-26-C-0009",
  },
  {
    id: "SAM-2026-007",
    award_date: new Date(Date.now() - 4 * 86_400_000).toISOString(),
    recipient: "Leidos Holdings",
    ticker: "LDOS",
    agency: "Department of Energy",
    sub_agency: "NNSA",
    amount: 385_000_000,
    description: "Nuclear security enterprise IT modernization program",
    contract_type: "Definitive Contract",
    impact_score: 0.58,
    sam_gov_id: "DE-NA0004521",
  },
  {
    id: "SAM-2026-008",
    award_date: new Date(Date.now() - 5 * 86_400_000).toISOString(),
    recipient: "Lockheed Martin Corp",
    ticker: "LMT",
    agency: "Department of Defense",
    sub_agency: "U.S. Air Force",
    amount: 1_450_000_000,
    description: "F-35 Lightning II sustainment and follow-on development",
    contract_type: "Modification",
    impact_score: 0.88,
    sam_gov_id: "FA8615-26-C-6038",
  },
  {
    id: "SAM-2026-009",
    award_date: new Date(Date.now() - 5.5 * 86_400_000).toISOString(),
    recipient: "Palantir Technologies",
    ticker: "PLTR",
    agency: "Department of Defense",
    sub_agency: "U.S. Army",
    amount: 178_000_000,
    description: "Army Vantage data analytics platform expansion",
    contract_type: "Definitive Contract",
    impact_score: 0.72,
    sam_gov_id: "W519TC-26-C-0015",
  },
  {
    id: "SAM-2026-010",
    award_date: new Date(Date.now() - 6 * 86_400_000).toISOString(),
    recipient: "RTX Corporation",
    ticker: "RTX",
    agency: "Department of Defense",
    sub_agency: "Missile Defense Agency",
    amount: 2_100_000_000,
    description: "Next Generation Interceptor development and test phase",
    contract_type: "Definitive Contract",
    impact_score: 0.91,
    sam_gov_id: "HQ0860-26-C-0003",
  },
];

const MOCK_MOMENTUM: MomentumEntry[] = [
  {
    ticker: "LMT",
    company_name: "Lockheed Martin",
    sector: "Aerospace & Defense",
    contract_count_30d: 14,
    total_value_30d: 8_420_000_000,
    contract_count_7d: 5,
    total_value_7d: 3_790_000_000,
    velocity: "accelerating",
    momentum_score: 0.94,
  },
  {
    ticker: "RTX",
    company_name: "RTX Corporation",
    sector: "Aerospace & Defense",
    contract_count_30d: 11,
    total_value_30d: 6_230_000_000,
    contract_count_7d: 3,
    total_value_7d: 3_970_000_000,
    velocity: "accelerating",
    momentum_score: 0.89,
  },
  {
    ticker: "NOC",
    company_name: "Northrop Grumman",
    sector: "Aerospace & Defense",
    contract_count_30d: 8,
    total_value_30d: 5_640_000_000,
    contract_count_7d: 2,
    total_value_7d: 3_100_000_000,
    velocity: "steady",
    momentum_score: 0.83,
  },
  {
    ticker: "GD",
    company_name: "General Dynamics",
    sector: "Aerospace & Defense",
    contract_count_30d: 9,
    total_value_30d: 3_870_000_000,
    contract_count_7d: 2,
    total_value_7d: 945_000_000,
    velocity: "decelerating",
    momentum_score: 0.71,
  },
  {
    ticker: "BA",
    company_name: "Boeing Company",
    sector: "Aerospace & Defense",
    contract_count_30d: 7,
    total_value_30d: 2_950_000_000,
    contract_count_7d: 1,
    total_value_7d: 720_000_000,
    velocity: "decelerating",
    momentum_score: 0.62,
  },
];

const MOCK_LEADERS: LeaderEntry[] = [
  {
    ticker: "LMT",
    company_name: "Lockheed Martin",
    sector: "Aerospace & Defense",
    contract_count: 14,
    total_value: 8_420_000_000,
    top_agency: "Department of Defense",
    avg_impact_score: 0.88,
  },
  {
    ticker: "RTX",
    company_name: "RTX Corporation",
    sector: "Aerospace & Defense",
    contract_count: 11,
    total_value: 6_230_000_000,
    top_agency: "Department of Defense",
    avg_impact_score: 0.86,
  },
  {
    ticker: "NOC",
    company_name: "Northrop Grumman",
    sector: "Aerospace & Defense",
    contract_count: 8,
    total_value: 5_640_000_000,
    top_agency: "Department of Defense",
    avg_impact_score: 0.84,
  },
  {
    ticker: "GD",
    company_name: "General Dynamics",
    sector: "Aerospace & Defense",
    contract_count: 9,
    total_value: 3_870_000_000,
    top_agency: "Department of Defense",
    avg_impact_score: 0.76,
  },
  {
    ticker: "BA",
    company_name: "Boeing Company",
    sector: "Aerospace & Defense",
    contract_count: 7,
    total_value: 2_950_000_000,
    top_agency: "NASA",
    avg_impact_score: 0.68,
  },
];

const MOCK_AGENCY_BREAKDOWN: AgencyBreakdown[] = [
  { agency: "Department of Defense", count: 42, total_value: 28_600_000_000 },
  { agency: "NASA", count: 8, total_value: 3_200_000_000 },
  { agency: "Department of Energy", count: 5, total_value: 1_850_000_000 },
  { agency: "DHS", count: 4, total_value: 920_000_000 },
  { agency: "Department of State", count: 3, total_value: 540_000_000 },
];

// ---------------------------------------------------------------------------
// Hooks
// ---------------------------------------------------------------------------

export function useContracts(options?: {
  ticker?: string;
  agency?: string;
  limit?: number;
}) {
  const query = useQuery<ContractsResponse>({
    queryKey: ["contracts", options?.ticker, options?.agency, options?.limit],
    queryFn: async () => {
      try {
        return await api.getContracts(options);
      } catch {
        // Return mock data in development
        let filtered = MOCK_CONTRACTS;
        if (options?.ticker) {
          filtered = filtered.filter((c) => c.ticker === options.ticker);
        }
        if (options?.agency) {
          filtered = filtered.filter((c) => c.agency === options.agency);
        }
        const limited = options?.limit
          ? filtered.slice(0, options.limit)
          : filtered;
        return {
          contracts: limited,
          total: filtered.length,
          period_value: limited.reduce((sum, c) => sum + c.amount, 0),
        };
      }
    },
    staleTime: 5 * 60 * 1000, // 5 minutes
  });

  return {
    contracts: query.data?.contracts ?? MOCK_CONTRACTS,
    total: query.data?.total ?? MOCK_CONTRACTS.length,
    periodValue: query.data?.period_value ?? MOCK_CONTRACTS.reduce((s, c) => s + c.amount, 0),
    isLoading: query.isLoading,
    error: query.error,
  };
}

export function useContractMomentum(options?: {
  ticker?: string;
  limit?: number;
}) {
  const query = useQuery<MomentumResponse>({
    queryKey: ["contracts-momentum", options?.ticker, options?.limit],
    queryFn: async () => {
      try {
        return await api.getContractMomentum(options);
      } catch {
        let filtered = MOCK_MOMENTUM;
        if (options?.ticker) {
          filtered = filtered.filter((m) => m.ticker === options.ticker);
        }
        const limited = options?.limit
          ? filtered.slice(0, options.limit)
          : filtered;
        return { momentum: limited };
      }
    },
    staleTime: 15 * 60 * 1000, // 15 minutes
  });

  return {
    momentum: query.data?.momentum ?? MOCK_MOMENTUM,
    isLoading: query.isLoading,
    error: query.error,
  };
}

export function useContractLeaders(days?: number) {
  const query = useQuery<LeadersResponse>({
    queryKey: ["contracts-leaders", days],
    queryFn: async () => {
      try {
        return await api.getContractLeaders(days);
      } catch {
        return {
          leaders: MOCK_LEADERS,
          top_agency: { name: "Department of Defense", count: 42 },
          period_days: days ?? 30,
        };
      }
    },
    staleTime: 15 * 60 * 1000, // 15 minutes
  });

  return {
    leaders: query.data?.leaders ?? MOCK_LEADERS,
    topAgency: query.data?.top_agency ?? {
      name: "Department of Defense",
      count: 42,
    },
    periodDays: query.data?.period_days ?? 30,
    isLoading: query.isLoading,
    error: query.error,
  };
}

/** Static agency breakdown -- backed by mock data until the endpoint exists. */
export function useAgencyBreakdown() {
  const query = useQuery<AgencyBreakdown[]>({
    queryKey: ["contracts-agencies"],
    queryFn: async () => {
      // The backend does not yet expose a dedicated endpoint for this.
      // When it does, swap in the real call here.
      return MOCK_AGENCY_BREAKDOWN;
    },
    staleTime: 15 * 60 * 1000,
  });

  return {
    agencies: query.data ?? MOCK_AGENCY_BREAKDOWN,
    isLoading: query.isLoading,
    error: query.error,
  };
}
