export interface IDashboardStats {
  indicators: {
    total: number;
    active: number;
    inactive: number;
    byFrequency: Record<string, number>;
  };
  compliance: {
    totalEvidence: number;
    indicatorsWithPending: number;
    onTimePercentage: number;
  };
  charts: {
    indicatorsStatus: { labels: string[]; series: number[] };
    complianceRate: { labels: string[]; series: number[] };
    evidenceByMonth: { categories: string[]; series: any[] };
  };
}

const EMPTY_STATS: IDashboardStats = {
  indicators: { total: 0, active: 0, inactive: 0, byFrequency: {} },
  compliance: { totalEvidence: 0, indicatorsWithPending: 0, onTimePercentage: 0 },
  charts: {
    indicatorsStatus: { labels: ['Activos', 'Inactivos'], series: [0, 0] },
    complianceRate: { labels: ['A tiempo', 'Pendientes'], series: [0, 0] },
    evidenceByMonth: { categories: [], series: [] },
  },
};

export class GraficosDashboardService {
  static async getDashboardData(): Promise<IDashboardStats> {
    // Stub: retorna datos vacíos hasta que se implemente el módulo de indicadores
    return EMPTY_STATS;
  }
}
